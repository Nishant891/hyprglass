"""Where Waybar's modules sit. Waybar has no geometry API, so this reads AT-SPI."""
from dataclasses import dataclass
import json

from hyprglass.paths import BASE


@dataclass(frozen=True)
class BarGap:
    width: int
    center: float
    bottom: int


def _bars():
    """Yields (bar width, bar bottom, [left modules], [right modules]); modules are (x, width)."""
    import gi
    gi.require_version('Atspi', '2.0')
    from gi.repository import Atspi

    Atspi.set_timeout(500, 500)
    config = json.loads((BASE / 'hyprglass/waybar/config').read_text())
    left_margin, right_margin = config.get('margin-left', 0), config.get('margin-right', 0)
    top_margin = config.get('margin-top', 0)
    desktop = Atspi.get_desktop(0)
    for index in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(index)
        if app.get_name() != 'waybar':
            continue
        for frame_index in range(app.get_child_count()):
            frame = app.get_child_at_index(frame_index)
            layout = frame.get_child_at_index(0)
            if layout is None or layout.get_child_count() != 3:
                continue
            frame_rect = frame.get_component_iface().get_extents(Atspi.CoordType.SCREEN)
            if frame_rect.width <= 0:
                continue
            boxes = []
            for box_index in (0, 2):
                box = layout.get_child_at_index(box_index)
                modules = []
                for module_index in range(box.get_child_count()):
                    rect = box.get_child_at_index(module_index).get_component_iface().get_extents(
                        Atspi.CoordType.SCREEN)
                    if rect.width > 0 and rect.x > -10000:
                        modules.append((left_margin + rect.x - frame_rect.x, rect.width))
                boxes.append(modules)
            yield (frame_rect.width + left_margin + right_margin, top_margin + frame_rect.height, *boxes)


def read_left_modules():
    """The (x, width) of each module in modules-left, in monitor coordinates."""
    return next((left for _width, _bottom, left, _right in _bars()), [])


def read_right_insets():
    """For each module in modules-right, the distance from the screen's right edge to the
    module's right edge. Unlike x, this is the same on every monitor."""
    return next(([width - x - size for x, size in right] for width, _bottom, _left, right in _bars()), [])


def read_bar_gaps():
    """The empty stretch between the bar's centre and its right modules, per bar."""
    gaps = []
    for width, bottom, _left, right in _bars():
        if right:
            gaps.append(BarGap(width, (width / 2 + right[0][0]) / 2 + 60, bottom))
    return gaps
