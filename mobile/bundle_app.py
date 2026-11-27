"""Copies what the companion app runs into mobile/app/www.

    py -3.14 mobile\\bundle_app.py [civ=view.b64 ...]

- www/pyodide/: the Pyodide runtime from node_modules (run `npm install` in
  mobile/app first).
- www/py.zip: server/summary.py and every project module it imports, at their
  repo paths, found by importing it rather than by a hand-kept list.
- www/samples/: any views named on the command line, in wire form, each with
  the civ it is the view of, for the spike's timing run. `index.txt` lists
  them as file, tab, civ. Real views are player data; keep test captures here.

All three are build products and gitignored.
"""
import io
import os
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APP = os.path.join(HERE, 'app')
WWW = os.path.join(APP, 'www')
PYODIDE_SRC = os.path.join(APP, 'node_modules', 'pyodide')

# The runtime files `loadPyodide` fetches; the npm package also carries
# Node-only and typing files the app does not need.
PYODIDE_FILES = ('pyodide.mjs', 'pyodide.asm.mjs', 'pyodide.asm.wasm',
                 'python_stdlib.zip', 'pyodide-lock.json')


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


def copy_samples(views):
    """Copy each `civ=path` view; a view does not say whose it is."""
    dst = os.path.join(WWW, 'samples')
    os.makedirs(dst, exist_ok=True)
    rows = []
    for arg in views:
        civ, sep, src = arg.partition('=')
        if not sep or not civ:
            raise SystemExit(f'{arg}: name the civ, as civ=view.b64')
        name = os.path.basename(src)
        shutil.copyfile(src, os.path.join(dst, name))
        rows.append(f'{name}\t{civ}')
    if rows:
        with open(os.path.join(dst, 'index.txt'), 'w', encoding='ascii') as f:
            f.write('\n'.join(rows) + '\n')
    return rows


def main(argv):
    os.makedirs(WWW, exist_ok=True)
    paths = project_modules()
    size = write_zip(paths)
    print(f'py.zip: {len(paths)} modules, {size:,} bytes')
    print(f'pyodide: {copy_pyodide():,} bytes')
    names = copy_samples(argv[1:])
    if names:
        print(f'samples: {", ".join(names)}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
