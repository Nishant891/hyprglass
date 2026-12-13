"""The centre of the top bar: the active workspace's apps and the workspace switcher.

Waybar draws the left and right of the bar. This surface spans the monitor's width
above it, transparent everywhere except the two pills, and takes input only there.
"""
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Graphene', '1.0')
from gi.repository import Gio, GLib, Graphene, Gsk, Gtk, Pango

from hyprglass.shell import design as d
from hyprglass.shell import hyprland, layer
from hyprglass.shell.motion import Spring

SLOT = 28
SLOT_GAP = 2
ICON = 18
HEIGHT = d.CONTENT_TOP + d.LABEL_HEIGHT + 8


class Apps:
    """Maps a window class to the name and icon of its desktop entry."""

    def __init__(self):
        self.index = None
        self.monitor = Gio.AppInfoMonitor.get()
        self.monitor.connect('changed', lambda *_: setattr(self, 'index', None))

    def build(self):
        self.index = {}
        for app in Gio.AppInfo.get_all():
            keys = [app.get_id() or '', app.get_executable() or '']
            if isinstance(app, Gio.DesktopAppInfo):
                keys.append(app.get_startup_wm_class() or '')
            for key in keys:
                key = key.removesuffix('.desktop').rsplit('/', 1)[-1].lower()
                if key:
                    self.index.setdefault(key, app)

    def lookup(self, window_class):
        if self.index is None:
            self.build()
        key = window_class.lower()
        app = self.index.get(key) or self.index.get(key.rsplit('.', 1)[-1])
        if app is not None and app.get_icon() is not None:
            return app.get_name(), app.get_icon()
        name = window_class.rsplit('.', 1)[-1].replace('-', ' ').replace('_', ' ').title()
        return name or 'Window', Gio.ThemedIcon.new_from_names([key, 'application-x-executable'])


def letter(workspace):
    return chr(64 + workspace) if 1 <= workspace <= 26 else str(workspace)


class Cluster(Gtk.Widget):
    def __init__(self, window):
        super().__init__(hexpand=True, vexpand=True)
        self.window = window
        self.app_buttons = []
        self.workspace_buttons = []
        self.workspaces = []
        self.active = None
        self.hovered = None
        self.label = Gtk.Label(css_classes=['bar-label'], ellipsize=Pango.EllipsizeMode.END,
                               max_width_chars=28, can_target=False)
        self.label.set_parent(self)
        self.indicator = Spring(self, response=0.38, damping=0.82)
        self.hover = Spring(self, response=0.26, damping=1.0, settled=self.hover_settled)
        self.rects = {}


    def set_apps(self, apps):
        """apps: [(address, name, icon, focused)] for the windows of the active workspace."""
        while len(self.app_buttons) > len(apps):
            self.app_buttons.pop().unparent()
        while len(self.app_buttons) < len(apps):
            button = Gtk.Button(css_classes=['bar-app'], child=Gtk.Image(pixel_size=ICON))
            button.connect('clicked', lambda item: hyprland.focus_window(item.address))
            self.watch_hover(button)
            button.set_parent(self)
            self.app_buttons.append(button)
        for button, (address, name, icon, focused) in zip(self.app_buttons, apps):
            button.address, button.label_text = address, name
            button.get_child().set_from_gicon(icon)
            button.update_property([Gtk.AccessibleProperty.LABEL], [name])
            (button.add_css_class if focused else button.remove_css_class)('focused')
            if self.hovered is button:
                self.label.set_text(name)
        self.drop_stale_label()
        self.queue_allocate()

    def set_workspaces(self, workspaces, active):
        if workspaces != self.workspaces:
            for button in self.workspace_buttons:
                button.unparent()
            self.workspace_buttons = []
            for workspace in workspaces:
                button = Gtk.Button(label=letter(workspace), css_classes=['bar-workspace'])
                button.connect('clicked', lambda _b, number=workspace: hyprland.focus_workspace(number))
                button.update_property([Gtk.AccessibleProperty.LABEL], [f'Workspace {letter(workspace)}'])
                button.label_text = f'Workspace {workspace}'
                self.watch_hover(button)
                button.set_parent(self)
                self.workspace_buttons.append(button)
            self.workspaces = list(workspaces)
        first = self.active is None
        self.active = active
        for button, workspace in zip(self.workspace_buttons, self.workspaces):
            (button.add_css_class if workspace == active else button.remove_css_class)('active')
        if active in self.workspaces:
            self.indicator.to(self.workspaces.index(active), animate=not first)
        self.drop_stale_label()
        self.queue_allocate()


    def watch_hover(self, button):
        motion = Gtk.EventControllerMotion()
        motion.connect('enter', lambda _c, _x, _y: self.show_label(button))
        motion.connect('leave', lambda _c: self.hide_label(button))
        button.add_controller(motion)

    def drop_stale_label(self):
        if self.hovered is not None and self.hovered.get_parent() is not self:
            self.hovered = None
            self.hover.jump(0)

    def show_label(self, button):
        self.hovered = button
        self.label.set_text(button.label_text)
        self.hover.to(1)
        self.queue_allocate()

    def hide_label(self, button):
        if self.hovered is button:
            self.hover.to(0)

    def hover_settled(self, value):
        if value <= 0.01:
            self.hovered = None
            self.queue_allocate()


    def do_measure(self, orientation, _for_size):
        return (0, HEIGHT, -1, -1) if orientation == Gtk.Orientation.VERTICAL else (0, 0, -1, -1)

    def pill_width(self, count):
        return 2 * d.ITEM_INSET + count * SLOT + max(count - 1, 0) * SLOT_GAP

    def do_size_allocate(self, width, _height, _baseline):
        apps = self.pill_width(len(self.app_buttons)) if self.app_buttons else 0
        switcher = self.pill_width(len(self.workspace_buttons))
        total = apps + switcher + (d.GAP if apps else 0)
        left = round((width - total) / 2)
        self.rects = {'apps': (left, d.BAR_TOP, apps, d.BAR_HEIGHT) if apps else None,
                      'workspaces': (left + total - switcher, d.BAR_TOP, switcher, d.BAR_HEIGHT)}
        for buttons, pill in ((self.app_buttons, self.rects['apps']),
                              (self.workspace_buttons, self.rects['workspaces'])):
            for index, button in enumerate(buttons):
                x = pill[0] + d.ITEM_INSET + index * (SLOT + SLOT_GAP)
                button.center = x + SLOT / 2
                self.place(button, x, d.BAR_TOP + d.ITEM_INSET, SLOT, d.ITEM_HEIGHT)
        self.place_label(width)
        layer.set_input(self.window, [rect for rect in self.rects.values() if rect])

    def place(self, child, x, y, width, height):
        transform = Gsk.Transform.new().translate(Graphene.Point().init(x, y))
        child.allocate(width, height, -1, transform)

    def place_label(self, width):
        if self.hovered is None or not hasattr(self.hovered, 'center'):
            self.label.set_child_visible(False)
            return
        center = self.hovered.center
        natural = self.label.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        label_width = natural + 2 * 12
        x = round(min(max(center - label_width / 2, d.GAP), width - label_width - d.GAP))
        self.label_rect = (x, d.CONTENT_TOP, label_width, d.LABEL_HEIGHT)
        self.label.set_child_visible(True)
        self.place(self.label, x + 12, d.CONTENT_TOP, natural, d.LABEL_HEIGHT)


    def do_snapshot(self, snapshot):
        if self.rects.get('apps'):
            d.fill(snapshot, d.rectangle(*self.rects['apps'], d.CLUSTER_RADIUS), d.GLASS)
        self.draw_switcher(snapshot)
        for button in self.app_buttons:
            self.snapshot_child(button, snapshot)
        for button in self.workspace_buttons:
            self.snapshot_child(button, snapshot)
        self.draw_label(snapshot)

    def draw_switcher(self, snapshot):
        d.fill(snapshot, d.rectangle(*self.rects['workspaces'], d.CLUSTER_RADIUS), d.GLASS)
        if self.workspaces and self.active in self.workspaces:
            slot = self.indicator.value
            left = self.rects['workspaces'][0] + d.ITEM_INSET + slot * (SLOT + SLOT_GAP)
            d.fill(snapshot, d.rectangle(left, d.BAR_TOP + d.ITEM_INSET, SLOT, d.ITEM_HEIGHT, d.INDICATOR_RADIUS),
                   d.PRIMARY)

    def draw_label(self, snapshot):
        opacity = d.clamp(self.hover.value)
        if opacity <= 0.01 or not self.label.get_child_visible():
            return
        x, y, width, height = self.label_rect
        snapshot.save()
        snapshot.translate(Graphene.Point().init(0, (1 - opacity) * -4))
        snapshot.push_opacity(opacity)
        d.fill(snapshot, d.rectangle(x, y, width, height, d.CLUSTER_RADIUS), d.GLASS_RAISED)
        self.snapshot_child(self.label, snapshot)
        snapshot.pop()
        snapshot.restore()


class Bar(Gtk.ApplicationWindow):
    def __init__(self, app, monitor):
        super().__init__(application=app, title='Workspaces')
        layer.setup(self, 'hypr-bar', 'top', ('top', 'left', 'right'), monitor=monitor)
        self.monitor = monitor
        self.set_default_size(1, HEIGHT)
        self.cluster = Cluster(self)
        self.set_child(self.cluster)
        self.connect('map', lambda *_: self.cluster.queue_allocate())
        self.present()


class Workspaces:
    """Keeps one Bar per monitor in step with Hyprland."""

    def __init__(self, app):
        self.app = app
        self.apps = Apps()
        self.bars = {}
        self.pending = None
        layer.monitor_list().connect('items-changed', lambda *_: self.schedule())
        self.events = hyprland.Events(self.event)
        self.refresh()

    def event(self, name, data):
        if name == 'openlayer' and data == 'waybar':
            # Waybar spans the whole bar and takes pointer input even where it is
            # transparent; mapping again puts these pills back above it.
            GLib.timeout_add(200, self.raise_bars)
        if name in {'workspace', 'workspacev2', 'createworkspacev2', 'destroyworkspacev2', 'moveworkspacev2',
                    'focusedmon', 'focusedmonv2', 'activewindowv2', 'openwindow', 'closewindow',
                    'movewindowv2', 'monitoradded', 'monitoraddedv2', 'monitorremoved', 'monitorremovedv2',
                    'windowtitlev2', 'changefloatingmode', 'fullscreen'}:
            self.schedule()

    def schedule(self):
        if self.pending is None:
            self.pending = GLib.timeout_add(30, self.refresh)

    def raise_bars(self):
        for bar in self.bars.values():
            bar.set_visible(False)
            bar.set_visible(True)
        return GLib.SOURCE_REMOVE

    def refresh(self):
        self.pending = None
        try:
            workspaces = hyprland.query('workspaces')
            clients = hyprland.query('clients')
            monitors = hyprland.query('monitors')
        except (OSError, ValueError):
            return GLib.SOURCE_REMOVE
        numbers = sorted({item['id'] for item in workspaces if item['id'] > 0})
        focused = next((item.get('address') for item in clients if item.get('focusHistoryID') == 0), None)
        for connector in list(self.bars):
            if layer.monitor_named(connector) is None:
                self.bars.pop(connector).destroy()
        for monitor in monitors:
            connector = monitor['name']
            gdk_monitor = layer.monitor_named(connector)
            if gdk_monitor is None:
                continue
            bar = self.bars.get(connector)
            if bar is None:
                bar = self.bars[connector] = Bar(self.app, gdk_monitor)
            active = monitor['activeWorkspace']['id']
            windows = sorted((item for item in clients if item['workspace']['id'] == active and item['mapped']),
                             key=lambda item: (item['at'][0], item['at'][1]))
            bar.cluster.set_apps([(item['address'], *self.apps.lookup(item['class'] or item['initialClass']),
                                   item['address'] == focused) for item in windows])
            bar.cluster.set_workspaces(numbers, active)
        return GLib.SOURCE_REMOVE
