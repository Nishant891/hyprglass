"""A fullscreen wallpaper carousel backed by Hyprpaper.

Cards keep one size and are scaled on the GPU, and their position follows a spring,
so motion stays sub-pixel smooth. Applying zooms the chosen card to fill the screen,
bar included, while its palette is worked out. Hyprpaper and every themed surface
switch underneath, out of sight, and the picker then fades out over the identical
image, so the wallpaper and the recoloured bar appear together.
"""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import subprocess

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gtk4LayerShell', '1.0')
gi.require_version('GdkPixbuf', '2.0')
gi.require_version('Graphene', '1.0')
from gi.repository import Gdk, GdkPixbuf, GLib, Graphene, Gsk, Gtk, Gtk4LayerShell as Layer

from hyprglass import theme
from hyprglass.shell import design as d
from hyprglass.shell.motion import Spring
from hyprglass.wallpapers.state import active_wallpapers, apply_wallpaper, images, saved_wallpapers

LOADER = ThreadPoolExecutor(max_workers=2, thread_name_prefix='wallpaper-preview')
SHRINK = 0.78
SPACING = 24
VISIBLE = 3.5
SCROLL_PER_CARD = 140
# Hyprpaper takes 0.1-0.3 s to decode a large image, so the switch starts once the hero
# is within a few pixels of filling the window; by the time the new wallpaper and
# palette land, it has.
SWITCH_AT = 0.98
# Time for Waybar's restyle and Hyprpaper's new frame to reach the screen before
# the picker uncovers them.
REVEAL_SETTLE_MS = 60


@lru_cache(maxsize=24)
def thumbnail(path, modified):
    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 720, 720, True)
    return Gdk.Texture.new_for_pixbuf(pixbuf.apply_embedded_orientation())


def full_image(path):
    pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(path)).apply_embedded_orientation()
    return Gdk.Texture.new_for_pixbuf(pixbuf)


def cover(texture, width, height):
    """The rectangle a texture fills when scaled to cover width x height, centred."""
    scale = max(width / texture.get_width(), height / texture.get_height())
    shown_width, shown_height = texture.get_width() * scale, texture.get_height() * scale
    return Graphene.Rect().init((width - shown_width) / 2, (height - shown_height) / 2, shown_width, shown_height)


class Carousel(Gtk.Widget):
    def __init__(self, selected, activated):
        super().__init__(hexpand=True, vexpand=True)
        self.selected = selected
        self.activated = activated
        self.cards = []
        self.paths = []
        self.loaded = set()
        self.target = 0
        self.wheel = 0.0
        self.position = Spring(self, response=0.48, damping=0.88, changed=lambda _v: self.queue_allocate())
        self.entrance = Spring(self, response=0.5, damping=0.86)
        self.hero = Spring(self, response=0.55, damping=0.92, changed=self.hero_moved)
        self.hero_texture = None
        self.at_switch = None
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        scroll.connect('scroll', self.scroll)
        scroll.connect('scroll-end', lambda *_: self.snap())
        self.add_controller(scroll)

    def set_images(self, paths, current, load):
        for card in self.cards:
            card.unparent()
        self.cards = []
        self.paths = paths
        for index, path in enumerate(paths):
            picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.COVER)
            card = Gtk.Button(child=picture, css_classes=['wallpaper-card'])
            card.set_overflow(Gtk.Overflow.HIDDEN)
            card.update_property([Gtk.AccessibleProperty.LABEL], [path.name])
            card.connect('clicked', lambda _card, item=index: self.choose(item))
            card.set_parent(self)
            self.cards.append(card)
        self.loaded = set()
        self.load = load
        self.target = paths.index(current) if current in paths else 0
        self.position.jump(self.target)
        self.hero.jump(0)
        self.hero_texture = None
        self.select(self.target)
        self.entrance.jump(0)
        self.entrance.to(1)

    def choose(self, index):
        if index == self.target and abs(self.position.value - index) < 0.05:
            self.activated()
        else:
            self.select(index)

    def select(self, index):
        if not self.cards:
            return
        index = max(0, min(len(self.cards) - 1, index))
        self.target = index
        for item, card in enumerate(self.cards):
            (card.add_css_class if item == index else card.remove_css_class)('selected')
            if abs(item - index) > 4:
                card.get_child().set_paintable(None)
                self.loaded.discard(item)
            if abs(item - index) <= 3 and item not in self.loaded:
                self.loaded.add(item)
                self.load(self.paths[item], card.get_child())
        self.selected(self.paths[index], index, len(self.cards))
        self.position.to(index)

    def scroll(self, controller, dx, dy):
        delta = dx if abs(dx) > abs(dy) else dy
        if controller.get_unit() == Gdk.ScrollUnit.WHEEL:
            self.select(self.target + (1 if delta > 0 else -1))
            return True
        self.wheel += delta / SCROLL_PER_CARD
        follow = max(-0.45, min(len(self.cards) - 0.55, self.target + self.wheel))
        self.position.to(follow)
        if abs(self.wheel) >= 0.5:
            step = round(self.wheel)
            self.wheel -= step
            self.select(self.target + step)
            self.position.to(follow)
        return True

    def snap(self):
        if self.wheel:
            self.wheel = 0.0
            self.position.to(self.target)

    def hero_moved(self, value):
        """Calls `at_switch` once, when the hero has all but filled the window."""
        self.queue_draw()
        if value >= SWITCH_AT and self.at_switch:
            at_switch, self.at_switch = self.at_switch, None
            at_switch()

    def do_measure(self, _orientation, _for_size):
        return (0, 0, -1, -1)

    def base(self, width, height):
        return min(380, height * 0.78, width * 0.38)

    def layout(self, index, width, height):
        """Centre x, centre y and scale of card `index` at the current position."""
        base = self.base(width, height)
        distance = index - self.position.value
        magnitude = abs(distance)
        scale = SHRINK ** magnitude
        offset = base * (1 + SHRINK) / 2 * (1 - SHRINK ** magnitude) / (1 - SHRINK) + SPACING * magnitude
        return width / 2 + (offset if distance >= 0 else -offset), height / 2, scale

    def do_size_allocate(self, width, height, _baseline):
        base = round(self.base(width, height))
        for index, card in enumerate(self.cards):
            visible = abs(index - self.position.value) < VISIBLE
            card.set_child_visible(visible)
            if not visible:
                continue
            x, y, scale = self.layout(index, width, height)
            transform = (Gsk.Transform.new().translate(Graphene.Point().init(x, y))
                         .scale(scale, scale).translate(Graphene.Point().init(-base / 2, -base / 2)))
            card.allocate(base, base, -1, transform)

    def do_snapshot(self, snapshot):
        entrance = d.clamp(self.entrance.value, 0, 1.05)
        hero = d.clamp(self.hero.value)
        width, height = self.get_width(), self.get_height()
        snapshot.save()
        snapshot.translate(Graphene.Point().init(width / 2, height / 2 + (1 - entrance) * 24))
        grow = d.lerp(0.94, 1, entrance)
        snapshot.scale(grow, grow)
        snapshot.translate(Graphene.Point().init(-width / 2, -height / 2))
        snapshot.push_opacity(d.clamp(entrance) * (1 - hero))
        order = sorted(range(len(self.cards)), key=lambda item: abs(item - self.position.value), reverse=True)
        for index in order:
            if self.cards[index].get_child_visible():
                self.snapshot_child(self.cards[index], snapshot)
        snapshot.pop()
        snapshot.restore()
        if hero > 0.001:
            self.draw_hero(snapshot, width, height, hero)

    def draw_hero(self, snapshot, width, height, progress):
        """The chosen card growing to cover the whole window, not just the carousel,
        so the bar is out of sight while it takes the new palette."""
        picture = self.cards[self.target].get_child()
        texture = self.hero_texture or picture.get_paintable()
        if texture is None:
            return
        window = self.get_root()
        placed, origin = self.compute_point(window, Graphene.Point().init(0, 0))
        left, top = (-origin.x, -origin.y) if placed else (0, 0)
        base = self.base(width, height)
        x, y, scale = self.layout(self.target, width, height)
        side = base * scale
        start = (x - side / 2, y - side / 2, side, side)
        end = (left, top, window.get_width(), window.get_height())
        rect = Graphene.Rect().init(*(d.lerp(begin, finish, progress) for begin, finish in zip(start, end)))
        radius = d.lerp(d.RADIUS, 0, progress)
        clip = Gsk.RoundedRect()
        clip.init_from_rect(rect, radius)
        snapshot.push_rounded_clip(clip)
        shown = cover(texture, rect.get_width(), rect.get_height())
        snapshot.save()
        snapshot.translate(rect.get_top_left())
        snapshot.append_texture(texture, shown)
        snapshot.restore()
        snapshot.pop()


class WallpaperPicker(Gtk.ApplicationWindow):
    def __init__(self, app, focused_monitor, run_async):
        super().__init__(application=app, title='Wallpapers', decorated=False)
        self.focused_monitor = focused_monitor
        self.run_async = run_async
        self.applying = False
        self.add_css_class('desktop-widget')
        Layer.init_for_window(self)
        Layer.set_namespace(self, 'hypr-wallpapers')
        Layer.set_layer(self, Layer.Layer.OVERLAY)
        Layer.set_exclusive_zone(self, -1)
        Layer.set_keyboard_mode(self, Layer.KeyboardMode.EXCLUSIVE)
        for edge in (Layer.Edge.TOP, Layer.Edge.BOTTOM, Layer.Edge.LEFT, Layer.Edge.RIGHT):
            Layer.set_anchor(self, edge, True)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, css_classes=['wallpaper-backdrop'])
        self.carousel = Carousel(lambda *_: self.status.set_visible(False), self.apply)
        root.append(self.carousel)
        self.status = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, css_classes=['muted'], visible=False)
        root.append(self.status)
        self.set_child(root)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect('key-pressed', self.key)
        self.add_controller(keys)

    def open(self):
        if self.applying:
            return
        self.monitor = self.focused_monitor()
        for monitor in Gdk.Display.get_default().get_monitors():
            if monitor.get_connector() == self.monitor['name']:
                Layer.set_monitor(self, monitor)
                break
        paths = images()
        try:
            active = active_wallpapers()
        except (OSError, subprocess.SubprocessError):
            active = saved_wallpapers()
        current = active.get(self.monitor['name'])
        if current and current not in paths:
            paths.insert(0, current)
        self.carousel.set_images(paths, current, self.load)
        self.status.set_visible(False)
        self.present()

    def load(self, path, picture):
        def ready(future):
            def update():
                card = picture.get_parent()
                if card is None or card.get_parent() != self.carousel:
                    return False
                try:
                    picture.set_paintable(future.result())
                except (OSError, GLib.Error):
                    picture.set_tooltip_text('Could not preview ' + path.name)
                return False
            GLib.idle_add(update)
        LOADER.submit(lambda: thumbnail(path, path.stat().st_mtime_ns)).add_done_callback(ready)

    def key(self, _controller, key, _code, _state):
        if self.applying:
            return True
        carousel = self.carousel
        if key == Gdk.KEY_Escape:
            self.set_visible(False)
        elif key in (Gdk.KEY_Left, Gdk.KEY_Up):
            carousel.select(carousel.target - 1)
        elif key in (Gdk.KEY_Right, Gdk.KEY_Down):
            carousel.select(carousel.target + 1)
        elif key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.apply()
        elif key == Gdk.KEY_Home:
            carousel.select(0)
        elif key == Gdk.KEY_End:
            carousel.select(len(carousel.cards) - 1)
        else:
            return False
        return True

    def apply(self):
        if self.applying or not self.carousel.cards:
            return
        self.applying = True
        path = self.carousel.paths[self.carousel.target]
        state = {'zoomed': False, 'loaded': False, 'coloured': False, 'colours': None}

        def switch():
            if state['zoomed'] and state['loaded'] and state['coloured']:
                self.run_async(lambda: apply_wallpaper(self.monitor['name'], path, state['colours']),
                               applied, failed)

        def zoomed():
            state['zoomed'] = True
            switch()

        def loaded(texture):
            self.carousel.hero_texture = texture
            self.carousel.queue_draw()
            state['loaded'] = True
            switch()

        def coloured(colours):
            state['colours'], state['coloured'] = colours, True
            switch()

        def applied(_result):
            app = self.get_application()
            if hasattr(app, 'apply_theme'):
                app.apply_theme()
            GLib.timeout_add(REVEAL_SETTLE_MS, finish)

        def finish():
            self.set_visible(False)
            self.applying = False
            return False

        def failed(error):
            self.carousel.at_switch = None
            self.carousel.hero.to(0)
            self.applying = False
            self.status.set_text('Could not apply wallpaper: ' + error)
            self.status.set_visible(True)

        theme.restyle_waybar()  # wakes its file watcher, so the restyle at the switch lands within a frame
        self.carousel.at_switch = zoomed
        self.carousel.hero.to(1)
        self.run_async(lambda: full_image(path), loaded, failed)
        # A palette that cannot be made here is tried again, and reported, by apply_wallpaper.
        self.run_async(lambda: theme.palette(path), coloured, lambda _error: coloured(None))
