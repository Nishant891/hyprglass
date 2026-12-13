"""Popups that open from a bar item. Their top edge sits on the line where windows
begin and one side lines up with the item: the left edge for items on the left of
the bar, the right edge for items on the right. They grow out of that corner."""
import calendar
from datetime import date
import subprocess

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Graphene', '1.0')
from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk, Pango

from hyprglass.shell import design as d
from hyprglass.shell import hyprland, layer
from hyprglass.shell.motion import Spring


class Sheet(Gtk.Widget):
    """A full-monitor transparent layer holding one card at an anchor point."""

    def __init__(self, card, dismiss, closed):
        super().__init__(hexpand=True, vexpand=True)
        self.card = card
        self.card.set_parent(self)
        self.dismiss = dismiss
        self.anchor = (d.GAP, d.CONTENT_TOP)
        self.origin, self.edge = d.GAP, 'left'
        self.size = (0, 0)
        self.reveal = Spring(self, response=0.34, damping=0.86, settled=lambda value: value <= 0.01 and closed())
        click = Gtk.GestureClick()
        click.connect('pressed', self.pressed)
        self.add_controller(click)

    def pressed(self, gesture, _count, x, y):
        left, top = self.anchor
        width, height = self.size
        if not (left <= x <= left + width and top <= y <= top + height):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.dismiss()

    def do_measure(self, _orientation, _for_size):
        return (0, 0, -1, -1)

    def do_size_allocate(self, width, height, _baseline):
        card_width, card_height = layer.size_of(self.card)
        left = self.origin - (card_width if self.edge == 'right' else 0)
        left = min(left, width - card_width - d.GAP)
        self.anchor = (max(d.GAP, left), self.anchor[1])
        self.size = (card_width, card_height)
        transform = Gsk.Transform.new().translate(Graphene.Point().init(*self.anchor))
        self.card.allocate(card_width, card_height, -1, transform)

    def do_snapshot(self, snapshot):
        progress = d.clamp(self.reveal.value, 0, 1.05)
        if progress <= 0.001:
            return
        left, top = self.anchor
        width, height = self.size
        corner = left + width if self.edge == 'right' else left
        scale = d.lerp(0.92, 1.0, progress)
        snapshot.save()
        snapshot.translate(Graphene.Point().init(corner, top + d.lerp(-8, 0, progress)))
        snapshot.scale(scale, scale)
        snapshot.translate(Graphene.Point().init(-corner, -top))
        snapshot.push_opacity(d.clamp(progress))
        path = d.rectangle(left, top, width, height, d.RADIUS)
        d.fill(snapshot, path, d.SOLID)
        d.stroke(snapshot, path, d.OUTLINE, alpha=0.6)
        self.snapshot_child(self.card, snapshot)
        snapshot.pop()
        snapshot.restore()


class Popup(Gtk.ApplicationWindow):
    namespace = 'hypr-popup'

    def __init__(self, app, title):
        super().__init__(application=app, title=title)
        layer.setup(self, self.namespace, 'overlay', ('top', 'bottom', 'left', 'right'), keyboard='demand')
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=d.PADDING, css_classes=['popup'])
        self.sheet = Sheet(self.card, self.dismiss, lambda: self.set_visible(False))
        self.set_child(self.sheet)
        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self.key)
        self.add_controller(keys)

    @property
    def showing(self):
        return self.get_visible() and self.sheet.reveal.target > 0

    def open_at(self, x, edge='left'):
        """Open with the card's `edge` side at x."""
        if self.showing and self.sheet.edge == edge and self.sheet.origin == x:
            self.sheet.queue_allocate()
            return
        layer.move_to(self, layer.monitor_named(hyprland.focused_monitor()['name']))
        self.sheet.origin, self.sheet.edge = x, edge
        self.sheet.reveal.jump(0)
        self.present()
        self.sheet.queue_allocate()
        self.sheet.reveal.to(1)

    def dismiss(self):
        if self.get_visible():
            self.sheet.reveal.to(0)

    def key(self, _controller, key, _code, _state):
        if key == Gdk.KEY_Escape:
            self.dismiss()
            return True
        return False


def button(text, action, css=None, tip=None):
    item = Gtk.Button(label=text, css_classes=[css] if css else [])
    item.connect('clicked', lambda *_: action())
    if tip:
        item.set_tooltip_text(tip)
    return item


class Calendar(Popup):
    namespace = 'hypr-calendar'

    def __init__(self, app):
        super().__init__(app, 'Calendar')
        self.month = date.today().replace(day=1)
        header = Gtk.Box(spacing=d.PADDING // 2)
        header.append(button('‹', lambda: self.move(-1), 'round', 'Previous month'))
        self.title = Gtk.Label(hexpand=True, css_classes=['heading'])
        header.append(self.title)
        header.append(button('›', lambda: self.move(1), 'round', 'Next month'))
        self.card.append(header)
        self.grid = Gtk.Grid(row_spacing=2, column_spacing=2, column_homogeneous=True)
        self.card.append(self.grid)
        self.draw()

    def open_at(self, x, edge='left'):
        if self.month != date.today().replace(day=1):
            self.month = date.today().replace(day=1)
            self.draw()
        super().open_at(x, edge)

    def move(self, delta):
        month = self.month.year * 12 + self.month.month - 1 + delta
        self.month = date(month // 12, month % 12 + 1, 1)
        self.draw()

    def draw(self):
        while child := self.grid.get_first_child():
            self.grid.remove(child)
        self.title.set_text(self.month.strftime('%B %Y'))
        for column, day in enumerate(('M', 'T', 'W', 'T', 'F', 'S', 'S')):
            self.grid.attach(Gtk.Label(label=day, css_classes=['muted', 'calendar-day']), column, 0, 1, 1)
        today = date.today()
        for row, week in enumerate(calendar.monthcalendar(self.month.year, self.month.month), 1):
            for column, day in enumerate(week):
                cell = Gtk.Label(label=str(day) if day else '', css_classes=['calendar-day'])
                if day and date(self.month.year, self.month.month, day) == today:
                    cell.add_css_class('today')
                self.grid.attach(cell, column, row, 1, 1)


class Power(Popup):
    namespace = 'hypr-power'
    ACTIONS = (('Lock', 'system-lock-screen-symbolic', ['hyprlock']),
               ('Reboot', 'system-reboot-symbolic', ['systemctl', 'reboot']))

    def __init__(self, app):
        super().__init__(app, 'Power')
        self.card.set_spacing(2)
        self.card.add_css_class('menu')
        for name, icon, command in self.ACTIONS:
            row = Gtk.Box(spacing=10)
            row.append(Gtk.Image(icon_name=icon, pixel_size=16))
            row.append(Gtk.Label(label=name, xalign=0, hexpand=True))
            item = Gtk.Button(child=row, css_classes=['menu-item'])
            item.connect('clicked', lambda _b, run=command: self.run(run))
            self.card.append(item)

    def run(self, command):
        self.dismiss()
        subprocess.Popen(command, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Chooser(Popup):
    """The Wi-Fi and Bluetooth dialogs: a filterable list, or a text or password field.

    `ask` shows one request and later calls `reply` exactly once with {'index': n},
    {'text': ...}, {'toggle': True}, or {} when dismissed. A menu that lingers keeps
    the card up after an answer, showing progress, until it asks again or is done, so
    scanning or joining a network updates the card in place instead of reopening it.
    """
    EXPIRY = 30
    namespace = 'hypr-radio'
    MARKS = ('✓', '○', '↻', '⏻')

    def __init__(self, app):
        super().__init__(app, 'Network')
        self.card.add_css_class('chooser')
        self.reply = None
        self.closing = None
        self.expiry = None
        self.linger = False
        self.secret = False
        self.query = ''
        header = Gtk.Box(spacing=d.PADDING)
        self.title = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, css_classes=['heading'])
        self.switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.switch.update_property([Gtk.AccessibleProperty.LABEL], ['Power'])
        self.switch_handler = self.switch.connect('notify::active', lambda *_: self.finish({'toggle': True}))
        self.spinner = Gtk.Spinner(valign=Gtk.Align.CENTER, visible=False)
        header.append(self.title)
        header.append(self.spinner)
        header.append(self.switch)
        self.message = Gtk.Label(xalign=0, wrap=True, css_classes=['muted', 'chooser-message'])
        self.entry = Gtk.Entry(hexpand=True)
        self.entry.connect('changed', self.filter)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, css_classes=['chooser-list'])
        self.list.set_filter_func(lambda row: self.query in row.search)
        self.list.connect('row-activated', lambda _list, row: self.finish({'index': row.index}))
        self.scroller = Gtk.ScrolledWindow(child=self.list, propagate_natural_height=True,
                                           max_content_height=9 * 32, hscrollbar_policy=Gtk.PolicyType.NEVER)
        for widget in (header, self.message, self.entry, self.scroller):
            self.card.append(widget)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect('key-pressed', self.navigate)
        self.add_controller(keys)

    def ask(self, request, reply, x):
        self.finish({}, close=False)
        self.cancel_timers()
        self.working(False)
        self.reply = reply
        self.linger = bool(request.get('linger'))
        rows = request.get('rows')
        powered = request.get('powered')
        self.title.set_text(request.get('title') or '')
        self.message.set_text(request.get('message') or '')
        self.message.set_visible(bool(request.get('message')))
        self.switch.set_visible(powered is not None)
        with self.switch.handler_block(self.switch_handler):
            self.switch.set_active(bool(powered))
        self.secret = bool(request.get('secret'))
        self.entry.set_visibility(not self.secret)
        self.entry.set_input_purpose(Gtk.InputPurpose.PASSWORD if self.secret else Gtk.InputPurpose.FREE_FORM)
        self.entry.set_placeholder_text('Password' if self.secret else 'Filter' if rows else '')
        self.entry.set_visible(rows is None or len(rows) > 3)
        self.entry.set_text('')
        while row := self.list.get_row_at_index(0):
            self.list.remove(row)
        for index, text in enumerate(rows or []):
            self.list.append(self.row(index, text))
        self.scroller.set_visible(bool(rows))
        self.select(0)
        self.open_at(x, 'right')
        (self.entry if self.entry.get_visible() else self.list).grab_focus()

    def row(self, index, text):
        mark = text[0] if text[:1] in self.MARKS else ''
        title, *details = text[len(mark):].strip().split('  ·  ')
        content = Gtk.Box(spacing=10)
        content.append(Gtk.Label(label=mark, width_chars=1, css_classes=['chooser-mark']))
        content.append(Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END))
        if details:
            content.append(Gtk.Label(label='  ·  '.join(details), xalign=1, css_classes=['muted', 'chooser-detail']))
        row = Gtk.ListBoxRow(child=content, css_classes=['chooser-row'])
        row.index, row.search = index, text.casefold()
        row.update_property([Gtk.AccessibleProperty.LABEL], [text[len(mark):].strip()])
        return row

    def visible_rows(self):
        rows, index = [], 0
        while row := self.list.get_row_at_index(index):
            if row.get_child_visible():
                rows.append(row)
            index += 1
        return rows

    def select(self, position):
        rows = self.visible_rows()
        if rows:
            row = rows[max(0, min(len(rows) - 1, position))]
            self.list.select_row(row)
            GLib.idle_add(lambda: (self.scroll_to(row), False)[1])

    def scroll_to(self, row):
        bounds = row.compute_bounds(self.list)
        if bounds[0]:
            adjustment = self.scroller.get_vadjustment()
            top, height = bounds[1].get_y(), bounds[1].get_height()
            if top < adjustment.get_value():
                adjustment.set_value(top)
            elif top + height > adjustment.get_value() + adjustment.get_page_size():
                adjustment.set_value(top + height - adjustment.get_page_size())

    def filter(self, _entry):
        if self.secret or not self.scroller.get_visible():
            return
        self.query = self.entry.get_text().casefold()
        self.list.invalidate_filter()
        self.select(0)

    def navigate(self, _controller, key, _code, _state):
        rows = self.visible_rows()
        selected = self.list.get_selected_row()
        position = rows.index(selected) if selected in rows else -1
        if key in (Gdk.KEY_Down, Gdk.KEY_Up) and rows:
            self.select(position + (1 if key == Gdk.KEY_Down else -1))
        elif key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if self.scroller.get_visible():
                if selected in rows:
                    self.finish({'index': selected.index})
            else:
                self.finish({'text': self.entry.get_text()})
        elif key == Gdk.KEY_Escape:
            self.dismiss()
        else:
            return False
        return True

    def finish(self, result, close=True):
        reply, self.reply = self.reply, None
        if reply is not None:
            reply(result)
        if not close:
            return
        if self.linger:
            self.working(True)
        elif self.closing is None:
            # A follow-up question (a PIN after a pairing request) usually arrives at once;
            # waiting a moment lets it reuse the open card instead of closing and reopening.
            self.closing = GLib.timeout_add(160, self.done)

    def working(self, busy, message=None):
        """Dim the card and spin while the menu acts on an answer."""
        self.spinner.set_visible(busy)
        self.spinner.set_spinning(busy)
        for widget in (self.list, self.entry, self.switch):
            widget.set_sensitive(not busy)
        if message is not None:
            self.message.set_text(message)
            self.message.set_visible(bool(message))
        if busy:
            # A menu that dies mid-task never says it is done; do not keep its card forever.
            if self.expiry:
                GLib.source_remove(self.expiry)
            self.expiry = GLib.timeout_add_seconds(self.EXPIRY, self.done)

    def status(self, message):
        """Show progress; False once the card has been closed."""
        if self.reply is not None or not self.showing:
            return False
        self.working(True, message)
        return True

    def done(self):
        self.closing = None
        if self.reply is None:
            self.cancel_timers()
            Popup.dismiss(self)
        return GLib.SOURCE_REMOVE

    def cancel_timers(self):
        for name in ('closing', 'expiry'):
            if getattr(self, name):
                GLib.source_remove(getattr(self, name))
                setattr(self, name, None)

    def dismiss(self):
        self.finish({}, close=False)
        self.cancel_timers()
        self.working(False)
        super().dismiss()
