import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from hyprglass import theme
from hyprglass.theme import material

# Material 3's published dark baseline, generated from the seed #6750A4.
BASELINE = {'primary': '#d0bcff', 'on_primary': '#381e72', 'primary_container': '#4f378b',
            'on_primary_container': '#eaddff', 'secondary': '#ccc2dc', 'tertiary': '#efb8c8',
            'surface': '#141218', 'on_surface': '#e6e0e9', 'on_surface_variant': '#cac4d0',
            'outline': '#938f99', 'outline_variant': '#49454f', 'surface_container_low': '#1d1b20',
            'surface_container': '#211f26', 'surface_container_high': '#2b2930',
            'surface_container_highest': '#36343b', 'error': '#ffb4ab'}


def image(path, colours):
    """A test image made of vertical bands, given as [(rgb, width)]."""
    picture = Image.new('RGB', (sum(width for _, width in colours), 40))
    left = 0
    for rgb, width in colours:
        picture.paste(rgb, (left, 0, left + width, 40))
        left += width
    picture.save(path)
    return path


class MaterialTests(unittest.TestCase):
    def test_baseline_seed_reproduces_material_baseline(self):
        scheme = material.scheme(material.BASELINE)
        for role, expected in BASELINE.items():
            for actual, wanted in zip(theme.rgb(scheme[role]), theme.rgb(expected)):
                self.assertLessEqual(abs(actual - wanted), 2, f'{role}: {scheme[role]} != {expected}')

    def test_every_role_has_its_tone(self):
        scheme = material.scheme((0x31, 0x76, 0xaf))
        for role, (_, level) in material.ROLES.items():
            self.assertAlmostEqual(material.tone(theme.rgb(scheme[role])), level, delta=1, msg=role)

    def test_dominant_vivid_colour_seeds_the_scheme(self):
        with tempfile.TemporaryDirectory() as directory:
            path = image(Path(directory) / 'red.png', [((200, 30, 30), 70), ((40, 40, 40), 30)])
            seed, scheme = material.from_image(path)
        hue = material.cam(theme.rgb(scheme['primary']))[2]
        self.assertTrue(hue < 45 or hue > 340, hue)
        self.assertGreater(material.cam(seed)[1], 40)

    def test_grey_wallpaper_gets_a_quiet_scheme(self):
        with tempfile.TemporaryDirectory() as directory:
            path = image(Path(directory) / 'grey.png', [((90, 90, 92), 50), ((30, 30, 30), 50)])
            _, scheme = material.from_image(path)
        self.assertLess(material.cam(theme.rgb(scheme['primary']))[1], 16)


class ThemeFileTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__('shutil').rmtree(self.root))
        icons = self.root / 'icons'
        icons.mkdir()
        (icons / 'power.svg').write_text('<svg stroke="#d0bcff" fill="rgba(230,224,233,0.32)"/>')
        for item in (patch.object(theme, 'DIRECTORY', self.root / 'theme'),
                     patch.object(theme, 'STATE', self.root / 'theme/theme.json'),
                     patch.object(theme, 'ICONS', {'waybar': icons})):
            item.start()
            self.addCleanup(item.stop)

    def test_write_produces_every_format_and_load_reads_it_back(self):
        colours = material.scheme((0x31, 0x76, 0xaf))
        theme.write(colours, 'wall.png')
        css = (self.root / 'theme/colors.css').read_text()
        self.assertIn(f'@define-color primary {colours["primary"]};', css)
        self.assertIn(colours['primary_container'][1:], (self.root / 'theme/hyprland.lua').read_text())
        icon = (self.root / 'theme/icons/waybar/power.svg').read_text()
        red, green, blue = theme.rgb(colours['on_surface'])
        self.assertEqual(icon, f'<svg stroke="{colours["primary"]}" fill="rgba({red},{green},{blue},0.32)"/>')
        self.assertEqual(theme.load(), colours)
        self.assertEqual(json.loads((self.root / 'theme/theme.json').read_text())['source'], 'wall.png')

    def test_load_falls_back_to_the_default_palette(self):
        self.assertEqual(theme.load(), theme.default())

    def test_apply_uses_a_palette_worked_out_ahead(self):
        colours = material.scheme((0x31, 0x76, 0xaf))
        with patch.object(theme, 'palette', side_effect=AssertionError('worked out again')), \
                patch.object(theme, 'reload') as reload:
            self.assertEqual(theme.apply('wall.png', colours), colours)
        reload.assert_called_once_with(colours)
        self.assertEqual(theme.load(), colours)

    def test_reload_restyles_waybar_and_does_not_wait_for_swaync(self):
        running = __import__('subprocess').CompletedProcess([], 0)
        with patch.object(theme.subprocess, 'run', return_value=running) as run, \
                patch.object(theme.subprocess, 'Popen') as popen, \
                patch.object(theme, 'restyle_waybar') as restyle:
            theme.reload(material.scheme((0x31, 0x76, 0xaf)))
        self.assertEqual(run.call_args_list[0].args[0][:2], ['hyprctl', 'eval'])
        restyle.assert_called_once_with()
        self.assertEqual(Path(popen.call_args.args[0][0]).name, 'client.sh')

    def test_ensure_keeps_an_existing_palette(self):
        theme.write(material.scheme((0x31, 0x76, 0xaf)))
        before = (self.root / 'theme/theme.json').read_text()
        theme.ensure()
        self.assertEqual((self.root / 'theme/theme.json').read_text(), before)


if __name__ == '__main__':
    unittest.main()
