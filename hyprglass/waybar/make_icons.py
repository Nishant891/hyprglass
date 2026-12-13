"""Writes the bar's SVG symbols into hyprglass/waybar/icons.

24-unit grid, 1.75 strokes, round caps, drawn at a 64 px natural size so GTK3
rasterises them sharp before scaling down. Colours are the default palette;
hyprglass.theme recolours copies of these files for the current wallpaper.
"""
from pathlib import Path

out = Path(__file__).resolve().parent / 'icons'
FG = '#e6e0e9'
DIM = 'rgba(230,224,233,0.32)'
ACCENT = '#d0bcff'

def svg(body, color=FG):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 24 24" fill="none" '
            f'stroke="{color}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">{body}</svg>\n')

icons = {}
icons['clock'] = svg('<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>')
icons['cpu'] = svg('<rect x="6" y="6" width="12" height="12" rx="2.5"/><rect x="9.5" y="9.5" width="5" height="5" rx="1"/>'
                   '<path d="M9.5 3.5v2.5M14.5 3.5v2.5M9.5 18v2.5M14.5 18v2.5M3.5 9.5H6M3.5 14.5H6M18 9.5h2.5M18 14.5h2.5"/>')
icons['memory'] = svg('<rect x="3" y="7" width="18" height="9" rx="2"/><path d="M7 10.5v2M10.33 10.5v2M13.67 10.5v2M17 10.5v2"/>'
                      '<path d="M6 16v2.5M9 16v2.5M12 16v2.5M15 16v2.5M18 16v2.5"/>')
icons['disk'] = svg('<rect x="3.5" y="5" width="17" height="14" rx="3"/><path d="M3.5 13.5h17"/>'
                    '<circle cx="16.5" cy="16.25" r="0.6" fill="' + FG + '"/>')
rune = '<path d="M7 7.5l10 9-5 4.5V3l5 4.5-10 9"/>'
icons['bluetooth-on'] = svg(rune)
icons['bluetooth-connected'] = svg(rune + '<circle cx="4.5" cy="12" r="0.9" fill="' + FG + '"/><circle cx="19.5" cy="12" r="0.9" fill="' + FG + '"/>')
icons['bluetooth-off'] = svg('<path d="M7 7.5l10 9-5 4.5V3l5 4.5-10 9"/>', DIM).replace('</svg>', f'<path d="M4 4l16 16" stroke="{FG}"/></svg>')

def wifi(level, slash=False):
    arcs = ['<circle cx="12" cy="18.5" r="1.1" fill="{c}" stroke="none"/>',
            '<path d="M9 15.5a4.2 4.2 0 0 1 6 0" stroke="{c}"/>',
            '<path d="M6 12.4a8.5 8.5 0 0 1 12 0" stroke="{c}"/>',
            '<path d="M3 9.3a12.7 12.7 0 0 1 18 0" stroke="{c}"/>']
    body = ''.join(arc.format(c=FG if index < level else DIM) for index, arc in enumerate(arcs))
    if slash:
        body += f'<path d="M4 4l16 16" stroke="{FG}"/>'
    return svg(body)

for level in range(1, 5):
    icons[f'wifi-{level}'] = wifi(level)
icons['wifi-off'] = wifi(0, slash=True)
icons['wifi-disconnected'] = wifi(0)
icons['ethernet'] = svg('<rect x="7" y="4" width="10" height="8" rx="1.5"/><path d="M10 7v2M14 7v2M12 12v4M5 20h14M12 16v4"/>')

def battery(level, charging=False):
    width = max(1.2, 12.5 * level / 100)
    color = '#ffb4ab' if level <= 15 and not charging else FG
    body = (f'<rect x="2.5" y="7" width="17" height="10" rx="3" stroke="{FG}"/>'
            f'<path d="M21.75 10.5v3" stroke="{FG}"/>'
            f'<rect x="4.75" y="9.25" width="{width:.2f}" height="5.5" rx="1.25" fill="{color}" stroke="none"/>')
    if charging:
        body += f'<path d="M11.9 8.2l-2.6 4.3h3.4l-2.6 4.3" stroke="#141218" stroke-width="2.6"/><path d="M11.9 8.2l-2.6 4.3h3.4l-2.6 4.3" stroke="{ACCENT}" stroke-width="1.4"/>'
    return svg(body)

for level in (10, 20, 40, 60, 80, 100):
    icons[f'battery-{level}'] = battery(level)
icons['battery-charging'] = battery(60, charging=True)
icons['menu'] = svg('<path d="M5 7.5h14M5 12h14M5 16.5h14"/>')
icons['power'] = svg('<path d="M12 3.5v7.5"/><path d="M7.05 6.6a7.5 7.5 0 1 0 9.9 0"/>', ACCENT)

for name, text in icons.items():
    (out / f'{name}.svg').write_text(text)
print(len(icons), 'icons')
