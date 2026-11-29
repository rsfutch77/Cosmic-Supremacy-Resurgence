"""Builds the companion's launcher icon and splash from the game's own icon.

    py -3.14 mobile\\build_launcher_art.py [client exe]

The exe defaults to client\\CosmicSupremacy.exe. The icon is the exe's 48 px
application icon, the one the desktop launcher shows, with its light bevel on
the top and left shaded into the sky. The images are written into the Android
project's res folder, where they are committed.
"""
import io
import os
import sys

from PIL import Image, ImageDraw, ImageEnhance

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'release'))
import extract_icon as xi     # noqa: E402
import extract_ui_art as xu   # noqa: E402

EXE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'client', 'CosmicSupremacy.exe')
RES = os.path.join(ROOT, 'mobile', 'app', 'android', 'app', 'src', 'main', 'res')
BEVEL = 5            # the icon's light edge, in pixels, on the top and left
DENSITIES = {'mdpi': 1, 'hdpi': 1.5, 'xhdpi': 2, 'xxhdpi': 3, 'xxxhdpi': 4}
SPLASH = {'mdpi': (480, 320), 'hdpi': (800, 480), 'xhdpi': (1280, 720),
          'xxhdpi': (1600, 960), 'xxxhdpi': (1920, 1280)}

data = open(EXE, 'rb').read()
sections, res_rva = xi.parse_sections(data)
res_off = xi.rva_to_off(sections, res_rva)


def game_icon():
    """The exe's application icon at its largest size."""
    groups = xi.collect(data, sections, res_off, xi.RT_GROUP_ICON)
    images = xi.collect(data, sections, res_off, xi.RT_ICON)
    ico = Image.open(io.BytesIO(xi.build_ico(groups[min(groups)], images)))
    ico.size = max(ico.info['sizes'])
    return ico.convert('RGBA')


def shade(im):
    """Each bevel pixel no lighter than the sky just inside the bevel."""
    px = im.load()
    out = im.copy()
    po = out.load()
    for y in range(im.height):
        for x in range(im.width):
            if x >= BEVEL and y >= BEVEL:
                continue
            refs = []
            if x < BEVEL:
                refs.append(px[BEVEL, y])
            if y < BEVEL:
                refs.append(px[max(x, BEVEL), BEVEL])
            p = px[x, y]
            po[x, y] = tuple(min([p[i]] + [r[i] for r in refs]) for i in range(3)) + (255,)
    return out


def padded(im, inner, size):
    """The icon at `inner` px in the middle of `size`, its edge pixels carried out to the sides."""
    small = im.resize((inner, inner), Image.LANCZOS)
    pad = (size - inner) // 2
    out = Image.new('RGBA', (size, size))
    out.paste(small.crop((0, 0, inner, 1)).resize((inner, pad)), (pad, 0))
    out.paste(small.crop((0, inner - 1, inner, inner)).resize((inner, size - pad - inner)), (pad, pad + inner))
    out.paste(out.crop((pad, 0, pad + 1, size)).resize((pad, size)), (0, 0))
    out.paste(out.crop((pad + inner - 1, 0, pad + inner, size)).resize((size - pad - inner, size)), (pad + inner, 0))
    out.paste(small, (pad, pad))
    return out


def round_mask(im):
    m = Image.new('L', (im.width * 4, im.height * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, m.width - 1, m.height - 1), fill=255)
    out = Image.new('RGBA', im.size, (0, 0, 0, 0))
    out.paste(im, (0, 0), m.resize(im.size, Image.LANCZOS))
    return out


def starfield(w, h):
    tex = xu.collect_named(data, sections, res_off, 'TEXTURES')
    tile = Image.open(io.BytesIO(tex['BACKGROUND'])).convert('RGB')
    bg = Image.new('RGB', (w, h))
    for y in range(0, h, tile.height):
        for x in range(0, w, tile.width):
            bg.paste(tile, (x, y))
    return ImageEnhance.Brightness(bg).enhance(0.8)


icon = shade(game_icon())
sky = icon.getpixel((icon.width // 2, BEVEL))[:3]

for dens, k in DENSITIES.items():
    folder = os.path.join(RES, f'mipmap-{dens}')
    # An adaptive icon shows about the middle 72 of its 108 dp.
    padded(icon, round(74 * k), round(108 * k)).save(os.path.join(folder, 'ic_launcher_foreground.png'))
    legacy = icon.resize((round(48 * k), round(48 * k)), Image.LANCZOS)
    legacy.save(os.path.join(folder, 'ic_launcher.png'))
    round_mask(legacy).save(os.path.join(folder, 'ic_launcher_round.png'))

for dens, (w, h) in SPLASH.items():
    for orient, (sw, sh) in (('land', (w, h)), ('port', (h, w))):
        bg = starfield(sw, sh).convert('RGBA')
        side = round(min(sw, sh) * 0.3)
        bg.alpha_composite(icon.resize((side, side), Image.LANCZOS), ((sw - side) // 2, (sh - side) // 2))
        bg.convert('RGB').save(os.path.join(RES, f'drawable-{orient}-{dens}', 'splash.png'))
        if dens == 'mdpi' and orient == 'land':
            bg.convert('RGB').save(os.path.join(RES, 'drawable', 'splash.png'))

with open(os.path.join(RES, 'values', 'ic_launcher_background.xml'), 'w', newline='\n') as f:
    f.write('<?xml version="1.0" encoding="utf-8"?>\n<resources>\n'
            f'    <color name="ic_launcher_background">#{sky[0]:02X}{sky[1]:02X}{sky[2]:02X}</color>\n'
            '</resources>\n')
print('launcher icon and splash written; sky', '#%02X%02X%02X' % sky)
