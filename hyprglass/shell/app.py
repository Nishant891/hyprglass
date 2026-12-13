#!/usr/bin/env python3
"""The hyprglass shell process: bar centre, popups, wallpapers and weather.

Commands arrive through GApplication's command line (`hypr-glass calendar`, `power`,
`panel`, `wallpapers`).
"""
import json
import os
import re
import subprocess
import sys
import threading

from hyprglass.paths import BASE, COMMAND

# Layer-shell must interpose Wayland symbols before GTK loads libwayland.
if os.environ.get('HYPR_WIDGETS_PRELOADED') != '1':
    env = dict(os.environ, HYPR_WIDGETS_PRELOADED='1', GSK_RENDERER='gl', PYTHONDONTWRITEBYTECODE='1')
    env['LD_PRELOAD'] = 'libgtk4-layer-shell.so.0' + (' ' + env['LD_PRELOAD'] if env.get('LD_PRELOAD') else '')
    os.execve(sys.executable, [sys.executable, '-B', str(COMMAND), 'widgets', *sys.argv[1:]], env)

import gi
gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
from gi.repository import Gdk, Gio, GLib, Gtk

from hyprglass.shell.bar import Workspaces
from hyprglass.shell.popups import Calendar, Chooser, Power
from hyprglass.shell.sidebar import Sidebar
from hyprglass.shell.weather_widget import WeatherWidgets
from hyprglass.wallpapers.picker import WallpaperPicker
from hyprglass.waybar.geometry import read_left_modules, read_right_insets
from hyprglass import theme
from hyprglass.shell import design, hyprland

DATE_MODULE, POWER_MODULE = 1, 2
STATUS_FROM_END = 2  # modules-right ends with the status group, then the menu button


def redraw(widget):
    """Queue a redraw of a widget and everything inside it; custom drawing caches its nodes."""
    widget.queue_draw()
    child = widget.get_first_child()
    while child is not None:
        redraw(child)
        child = child.get_next_sibling()


def run_async(work, done, failed):
    def worker():
        try:
            result = work()
            GLib.idle_add(lambda: (done(result), False)[1])
        except Exception as error:
            message = str(error)
            GLib.idle_add(lambda: (failed(message), False)[1])
    threading.Thread(target=worker, daemon=True).start()


class Shell(Gtk.Application):
    def __init__(self):
        super().__init__(application_id='local.hypr.DesktopWidgets', flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.popups = {}
        self.wallpapers = None
        self.waiting = set()

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.hold()
        self.css = Gtk.CssProvider()
        self.load_style()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.watch_theme()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.workspaces = Workspaces(self)
        self.sidebar = Sidebar(self, self.bus)
        self.weather = WeatherWidgets(self, run_async, self.bus)

    def load_style(self):
        path = BASE / 'hyprglass/shell/style.css'
        source = path.read_text()
        if Gtk.get_minor_version() < 24:
            source = re.sub(r'backdrop-filter\s*:[^;]+;', '', source)
        # Loaded from a string, so relative URLs (the palette import) are made absolute.
        source = re.sub(r'url\("(?![a-z]+:|/)([^"]+)"\)',
                        lambda match: 'url("' + (path.parent / match[1]).resolve().as_uri() + '")', source)
        self.css.load_from_string(source)

    def watch_theme(self):
        theme.DIRECTORY.mkdir(parents=True, exist_ok=True)
        self.theme_monitor = Gio.File.new_for_path(str(theme.DIRECTORY)).monitor_directory(
            Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.theme_monitor.connect('changed', self.theme_changed)
        self.theme_pending = None

    def theme_changed(self, _monitor, file, other, _event):
        names = {item.get_basename() for item in (file, other) if item is not None}
        if theme.STATE.name in names and self.theme_pending is None:
            self.theme_pending = GLib.timeout_add(120, self.apply_theme)

    def apply_theme(self):
        self.theme_pending = None
        design.use(theme.load())
        self.load_style()
        for window in Gtk.Window.list_toplevels():
            redraw(window)
        return GLib.SOURCE_REMOVE

    def do_shutdown(self):
        self.weather.close()
        Gtk.Application.do_shutdown(self)

    def do_command_line(self, command_line):
        args = command_line.get_arguments()[1:]
        if args[:1] == ['choose'] and len(args) == 2:
            return self.choose(command_line, args[1])
        try:
            self.run_command(args[0] if args else 'calendar')
        except (GLib.Error, OSError, subprocess.SubprocessError) as error:
            command_line.printerr_literal('Could not open widget: ' + str(error) + '\n')
            return 1
        return 0

    def hide_others(self, keep=None):
        for name, popup in self.popups.items():
            if name != keep:
                popup.dismiss()
        if keep != 'panel':
            self.sidebar.close()
        if keep != 'wallpapers' and self.wallpapers is not None:
            self.wallpapers.set_visible(False)

    def run_command(self, action):
        if action == '--daemon':
            return
        if action in ('calendar', 'power'):
            self.toggle_popup(action)
        elif action == 'panel':
            self.hide_others('panel')
            self.sidebar.toggle(hyprland.focused_monitor()['name'])
        elif action == 'wallpapers':
            self.hide_others('wallpapers')
            if self.wallpapers is not None and self.wallpapers.get_visible():
                self.wallpapers.set_visible(False)
            else:
                if self.wallpapers is None:
                    self.wallpapers = WallpaperPicker(self, hyprland.focused_monitor, run_async)
                self.wallpapers.open()

    def choose(self, command_line, request):
        """Answer a radio menu's question. The caller waits until `done`, reading the
        answer from its standard output."""
        try:
            request = json.loads(request)
        except ValueError:
            command_line.printerr_literal('Invalid request\n')
            return 1
        chooser = self.popups.get('chooser')
        if 'done' in request:
            if chooser is not None:
                chooser.done()
            return 0
        if 'status' in request:
            showing = chooser is not None and chooser.status(request['status'])
            command_line.print_literal(json.dumps({'open': showing}) + '\n')
            return 0
        self.hide_others('chooser')
        chooser = chooser or Chooser(self)
        self.popups['chooser'] = chooser
        self.waiting.add(command_line)

        def reply(result):
            command_line.print_literal(json.dumps(result) + '\n')
            command_line.done()
            self.waiting.discard(command_line)
        monitor = hyprland.focused_monitor()
        try:
            inset = read_right_insets()[-STATUS_FROM_END]
        except Exception:
            inset = 40
        chooser.ask(request, reply, round(monitor['width'] / monitor['scale']) - inset)
        return 0

    def toggle_popup(self, name):
        self.hide_others(name)
        popup = self.popups.get(name)
        if popup is not None and popup.showing:
            popup.dismiss()
            return
        if popup is None:
            popup = self.popups[name] = (Calendar if name == 'calendar' else Power)(self)
        try:
            modules = read_left_modules()
        except Exception:
            modules = []
        index = DATE_MODULE if name == 'calendar' else POWER_MODULE
        popup.open_at(modules[index][0] if len(modules) > index else 6)


if __name__ == '__main__':
    os.umask(0o077)
    GLib.set_prgname('hypr-glass')
    GLib.set_application_name('Hypr glass')
    if '--daemon' not in sys.argv:
        try:
            subprocess.run(['systemctl', '--user', 'start', 'hypr-widgets.service'],
                           check=True, capture_output=True, text=True, timeout=8)
        except (OSError, subprocess.SubprocessError) as error:
            print('Could not start widgets: ' + str(error), file=sys.stderr)
            sys.exit(1)
    Shell().run(sys.argv)
