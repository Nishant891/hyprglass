"""Layer-shell window setup shared by the bar, the popups and the widgets."""
import cairo
import gi
gi.require_version('Gtk4LayerShell', '1.0')
from gi.repository import Gdk, Gtk, Gtk4LayerShell as Layer

EDGES = {'top': Layer.Edge.TOP, 'bottom': Layer.Edge.BOTTOM,
         'left': Layer.Edge.LEFT, 'right': Layer.Edge.RIGHT}
LAYERS = {'top': Layer.Layer.TOP, 'overlay': Layer.Layer.OVERLAY, 'bottom': Layer.Layer.BOTTOM}
KEYBOARD = {'none': Layer.KeyboardMode.NONE, 'demand': Layer.KeyboardMode.ON_DEMAND,
            'exclusive': Layer.KeyboardMode.EXCLUSIVE}


def monitor_list():
    return Gdk.Display.get_default().get_monitors()


def monitors():
    return list(monitor_list())


def monitor_named(connector):
    return next((monitor for monitor in monitors() if monitor.get_connector() == connector), None)


def setup(window, namespace, layer='top', anchors=(), keyboard='none', exclusive=-1, monitor=None):
    window.set_decorated(False)
    window.add_css_class('desktop-widget')
    Layer.init_for_window(window)
    Layer.set_namespace(window, namespace)
    Layer.set_layer(window, LAYERS[layer])
    Layer.set_keyboard_mode(window, KEYBOARD[keyboard])
    Layer.set_exclusive_zone(window, exclusive)
    for edge in anchors:
        Layer.set_anchor(window, EDGES[edge], True)
    if monitor is not None:
        Layer.set_monitor(window, monitor)


def move_to(window, monitor):
    """A layer surface changes output only while unmapped."""
    if monitor is None or Layer.get_monitor(window) == monitor:
        return
    visible = window.get_visible()
    if visible:
        window.set_visible(False)
    Layer.set_monitor(window, monitor)
    if visible:
        window.set_visible(True)


def set_input(window, rectangles):
    surface = window.get_surface()
    if surface is None:
        return
    region = cairo.Region()
    for x, y, width, height in rectangles:
        if width > 0 and height > 0:
            region.union(cairo.RectangleInt(int(x), int(y), int(width + 0.999), int(height + 0.999)))
    surface.set_input_region(region)


def size_of(widget):
    width = widget.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
    return width, widget.measure(Gtk.Orientation.VERTICAL, width)[1]
