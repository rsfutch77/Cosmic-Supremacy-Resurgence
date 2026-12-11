"""
supply_chain.py: known-vulnerability check and SBOM for each release
====================================================================
    server\\.venv\\Scripts\\python.exe release\\supply_chain.py
    server\\.venv\\Scripts\\python.exe release\\supply_chain.py --out dist\\sbom

Runs pip-audit (through `uvx`) on every pinned dependency file, without
installing anything, and writes a CycloneDX SBOM for each into `--out`.
Exits 1 when any file has a known vulnerability, and names it.

The pinned files, each made by `uv pip compile` from the file beside it:

    server/requirements.lock          the server venv, from requirements.txt
    release/build-requirements.lock   the launcher build, from build-requirements.in
    functions/requirements.txt        the relay, from requirements.in

Refresh a pin with the command at the top of its file, then run this again.
pip-audit reads advisories from PyPI and OSV, so it needs the network.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (name, pinned file, whether every line carries hashes)
PINNED = (
    ('server', os.path.join('server', 'requirements.lock'), True),
    ('launcher-build', os.path.join('release', 'build-requirements.lock'), True),
    ('relay', os.path.join('functions', 'requirements.txt'), False),
)

PIP_AUDIT = 'pip-audit>=2.7'


def audit(path: str, hashed: bool, fmt: str = 'columns', out: str = None):
    cmd = ['uvx', PIP_AUDIT, '-r', os.path.join(ROOT, path), '--disable-pip',
           '--progress-spinner', 'off', '-f', fmt]
    cmd += ['--require-hashes'] if hashed else ['--no-deps']
    if out:
        cmd += ['-o', out]
    return subprocess.run(cmd, cwd=ROOT).returncode


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('--out', default=os.path.join(ROOT, 'dist', 'sbom'),
                    help='where the SBOMs go (default dist\\sbom)')
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    failed = []
    for name, path, hashed in PINNED:
        print(f'== {name}: {path}', flush=True)
        if audit(path, hashed) != 0:
            failed.append(name)
        sbom = os.path.join(args.out, f'{name}.cdx.json')
        audit(path, hashed, fmt='cyclonedx-json', out=sbom)
        print(f'  SBOM {os.path.relpath(sbom, ROOT)}', flush=True)
    if failed:
        print(f'known vulnerabilities in: {", ".join(failed)}')
        return 1
    print('no known vulnerabilities')
    return 0


if __name__ == '__main__':
    sys.exit(main())
