"""Copies what the companion app runs into mobile/app/www.

    py -3.14 mobile\\bundle_app.py           # talks to the beta's relay
    py -3.14 mobile\\bundle_app.py --dev     # talks to dev_relay.py on this PC

- www/pyodide/: the Pyodide runtime from node_modules (run `npm install` in
  mobile/app first).
- www/py.zip: server/summary.py and every project module it imports, at their
  repo paths, found by importing it rather than by a hand-kept list.
- www/art/: the images the app draws, from mobile/art (run
  mobile/build_art.py first).
- www/config.json: where the app signs in and which relay it reads, and the
  app's version, which must match versionName in android/app/build.gradle.
- www/words.json: what the player reads for each sign-in refusal, from the
  launcher's `fb_auth.SAID`.

All five are build products and gitignored.
"""
import io
import json
import os
import re
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APP = os.path.join(HERE, 'app')
WWW = os.path.join(APP, 'www')
ART = os.path.join(HERE, 'art')
PYODIDE_SRC = os.path.join(APP, 'node_modules', 'pyodide')
GRADLE = os.path.join(APP, 'android', 'app', 'build.gradle')

# The runtime files `loadPyodide` fetches; the npm package also carries
# Node-only and typing files the app does not need.
PYODIDE_FILES = ('pyodide.mjs', 'pyodide.asm.mjs', 'pyodide.asm.wasm',
                 'python_stdlib.zip', 'pyodide-lock.json')

# The images the app draws, as mobile/build_art.py names them.
ART_FILES = ('ui_header.png', 'ui_btn_normal.png', 'ui_btn_sel.png',
             'ui_btn_disabled.png', 'map_bg.jpg', 'app_news.png',
             'app_planets.png', 'app_ships.png', 'app_recon.png', 'app_food.png',
             'app_production.png', 'app_science.png', 'app_gold.png', 'app_crew.png')

# The beta's relay, as the launcher's BETA_DIRECTORY names it.
RELAY = 'https://relay-r5t6py5oxa-uw.a.run.app'

# The project's Web client. Google issues the phone an ID token for it, which
# Firebase accepts; the Android clients only vouch for the app's signing keys.
GOOGLE_WEB_CLIENT = ('520820100135-qvnudsgn42tot6cctp0lqm1gq9hgks9j'
                     '.apps.googleusercontent.com')

# dev_relay.py's addresses, reached from the phone through `adb reverse`.
DEV_HOST = '127.0.0.1'


def project_modules():
    """Repo-relative paths of the project modules `summary` imports."""
    sys.path.insert(0, os.path.join(ROOT, 'server'))
    import summary  # noqa: F401
    out = set()
    for name, m in list(sys.modules.items()):
        f = getattr(m, '__file__', None)
        if name == '__main__':
            continue
        if not f:
            continue
        f = os.path.abspath(f)
        if f.startswith(ROOT + os.sep) and '.venv' not in f:
            out.add(os.path.relpath(f, ROOT))
    # A package's modules import through its __init__.
    for rel in list(out):
        d = os.path.dirname(rel)
        init = os.path.join(d, '__init__.py')
        if d and os.path.exists(os.path.join(ROOT, init)):
            out.add(init)
    return sorted(out)


def write_zip(paths):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for rel in paths:
            z.write(os.path.join(ROOT, rel), rel.replace(os.sep, '/'))
    with open(os.path.join(WWW, 'py.zip'), 'wb') as f:
        f.write(buf.getvalue())
    return len(buf.getvalue())


def copy_pyodide():
    if not os.path.isdir(PYODIDE_SRC):
        raise SystemExit(f'no {PYODIDE_SRC}: run npm install in mobile/app')
    dst = os.path.join(WWW, 'pyodide')
    os.makedirs(dst, exist_ok=True)
    total = 0
    for name in PYODIDE_FILES:
        shutil.copyfile(os.path.join(PYODIDE_SRC, name), os.path.join(dst, name))
        total += os.path.getsize(os.path.join(dst, name))
    return total


def copy_art():
    missing = [n for n in ART_FILES if not os.path.exists(os.path.join(ART, n))]
    if missing:
        raise SystemExit(f'no {", ".join(missing)} in {ART}: run mobile/build_art.py')
    dst = os.path.join(WWW, 'art')
    os.makedirs(dst, exist_ok=True)
    for name in ART_FILES:
        shutil.copyfile(os.path.join(ART, name), os.path.join(dst, name))
    return len(ART_FILES)


def app_version():
    """package.json's version, refused unless build.gradle's versionName is
    the same."""
    with open(os.path.join(APP, 'package.json'), encoding='utf-8') as f:
        version = json.load(f)['version']
    with open(GRADLE, encoding='utf-8') as f:
        named = re.search(r'versionName\s+"([^"]+)"', f.read())
    if not named or named.group(1) != version:
        raise SystemExit(f'package.json says {version} but build.gradle says '
                         f'{named.group(1) if named else "nothing"}')
    return version


def config(dev: bool) -> dict:
    sys.path.insert(0, os.path.join(ROOT, 'server'))
    import fb_auth
    if dev:
        auth = f'http://{DEV_HOST}:9099/'
        return {'relay': f'http://{DEV_HOST}:8095', 'api_key': 'fake-api-key',
                'toolkit': auth + 'identitytoolkit.googleapis.com/v1/',
                'securetoken': auth + 'securetoken.googleapis.com/v1/token',
                'storage': [f'{DEV_HOST}:9199'], 'google': GOOGLE_WEB_CLIENT,
                'dev': True}
    return {'relay': RELAY, 'api_key': fb_auth.WEB_API_KEY,
            'toolkit': fb_auth.TOOLKIT, 'securetoken': fb_auth.REFRESH_URL,
            'storage': ['storage.googleapis.com'], 'google': GOOGLE_WEB_CLIENT,
            'dev': False}


def write_json(name, obj):
    with open(os.path.join(WWW, name), 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=1)


def main(argv):
    dev = '--dev' in argv[1:]
    os.makedirs(WWW, exist_ok=True)
    # Before fb_auth is imported, so it stays out of the zip.
    paths = project_modules()
    size = write_zip(paths)
    print(f'py.zip: {len(paths)} modules, {size:,} bytes')
    print(f'pyodide: {copy_pyodide():,} bytes')
    print(f'art: {copy_art()} images')
    cfg = dict(config(dev), version=app_version())
    write_json('config.json', cfg)
    import fb_auth
    write_json('words.json', {'said': fb_auth.SAID,
                              'detailed': list(fb_auth.DETAILED)})
    print(f'config: {cfg["relay"]}, version {cfg["version"]}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
