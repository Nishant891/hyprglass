"""Spring motion driven by a widget's frame clock.

A spring is described the way Apple describes it: `response` is roughly how long
one oscillation takes, `damping` is the damping ratio (1 settles without overshoot).
Retargeting keeps the current velocity, so an interrupted move bends instead of
restarting.
"""
import math

from gi.repository import GLib, Gtk

STEP = 1 / 240


class Spring:
    def __init__(self, widget, value=0.0, response=0.42, damping=0.86, changed=None, settled=None):
        self.widget = widget
        self.value = self.target = float(value)
        self.velocity = 0.0
        self.stiffness = (2 * math.pi / response) ** 2
        self.friction = 4 * math.pi * damping / response
        self.changed = changed or (lambda _value: widget.queue_draw())
        self.settled = settled
        self.tick = None
        self.last = None

    @property
    def moving(self):
        return self.tick is not None

    def to(self, target, animate=True):
        self.target = float(target)
        if not animate or not Gtk.Settings.get_default().get_property('gtk-enable-animations'):
            self.jump(target)
            return
        if self.tick is None:
            self.last = None
            self.tick = self.widget.add_tick_callback(self.advance)

    def jump(self, value):
        if self.tick is not None:
            self.widget.remove_tick_callback(self.tick)
            self.tick = None
        self.value = self.target = float(value)
        self.velocity = 0.0
        self.changed(self.value)
        if self.settled:
            self.settled(self.value)

    def advance(self, _widget, clock):
        now = clock.get_frame_time() / 1_000_000
        elapsed = min(now - self.last, 0.05) if self.last is not None else 1 / 60
        self.last = now
        while elapsed > 0:
            step = min(STEP, elapsed)
            force = self.stiffness * (self.target - self.value) - self.friction * self.velocity
            self.velocity += force * step
            self.value += self.velocity * step
            elapsed -= step
        resting = abs(self.target - self.value) < 0.001 and abs(self.velocity) < 0.01
        if resting:
            self.value, self.velocity = self.target, 0.0
        self.changed(self.value)
        if resting:
            self.tick = None
            if self.settled:
                self.settled(self.value)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE
