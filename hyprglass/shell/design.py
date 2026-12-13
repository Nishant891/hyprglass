"""Design tokens and shape drawing shared by every hyprglass surface.

Spacing sits on a 2 px grid, and every outer gap is GAP: the gap Hyprland leaves
between the bar, the windows and the screen edges. Shapes follow three rules:

    capsule     radius = height / 2            Waybar items
    cluster     radius = CLUSTER_RADIUS        the bar centre
    container   radius = RADIUS                windows, the sidebar, popups
    concentric  radius = parent radius - inset anything nested inside those

Corners are drawn with continuous curvature, so a curve eases into its straight
edges instead of meeting them at a visible kink. Waybar, SwayNC and Hyprland
read the same numbers from their own config files; keep them in step.
"""
import math

import gi
gi.require_version('Gdk', '4.0')
gi.require_version('Gsk', '4.0')
from gi.repository import Gdk, Gsk

from hyprglass import theme

GAP = 6
BAR_TOP = GAP
BAR_HEIGHT = 28
BAR_BOTTOM = BAR_TOP + BAR_HEIGHT
CONTENT_TOP = BAR_BOTTOM + GAP
RADIUS = 18
PADDING = 8
INNER_RADIUS = RADIUS - PADDING
ITEM_HEIGHT = 20
ITEM_INSET = (BAR_HEIGHT - ITEM_HEIGHT) // 2
CLUSTER_RADIUS = 10
INDICATOR_RADIUS = CLUSTER_RADIUS - ITEM_INSET
LABEL_HEIGHT = 24
SIDEBAR_WIDTH = 320

GLASS_ALPHA = 0.84
SOLID_ALPHA = 1.0


def use(colours):
    """Take drawing colours from a palette of {role: '#rrggbb'} (see hyprglass.theme)."""
    def role(name, alpha=1.0):
        return (*theme.rgb(colours[name]), alpha)
    globals().update(GLASS=role('surface', GLASS_ALPHA), SOLID=role('surface', SOLID_ALPHA),
                     GLASS_RAISED=role('surface_container_high', 0.92), ON_SURFACE=role('on_surface'),
                     ON_VARIANT=role('on_surface_variant'), OUTLINE=role('outline_variant'),
                     PRIMARY=role('primary'), ON_PRIMARY=role('on_primary'))


use(theme.load())

# A continuous corner spans EXTENT times its radius and pulls its handles HANDLE of the
# way to the vertex. Together they match a circular corner's visual size.
EXTENT = 1.46
HANDLE = 0.8
CIRCLE = 0.5523


def rgba(color, alpha=1.0):
    red, green, blue, opacity = color
    value = Gdk.RGBA()
    value.red, value.green, value.blue, value.alpha = red / 255, green / 255, blue / 255, opacity * alpha
    return value


def lerp(start, end, progress):
    return start + (end - start) * progress


def clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def _toward(point, target, distance):
    dx, dy = target[0] - point[0], target[1] - point[1]
    length = math.hypot(dx, dy) or 1.0
    return point[0] + dx * distance / length, point[1] + dy * distance / length


def outline(points, radii, smooth=True, closed=True, extent=None, handle=None):
    """A path through `points` whose corners are rounded by `radii`.

    Convex and concave corners use the same construction, so a shape that joins
    another gets inverse fillets for free.
    `extent` and `handle` override the corner style, to morph between circle and smooth.
    """
    builder = Gsk.PathBuilder.new()
    count = len(points)
    if extent is None or handle is None:
        extent, handle = (EXTENT, HANDLE) if smooth else (1.0, CIRCLE)
    for index in range(count):
        vertex = points[index]
        before = points[index - 1] if closed or index else None
        after = points[(index + 1) % count] if closed or index < count - 1 else None
        if before is None or after is None:
            (builder.move_to if index == 0 else builder.line_to)(*vertex)
            continue
        # An edge is shared by two corners, except an open path's first and last edge.
        share_before = 1 if not closed and index == 1 else 2
        share_after = 1 if not closed and index == count - 2 else 2
        reach = min(radii[index] * extent, math.dist(before, vertex) / share_before,
                    math.dist(vertex, after) / share_after)
        start, end = _toward(vertex, before, reach), _toward(vertex, after, reach)
        (builder.move_to if index == 0 else builder.line_to)(*start)
        if reach > 0.01:
            builder.cubic_to(*_toward(start, vertex, reach * handle),
                             *_toward(end, vertex, reach * handle), *end)
    if closed:
        builder.close()
    return builder.to_path()


def rectangle(x, y, width, height, radius, smooth=True):
    corners = [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]
    return outline(corners, [radius] * 4, smooth)


def capsule(x, y, width, height):
    return rectangle(x, y, width, height, min(width, height) / 2, smooth=False)


def fill(snapshot, path, color, alpha=1.0):
    snapshot.append_fill(path, Gsk.FillRule.WINDING, rgba(color, alpha))


def stroke(snapshot, path, color, width=1.0, alpha=1.0):
    snapshot.append_stroke(path, Gsk.Stroke.new(width), rgba(color, alpha))
