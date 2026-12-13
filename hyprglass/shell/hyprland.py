"""Hyprland's IPC sockets: requests on .socket.sock, an event stream on .socket2.sock."""
import json
import os
from pathlib import Path
import socket

from gi.repository import GLib


def _socket_dir():
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}'))
    return runtime / 'hypr' / os.environ.get('HYPRLAND_INSTANCE_SIGNATURE', '')


def request(command):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(2)
        client.connect(str(_socket_dir() / '.socket.sock'))
        client.sendall(command.encode())
        chunks = []
        while chunk := client.recv(65536):
            chunks.append(chunk)
    return b''.join(chunks).decode(errors='replace')


def query(name):
    return json.loads(request('j/' + name))


def lua(code):
    return request('eval ' + code)


def focus_workspace(number):
    lua(f'hl.dispatch(hl.dsp.focus({{workspace = {int(number)}}}))')


def focus_window(address):
    lua(f'hl.dispatch(hl.dsp.focus({{window = "address:{address}"}}))')


def cursor():
    x, _, y = request('cursorpos').partition(',')
    return float(x), float(y)


def focused_monitor():
    try:
        return next(monitor for monitor in query('monitors') if monitor['focused'])
    except (OSError, ValueError, StopIteration):
        return {'name': '', 'x': 0, 'y': 0, 'width': 1920, 'height': 1080, 'scale': 1}


class Events:
    """Calls `handler(name, data)` on the GTK main loop for every Hyprland event."""

    def __init__(self, handler):
        self.handler = handler
        self.buffer = b''
        self.source = None
        self.client = None
        self.connect()

    def connect(self):
        try:
            self.client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.client.connect(str(_socket_dir() / '.socket2.sock'))
            self.client.setblocking(False)
        except OSError:
            self.client = None
            GLib.timeout_add_seconds(2, self.retry)
            return
        self.source = GLib.io_add_watch(self.client.fileno(), GLib.PRIORITY_DEFAULT,
                                        GLib.IOCondition.IN | GLib.IOCondition.HUP, self.read)

    def retry(self):
        self.connect()
        return GLib.SOURCE_REMOVE

    def read(self, _fd, condition):
        try:
            chunk = self.client.recv(65536)
        except BlockingIOError:
            return GLib.SOURCE_CONTINUE
        except OSError:
            chunk = b''
        if not chunk or condition & GLib.IOCondition.HUP:
            self.client.close()
            self.source = None
            GLib.timeout_add_seconds(2, self.retry)
            return GLib.SOURCE_REMOVE
        self.buffer += chunk
        *lines, self.buffer = self.buffer.split(b'\n')
        for line in lines:
            name, _, data = line.decode(errors='replace').partition('>>')
            self.handler(name, data)
        return GLib.SOURCE_CONTINUE
