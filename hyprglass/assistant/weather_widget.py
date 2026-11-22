from datetime import datetime, timezone
import json
import logging
import cairo
import gi

gi.require_foreign('cairo')
from gi.repository import Gdk, GLib, Gtk, Pango, Gtk4LayerShell as Layer
from hyprglass.assistant.spotify import Spotify
from hyprglass.assistant.weather import CITY, LATITUDE, LONGITUDE, REFRESH_SECONDS, WeatherReport, fetch_weather
from hyprglass.paths import DATA
from hyprglass.waybar.geometry import read_bar_gaps
from hyprglass.wallpapers.state import atomic_text


POSITIONS = DATA / 'weather-positions.json'


class WeatherWindow(Gtk.ApplicationWindow):
    WIDTH = 284

    def __init__(self, app, monitor, spotify, manual_position, save_position):
        super().__init__(application=app, title=f'{CITY} weather and Spotify')
        self.monitor = monitor
        self.gap = None
        self.geometry = None
        self.manual_position = manual_position
        self.save_position = save_position
        self.drag_origin = None
        self.add_css_class('desktop-widget')
        self.set_decorated(False)
        Layer.init_for_window(self)
        Layer.set_namespace(self, 'hypr-weather')
        Layer.set_layer(self, Layer.Layer.BOTTOM)
        Layer.set_keyboard_mode(self, Layer.KeyboardMode.NONE)
        Layer.set_monitor(self, monitor)
        Layer.set_exclusive_zone(self, -1)
        for edge in (Layer.Edge.TOP, Layer.Edge.LEFT, Layer.Edge.RIGHT, Layer.Edge.BOTTOM):
            Layer.set_anchor(self, edge, True)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.set_size_request(self.WIDTH, -1)
        card.add_css_class('weather-card')
        weather = Gtk.Box(spacing=10)
        weather.set_cursor_from_name('grab')
        card.append(weather)
        self.icon = Gtk.Image.new_from_icon_name('weather-severe-alert-symbolic')
        self.icon.set_pixel_size(28)
        self.icon.add_css_class('weather-icon')
        weather.append(self.icon)
        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        details.set_hexpand(True)
        heading = Gtk.Box(spacing=10)
        city = Gtk.Label(label=CITY, xalign=0, hexpand=True)
        city.add_css_class('weather-city')
        heading.append(city)
        self.temperature = Gtk.Label(label='Loading…')
        self.temperature.add_css_class('weather-temperature')
        heading.append(self.temperature)
        details.append(heading)
        self.conditions = Gtk.Label(label='Current conditions', xalign=0, max_width_chars=28)
        self.conditions.add_css_class('weather-details')
        self.conditions.set_ellipsize(Pango.EllipsizeMode.END)
        details.append(self.conditions)
        self.metrics = Gtk.Label(label='Humidity —  ·  Wind —', xalign=0)
        self.metrics.add_css_class('weather-details')
        details.append(self.metrics)
        coordinates = Gtk.Label(label=f'{LATITUDE:.4f}° N  ·  {LONGITUDE:.4f}° E', xalign=0)
        coordinates.add_css_class('weather-coordinates')
        details.append(coordinates)
        weather.append(details)
        self.weather_section = weather
        card.append(self.spotify_section(spotify))
        self.card = card
        self.desktop = Gtk.Fixed()
        self.desktop.put(card, 0, 0)
        self.set_child(self.desktop)
        drag = Gtk.GestureDrag(button=Gdk.BUTTON_PRIMARY)
        drag.connect('drag-begin', self.start_drag)
        drag.connect('drag-update', self.update_drag)
        drag.connect('drag-end', self.finish_drag)
        drag.connect('cancel', self.cancel_drag)
        self.desktop.add_controller(drag)
        self.connect('realize', lambda *_: self.update_input_region())
        self.geometry_handler = monitor.connect('notify::geometry', self.position)
        self.position()
        self.set_visible(True)

    def position(self, *_):
        if self.drag_origin is not None:
            return
        rect = self.monitor.get_geometry()
        geometry = (rect.x, rect.y, rect.width, rect.height)
        if geometry != self.geometry:
            self.geometry = geometry
            self.gap = None
        if self.manual_position is None:
            center = self.gap.center if self.gap and self.gap.width == rect.width else rect.width * .67
            left, top = round(center - self.WIDTH / 2), self.gap.bottom + 6 if self.gap else 37
        else:
            left, top = self.manual_position
        self.place(left, top, rect)

    def place(self, left, top, rect):
        width, height = self.card_size()
        left = max(4, min(left, rect.width - width - 4))
        top = max(4, min(top, rect.height - height - 4))
        self.coordinates = left, top
        self.desktop.move(self.card, left, top)
        if self.drag_origin is None:
            self.update_input_region()

    def card_size(self):
        width = self.card.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        height = self.card.measure(Gtk.Orientation.VERTICAL, width)[1]
        return width, height

    def update_input_region(self):
        surface = self.get_surface()
        if surface is None:
            return
        if self.drag_origin is not None:
            rect = self.monitor.get_geometry()
            area = cairo.RectangleInt(0, 0, rect.width, rect.height)
        else:
            left, top = self.coordinates
            width, height = self.card_size()
            area = cairo.RectangleInt(left, top, width, height)
        surface.set_input_region(cairo.Region(area))
        # Commit the Wayland input region before the pointer leaves the card.
        self.desktop.queue_draw()

    def start_drag(self, gesture, x, y):
        picked = self.desktop.pick(x, y, Gtk.PickFlags.DEFAULT)
        if picked is None or (picked != self.weather_section and not picked.is_ancestor(self.weather_section)):
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        self.drag_origin = self.coordinates
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self.desktop.set_cursor_from_name('grabbing')
        self.weather_section.set_cursor_from_name('grabbing')
        self.update_input_region()

    def update_drag(self, gesture, dx, dy):
        if self.drag_origin is not None:
            left, top = self.drag_origin
            self.place(left + round(dx), top + round(dy), self.monitor.get_geometry())

    def finish_drag(self, gesture, dx, dy):
        if self.drag_origin is None:
            return
        origin = self.drag_origin
        self.update_drag(gesture, dx, dy)
        self.end_drag()
        if self.coordinates != origin:
            self.manual_position = self.coordinates
            self.save_position(self.monitor.get_connector(), self.manual_position)

    def cancel_drag(self, *_):
        if self.drag_origin is not None:
            self.place(*self.drag_origin, self.monitor.get_geometry())
            self.end_drag()

    def end_drag(self):
        self.drag_origin = None
        self.desktop.set_cursor(None)
        self.weather_section.set_cursor_from_name('grab')
        self.update_input_region()

    def spotify_section(self, spotify):
        row = Gtk.Box(spacing=6)
        row.add_css_class('spotify-section')
        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        self.song = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=18)
        self.song.add_css_class('weather-city')
        self.artist = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=18)
        self.artist.add_css_class('weather-details')
        details.append(self.song)
        details.append(self.artist)
        row.append(details)
        transport = Gtk.Box(spacing=3, valign=Gtk.Align.CENTER)
        self.previous, self.play, self.next = [
            self.media_button(icon, name, lambda _, method=method: spotify.command(method))
            for icon, name, method in (
                ('media-skip-backward-symbolic', 'Previous track', 'Previous'),
                ('media-playback-start-symbolic', 'Play', 'PlayPause'),
                ('media-skip-forward-symbolic', 'Next track', 'Next'),
            )
        ]
        for button in (self.previous, self.play, self.next):
            transport.append(button)
        row.append(transport)
        return row

    def media_button(self, icon, name, clicked):
        button = Gtk.Button.new_from_icon_name(icon)
        button.set_tooltip_text(name)
        button.update_property([Gtk.AccessibleProperty.LABEL], [name])
        button.connect('clicked', clicked)
        return button

    def update_spotify(self, playback):
        self.song.set_text((playback.title or 'Spotify') if playback else 'Spotify')
        self.artist.set_text((playback.artist or ('Spotify' if playback.title else 'Choose a track'))
                             if playback else 'Open Spotify to play music')
        self.previous.set_sensitive(bool(playback and playback.can_previous))
        self.play.set_sensitive(bool(playback and playback.can_toggle))
        self.next.set_sensitive(bool(playback and playback.can_next))
        playing = playback is not None and playback.playing
        name = 'Pause' if playing else 'Play'
        self.play.set_icon_name('media-playback-pause-symbolic' if playing else 'media-playback-start-symbolic')
        self.play.set_tooltip_text(name)
        self.play.update_property([Gtk.AccessibleProperty.LABEL], [name])

    def update(self, report):
        now = datetime.now(timezone.utc)
        self.temperature.set_text(report.temperature(now))
        if report.weather:
            weather = report.weather
            self.conditions.set_text(f'{weather.condition} · Feels like {weather.apparent_temperature_c:.0f}°C')
            self.metrics.set_text(f'Humidity {weather.humidity_percent:.0f}%  ·  Wind {weather.wind_kmh:.0f} km/h')
        else:
            self.conditions.set_text('Weather unavailable' if report.failed else 'Current conditions')
            self.metrics.set_text('Humidity —  ·  Wind —')
        self.icon.set_from_icon_name(report.weather.icon if report.weather else 'weather-severe-alert-symbolic')
        self.weather_section.set_tooltip_text(
            f'{report.weather.condition} · {report.weather.observed_at.astimezone().strftime("%H:%M")}\n'
            f'Feels like {report.weather.apparent_temperature_c:.0f}°C · '
            f'Humidity {report.weather.humidity_percent:.0f}% · Wind {report.weather.wind_kmh:.0f} km/h\n'
            f'{"Last available reading · " if report.stale(now) else ""}Open-Meteo'
            if report.weather else 'Weather unavailable · Open-Meteo' if report.failed
            else 'Loading current weather · Open-Meteo'
        )
        if report.stale(now) or report.failed:
            self.add_css_class('weather-stale')
        else:
            self.remove_css_class('weather-stale')

    def dispose(self):
        self.monitor.disconnect(self.geometry_handler)
        self.destroy()


class WeatherWidgets:
    def __init__(self, app, run_async, connection):
        self.app = app
        self.run_async = run_async
        self.report = WeatherReport()
        self.busy = False
        self.closed = False
        self.position_busy = False
        self.windows = {}
        self.positions = {}
        try:
            saved = json.loads(POSITIONS.read_text())
            if isinstance(saved, dict):
                self.positions = {name: tuple(position) for name, position in saved.items()
                                  if isinstance(position, list) and len(position) == 2
                                  and all(type(part) is int for part in position)}
        except (OSError, ValueError):
            pass
        self.spotify = Spotify(connection, self.render_spotify)
        self.monitors = Gdk.Display.get_default().get_monitors()
        self.monitor_handler = self.monitors.connect('items-changed', self.rebuild)
        self.rebuild()
        self.timer = GLib.timeout_add_seconds(REFRESH_SECONDS, self.refresh)
        self.position_timer = GLib.timeout_add_seconds(5, self.refresh_positions)
        self.refresh_positions()
        self.refresh()

    def rebuild(self, *_):
        monitors = [self.monitors.get_item(index) for index in range(self.monitors.get_n_items())]
        for monitor in list(self.windows):
            if monitor not in monitors:
                self.windows.pop(monitor).dispose()
        for monitor in monitors:
            if monitor not in self.windows:
                self.windows[monitor] = WeatherWindow(self.app, monitor, self.spotify,
                                                      self.positions.get(monitor.get_connector()),
                                                      self.save_position)
        self.render()
        self.render_spotify()

    def save_position(self, connector, position):
        self.positions[connector] = position
        try:
            atomic_text(POSITIONS, json.dumps(self.positions) + '\n')
        except OSError as error:
            logging.warning('Could not save weather position: %s', error)

    def render_spotify(self):
        playback = self.spotify.playback
        for window in self.windows.values():
            window.update_spotify(playback)

    def refresh_positions(self):
        if self.closed or self.position_busy:
            return not self.closed
        if all(window.gap is not None or window.manual_position is not None
               for window in self.windows.values()):
            return True
        self.position_busy = True
        self.run_async(read_bar_gaps, self.positioned, lambda _error: self.positioned([]))
        return True

    def positioned(self, gaps):
        self.position_busy = False
        if self.closed:
            return
        for monitor, window in self.windows.items():
            if window.gap is not None or window.manual_position is not None:
                continue
            width = monitor.get_geometry().width
            gap = next((gap for gap in gaps if gap.width == width), None)
            if gap is not None:
                window.gap = gap
                window.position()

    def render(self):
        for window in self.windows.values():
            window.update(self.report)

    def refresh(self):
        if self.closed or self.busy:
            return not self.closed
        self.busy = True
        self.render()
        self.run_async(fetch_weather, self.loaded, self.failed)
        return True

    def loaded(self, weather):
        self.busy = False
        if not self.closed:
            self.report = WeatherReport(weather)
            self.render()

    def failed(self, _message):
        self.busy = False
        if not self.closed:
            self.report = self.report.unavailable()
            self.render()

    def close(self):
        self.closed = True
        self.spotify.close()
        GLib.source_remove(self.timer)
        GLib.source_remove(self.position_timer)
        self.monitors.disconnect(self.monitor_handler)
        for window in self.windows.values():
            window.dispose()
        self.windows.clear()
