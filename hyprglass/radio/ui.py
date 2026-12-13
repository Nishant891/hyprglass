"""Dialogs for the radio menus, shown by the shell (shell/popups.py Chooser)."""
import fcntl
import html
import json
import os
from pathlib import Path
import subprocess
import time

from hyprglass.paths import COMMAND
RUNTIME = Path(os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}'))
TOGGLE = object()

def notify(title, text):
    subprocess.run(['notify-send', '-a', title, title, html.escape(text)], check=False)

LINGER = {'wifi', 'bluetooth'}  # menus that act on an answer and then ask again


def _send(request):
    """Send one request to the shell's chooser; returns its JSON answer, or None."""
    result = subprocess.run([str(COMMAND), 'choose', json.dumps(request)], capture_output=True, text=True)
    if result.returncode:
        if result.stderr.strip():
            notify(request['kind'].title(), 'Could not open the menu: ' + result.stderr.strip()[:300])
        return None
    try:
        return json.loads(result.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {}


def choose(kind, title, rows=None, secret=False, message=None, powered=None):
    """Ask through the shell's popup. Returns a row index, the typed text, TOGGLE when
    the power switch was flipped, or None when dismissed."""
    with (RUNTIME / f'hypr-{kind}-dialog.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return None
        answer = _send({'kind': kind, 'title': display(title), 'message': display(message or ''),
                        'rows': None if rows is None else [display(row) for row in rows],
                        'secret': secret, 'powered': powered, 'linger': kind in LINGER})
    if answer is None:
        return None
    if answer.get('toggle') and powered is not None:
        return TOGGLE
    if rows is not None:
        index = answer.get('index')
        return index if isinstance(index, int) and 0 <= index < len(rows) else None
    text = answer.get('text')
    return text if isinstance(text, str) else None


def status(kind, message):
    """Show progress on the menu's card; False once the user has closed it."""
    answer = _send({'kind': kind, 'status': display(message)})
    return bool(answer and answer.get('open'))


def wait(kind, message, running, start_within=3, timeout=90):
    """Keep the card up with `message` while running() is true (it may take a moment to
    become true). Returns False if the user closed the card meanwhile."""
    began = checked = time.monotonic() - 1
    seen = False
    while time.monotonic() - began < timeout:
        now = time.monotonic()
        if now - checked >= 1:
            if not status(kind, message):
                return False
            checked = now
        if running():
            seen = True
        elif seen or now - began > start_within:
            return True
        time.sleep(0.2)
    return True


def done(kind):
    """Close the menu's card, unless it is waiting on another question."""
    _send({'kind': kind, 'done': True})


def display(text):
    return ''.join(c if c.isprintable() else ' ' for c in str(text))

def write_state(kind, **data):
    path = RUNTIME / f'hypr-{kind}-state.json'
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data))
    tmp.replace(path)

def read_state(kind):
    try:
        return json.loads((RUNTIME / f'hypr-{kind}-state.json').read_text())
    except (OSError, ValueError):
        return {}
