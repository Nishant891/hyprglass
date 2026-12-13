"""The sidebar: SwayNC's control centre, opened by the bar's menu button.

SwayNC draws its widgets on a transparent window in the overlay layer. The glass
behind them is drawn here, one layer down, so its corners are the same continuous
curves as every other surface; it follows SwayNC's visibility signal.
"""
import subprocess

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gio, GLib, Gtk

from hyprglass.shell import design as d
from hyprglass.shell import hyprland, layer

NAME = 'org.erikreider.swaync.cc'
PATH = '/org/erikreider/swaync/cc'
WIDTH = d.SIDEBAR_WIDTH + d.GAP


class Panel(Gtk.Widget):
    def do_measure(self, orientation, _for_size):
        return (WIDTH, WIDTH, -1, -1) if orientation == Gtk.Orientation.HORIZONTAL else (0, 0, -1, -1)

    def do_snapshot(self, snapshot):
        width, height = self.get_width(), self.get_height()
        path = d.rectangle(width - d.GAP - d.SIDEBAR_WIDTH, d.CONTENT_TOP, d.SIDEBAR_WIDTH,
                           height - d.CONTENT_TOP - d.GAP, d.RADIUS)
        d.fill(snapshot, path, d.SOLID)
        d.stroke(snapshot, path, d.OUTLINE, alpha=0.6)


class Backdrop(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title='Sidebar')
        layer.setup(self, 'hypr-sidebar', 'top', ('top', 'bottom', 'right'))
        self.set_child(Panel())
        self.connect('map', lambda *_: layer.set_input(self, []))


class Sidebar:
    def __init__(self, app, connection):
        self.app = app
        self.connection = connection
        self.backdrop = None
        self.monitor = None
        connection.signal_subscribe(NAME, NAME, 'SubscribeV2', PATH, None, Gio.DBusSignalFlags.NONE, self.changed)
        GLib.idle_add(self.sync)

    def call(self, method, arguments=None, required=False):
        """Call SwayNC; when it is required and not running, start it once and retry."""
        def send():
            return self.connection.call_sync(NAME, PATH, NAME, method, arguments, None,
                                             Gio.DBusCallFlags.NO_AUTO_START, 2000, None)
        try:
            return send()
        except GLib.Error:
            if not required:
                return None
        subprocess.run(['systemctl', '--user', 'start', 'swaync.service'],
                       check=True, capture_output=True, text=True, timeout=8)
        return send()

    def toggle(self, monitor):
        self.monitor = monitor
        self.call('SetCcMonitor', GLib.Variant('(s)', (monitor,)), required=True)
        self.call('ToggleVisibility', required=True)

    def close(self):
        self.call('SetVisibility', GLib.Variant('(b)', (False,)))

    def sync(self):
        visible = self.call('GetVisibility')
        self.show(bool(visible and visible.unpack()[0]))
        return GLib.SOURCE_REMOVE

    def changed(self, _connection, _sender, _path, _interface, _signal, parameters):
        _count, _dnd, cc_open, _inhibited = parameters.unpack()
        self.show(cc_open)

    def show(self, visible):
        if not visible:
            if self.backdrop is not None:
                self.backdrop.set_visible(False)
            return
        if self.backdrop is None:
            self.backdrop = Backdrop(self.app)
        connector = self.monitor or hyprland.focused_monitor()['name']
        layer.move_to(self.backdrop, layer.monitor_named(connector))
        self.backdrop.present()
