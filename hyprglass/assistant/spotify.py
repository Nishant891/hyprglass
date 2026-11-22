from dataclasses import dataclass

from gi.repository import Gio, GLib


@dataclass(frozen=True)
class Playback:
    title: str
    artist: str
    playing: bool
    can_toggle: bool
    can_previous: bool
    can_next: bool


class Spotify:
    def __init__(self, connection, changed):
        self.proxy = None
        self.changed = changed
        self.cancellable = Gio.Cancellable()
        Gio.DBusProxy.new(connection, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None,
                          'org.mpris.MediaPlayer2.spotify', '/org/mpris/MediaPlayer2',
                          'org.mpris.MediaPlayer2.Player', self.cancellable, self.ready)

    def ready(self, _connection, result):
        try:
            proxy = Gio.DBusProxy.new_finish(result)
        except GLib.Error:
            return
        if self.cancellable.is_cancelled():
            return
        self.proxy = proxy
        self.handlers = (
            proxy.connect('notify::g-name-owner', self.properties_changed),
            proxy.connect('g-properties-changed', self.properties_changed),
        )
        self.changed()

    def properties_changed(self, *_):
        self.changed()

    @property
    def playback(self):
        if self.proxy is None or not self.proxy.get_name_owner():
            return None

        def read(name, default=False):
            value = self.proxy.get_cached_property(name)
            return value.unpack() if value is not None else default

        metadata = read('Metadata', {})
        playing = read('PlaybackStatus') == 'Playing'
        return Playback(metadata.get('xesam:title', ''),
                        ', '.join(metadata.get('xesam:artist', [])), playing,
                        read('CanPause' if playing else 'CanPlay'),
                        read('CanGoPrevious'), read('CanGoNext'))

    def command(self, method):
        if self.proxy is not None and self.proxy.get_name_owner():
            self.proxy.call(method, None, Gio.DBusCallFlags.NO_AUTO_START, 2000,
                            self.cancellable, self.command_finished)

    @staticmethod
    def command_finished(proxy, result):
        try:
            proxy.call_finish(result)
        except GLib.Error:
            pass

    def close(self):
        self.cancellable.cancel()
        if self.proxy is not None:
            for handler in self.handlers:
                self.proxy.disconnect(handler)
            self.proxy = None
