"""Material You colours from an image, after Google's material-color-utilities.

Colours are handled in HCT (hue and chroma from CAM16, tone from L*), so a role's
tone fixes its contrast whatever the hue. An image is quantised, the colours are
scored by how much of the image they cover and how vivid they are, and the winner
seeds five tonal palettes. Each role of the dark scheme is one tone of a palette.
"""
import math

from PIL import Image

WHITE = (95.047, 100.0, 108.883)
SRGB_TO_XYZ = ((0.41233895, 0.35762064, 0.18051042),
               (0.2126, 0.7152, 0.0722),
               (0.01932141, 0.11916382, 0.95034478))
XYZ_TO_SRGB = ((3.2413774792388685, -1.5376652402851851, -0.49885366846268053),
               (-0.9691452513005321, 1.8758853451067872, 0.04156585616912061),
               (0.05562093689691305, -0.20395524564742123, 1.0571799111220335))
EPSILON, KAPPA = 216 / 24389, 24389 / 27
BASELINE = (0x67, 0x50, 0xA4)

# role: (palette, tone) for the dark scheme.
ROLES = {
    'primary': ('primary', 80), 'on_primary': ('primary', 20),
    'primary_container': ('primary', 30), 'on_primary_container': ('primary', 90),
    'inverse_primary': ('primary', 40),
    'secondary': ('secondary', 80), 'on_secondary': ('secondary', 20),
    'secondary_container': ('secondary', 30), 'on_secondary_container': ('secondary', 90),
    'tertiary': ('tertiary', 80), 'on_tertiary': ('tertiary', 20),
    'tertiary_container': ('tertiary', 30), 'on_tertiary_container': ('tertiary', 90),
    'error': ('error', 80), 'on_error': ('error', 20),
    'error_container': ('error', 30), 'on_error_container': ('error', 90),
    'surface': ('neutral', 6), 'on_surface': ('neutral', 90),
    'surface_container_lowest': ('neutral', 4), 'surface_container_low': ('neutral', 10),
    'surface_container': ('neutral', 12), 'surface_container_high': ('neutral', 17),
    'surface_container_highest': ('neutral', 22), 'surface_bright': ('neutral', 24),
    'inverse_surface': ('neutral', 90), 'inverse_on_surface': ('neutral', 20),
    'surface_variant': ('neutral_variant', 30), 'on_surface_variant': ('neutral_variant', 80),
    'outline': ('neutral_variant', 60), 'outline_variant': ('neutral_variant', 30),
}


def _linearized(channel):
    value = channel / 255
    return (value / 12.92 if value <= 0.040449936 else ((value + 0.055) / 1.055) ** 2.4) * 100


def _delinearized(linear):
    value = linear / 100
    value = value * 12.92 if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055
    return max(0, min(255, round(value * 255)))


def _lab_f(t):
    return t ** (1 / 3) if t > EPSILON else (KAPPA * t + 16) / 116


def _lab_invf(ft):
    cube = ft ** 3
    return cube if cube > EPSILON else (116 * ft - 16) / KAPPA


def _y_from_lstar(lstar):
    return 100 * _lab_invf((lstar + 16) / 116)


def _xyz(rgb):
    linear = [_linearized(channel) for channel in rgb]
    return [sum(row[i] * linear[i] for i in range(3)) for row in SRGB_TO_XYZ]


def _rgb_from_xyz(xyz):
    return tuple(_delinearized(sum(row[i] * xyz[i] for i in range(3))) for row in XYZ_TO_SRGB)


def tone(rgb):
    """L*, the perceived lightness of an sRGB colour, 0 to 100."""
    return 116 * _lab_f(_xyz(rgb)[1] / 100) - 16


def _gray(lstar):
    channel = _delinearized(_y_from_lstar(lstar))
    return (channel, channel, channel)


class _Viewing:
    """CAM16 viewing conditions: an average surround at 50 L* under D65 light."""

    def __init__(self):
        adapting = 200 / math.pi * _y_from_lstar(50) / 100
        x, y, z = WHITE
        white = (x * 0.401288 + y * 0.650173 + z * -0.051461,
                 x * -0.250268 + y * 1.204414 + z * 0.045854,
                 x * -0.002079 + y * 0.048952 + z * 0.953127)
        surround = 1.0
        self.c = 0.69
        self.nc = surround
        discount = max(0.0, min(1.0, surround * (1 - (1 / 3.6) * math.exp((-adapting - 42) / 92))))
        self.rgb_d = [discount * 100 / channel + 1 - discount for channel in white]
        k = 1 / (5 * adapting + 1)
        k4 = k ** 4
        self.fl = k4 * adapting + 0.1 * (1 - k4) ** 2 * (5 * adapting) ** (1 / 3)
        self.fl_root = self.fl ** 0.25
        self.n = _y_from_lstar(50) / WHITE[1]
        self.z = 1.48 + math.sqrt(self.n)
        self.nbb = self.ncb = 0.725 / self.n ** 0.2
        factors = [(self.fl * d * channel / 100) ** 0.42 for d, channel in zip(self.rgb_d, white)]
        adapted = [400 * factor / (factor + 27.13) for factor in factors]
        self.aw = (2 * adapted[0] + adapted[1] + 0.05 * adapted[2]) * self.nbb
        self.alpha_scale = (1.64 - 0.29 ** self.n) ** 0.73


VIEW = _Viewing()


def cam(rgb):
    """CAM16 (J, chroma, hue) of an sRGB colour."""
    x, y, z = _xyz(rgb)
    cone = (0.401288 * x + 0.650173 * y - 0.051461 * z,
            -0.250268 * x + 1.204414 * y + 0.045854 * z,
            -0.002079 * x + 0.048952 * y + 0.953127 * z)
    adapted = []
    for value, discount in zip(cone, VIEW.rgb_d):
        factor = (VIEW.fl * abs(discount * value) / 100) ** 0.42
        adapted.append(math.copysign(400 * factor / (factor + 27.13), discount * value))
    red, green, blue = adapted
    a = (11 * red - 12 * green + blue) / 11
    b = (red + green - 2 * blue) / 9
    u = (20 * red + 20 * green + 21 * blue) / 20
    p2 = (40 * red + 20 * green + blue) / 20
    hue = math.degrees(math.atan2(b, a)) % 360
    j = 100 * (max(p2 * VIEW.nbb, 0) / VIEW.aw) ** (VIEW.c * VIEW.z)
    eccentricity = 0.25 * (math.cos(math.radians(hue + 360 if hue < 20.14 else hue) + 2) + 3.8)
    t = 50000 / 13 * eccentricity * VIEW.nc * VIEW.ncb * math.hypot(a, b) / (u + 0.305)
    chroma = VIEW.alpha_scale * t ** 0.9 * math.sqrt(j / 100)
    return j, chroma, hue


def _rgb_from_jch(j, chroma, hue):
    alpha = 0 if chroma == 0 or j == 0 else chroma / math.sqrt(j / 100)
    t = (alpha / VIEW.alpha_scale) ** (1 / 0.9)
    radians = math.radians(hue)
    eccentricity = 0.25 * (math.cos(radians + 2) + 3.8)
    p1 = eccentricity * 50000 / 13 * VIEW.nc * VIEW.ncb
    p2 = VIEW.aw * (j / 100) ** (1 / VIEW.c / VIEW.z) / VIEW.nbb
    sine, cosine = math.sin(radians), math.cos(radians)
    gamma = 23 * (p2 + 0.305) * t / (23 * p1 + 11 * t * cosine + 108 * t * sine)
    a, b = gamma * cosine, gamma * sine
    adapted = ((460 * p2 + 451 * a + 288 * b) / 1403,
               (460 * p2 - 891 * a - 261 * b) / 1403,
               (460 * p2 - 220 * a - 6300 * b) / 1403)
    cone = []
    for value, discount in zip(adapted, VIEW.rgb_d):
        base = max(0.0, 27.13 * abs(value) / max(400 - abs(value), 1e-9))
        cone.append(math.copysign(100 / VIEW.fl * base ** (1 / 0.42), value) / discount)
    red, green, blue = cone
    return _rgb_from_xyz((1.86206786 * red - 1.01125463 * green + 0.14918677 * blue,
                          0.38752654 * red + 0.62144744 * green - 0.00897398 * blue,
                          -0.01584150 * red - 0.03412294 * green + 1.04996444 * blue))


def _ucs(j, chroma, hue):
    colourfulness = math.log1p(0.0228 * chroma * VIEW.fl_root) / 0.0228
    return (1.7 * j / (1 + 0.007 * j), colourfulness * math.cos(math.radians(hue)),
            colourfulness * math.sin(math.radians(hue)))


def _by_lightness(hue, chroma, lstar):
    """The colour of this hue and chroma whose tone is lstar, or None if it would clip."""
    low, high = 0.0, 100.0
    best, best_lightness, best_distance = None, 1000.0, 1000.0
    while abs(low - high) > 0.01:
        middle = (low + high) / 2
        rgb = _rgb_from_jch(middle, chroma, hue)
        found = tone(rgb)
        gap = abs(lstar - found)
        if gap < 0.2:
            j, actual, actual_hue = cam(rgb)
            distance = 1.41 * math.dist(_ucs(j, actual, actual_hue), _ucs(j, actual, hue)) ** 0.63
            if distance <= 1 and distance <= best_distance:
                best, best_lightness, best_distance = rgb, gap, distance
        if best_lightness == 0 and best_distance == 0:
            break
        if found < lstar:
            low = middle
        else:
            high = middle
    return best


def solve(hue, chroma, lstar):
    """The sRGB colour nearest to (hue, chroma) at tone lstar, lowering chroma to stay in gamut."""
    if chroma < 1 or round(lstar) <= 0 or round(lstar) >= 100:
        return _gray(lstar)
    hue %= 360
    low, high = 0.0, chroma
    exact = _by_lightness(hue, chroma, lstar)
    if exact:
        return exact
    answer = None
    while high - low >= 0.4:
        middle = (low + high) / 2
        found = _by_lightness(hue, middle, lstar)
        if found is None:
            high = middle
        else:
            answer, low = found, middle
    return answer or _gray(lstar)


def _difference(a, b):
    return 180 - abs(abs(a - b) - 180)


def seed(population):
    """The colour that best represents an image: common, and vivid without being neon.

    `population` maps sRGB tuples to pixel counts. Returns None for a grey image.
    """
    total = sum(population.values()) or 1
    colours = [(rgb, cam(rgb), count) for rgb, count in population.items()]
    hues = [0.0] * 360
    for _, (_, _, hue), count in colours:
        hues[int(hue) % 360] += count / total
    excited = [sum(hues[(hue + offset) % 360] for offset in range(-14, 16)) for hue in range(360)]
    best, best_score = None, -math.inf
    for rgb, (_, chroma, hue), _ in colours:
        proportion = excited[round(hue) % 360]
        if chroma < 5 or proportion <= 0.01:
            continue
        score = proportion * 100 * 0.7 + (chroma - 48) * (0.1 if chroma < 48 else 0.3)
        if score > best_score:
            best, best_score = rgb, score
    return best


def quantize(path, colours=128):
    """Pixel counts of the image's main colours, measured on a small copy."""
    with Image.open(path) as image:
        image = image.convert('RGB')
        image.thumbnail((128, 128))
        reduced = image.quantize(colours, method=Image.Quantize.MEDIANCUT)
        palette = reduced.getpalette()
        return {tuple(palette[3 * index:3 * index + 3]): count
                for count, index in reduced.getcolors(colours) or []}


def scheme(source):
    """The dark scheme seeded by an sRGB colour, as {role: '#rrggbb'}.

    Accents keep at least the baseline's colourfulness so every wallpaper yields a
    clear accent; neutrals carry a trace of the seed hue.
    """
    _, chroma, hue = cam(source)
    palettes = {'primary': (hue, max(48, chroma)), 'secondary': (hue, 16),
                'tertiary': (hue + 60, 24), 'error': (25, 84),
                'neutral': (hue, 6), 'neutral_variant': (hue, 8)}
    return {role: '#%02x%02x%02x' % solve(*palettes[palette], level)
            for role, (palette, level) in ROLES.items()}


def grey_scheme(source):
    """A quiet scheme for a grey wallpaper: the faint hue it has, at low chroma."""
    _, _, hue = cam(source)
    palettes = {'primary': (hue, 12), 'secondary': (hue, 6), 'tertiary': (hue + 60, 8),
                'error': (25, 84), 'neutral': (hue, 2), 'neutral_variant': (hue, 4)}
    return {role: '#%02x%02x%02x' % solve(*palettes[palette], level)
            for role, (palette, level) in ROLES.items()}


def from_image(path):
    population = quantize(path)
    chosen = seed(population)
    if chosen is None:
        common = max(population, key=population.get) if population else BASELINE
        return common, grey_scheme(common)
    return chosen, scheme(chosen)
