"""
check.py: whether a machine trains as the main one does, and how fast
======================================================================
    py -3.14 -m sim.machines.check                 check this machine, write its report
    py -3.14 -m sim.machines.check --reference     on the main machine: write the reference
    py -3.14 -m sim.machines.check --pack DIR      on the main machine: the code and models to send

The check replays m13_s0's best assessment, 554 greedy games that must all
end as they did, then trains one iteration from that model as m14c_s0 began,
whose row must match the reference's in everything but its time. The report,
machine_check_<host>.json, goes back to the main machine with the timings that
decide how many seeds this machine takes.

The pack is a zip of the committed code and m13_s0's best model with its
assessment, which the models folder keeps out of git.
"""
import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import zipfile

from .. import pool as pools                                    # noqa: F401  before numpy
from .. import assess
from .. import learn

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
MODEL = os.path.join(learn.OUT, 'm13_s0', 'best.npz')
REFERENCE = os.path.join(HERE, 'reference.json')
RUN = '_machine_check'
UNTIMED = ('seconds', 'lr')         # lr is exact, but the reference stores the rest as they print


def cpu_name():
    try:
        if os.name == 'nt':
            import winreg
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'HARDWARE\DESCRIPTION\System\CentralProcessor\0')
            return winreg.QueryValueEx(key, 'ProcessorNameString')[0].strip()
        with open('/proc/cpuinfo') as f:
            for line in f:
                if line.startswith('model name'):
                    return line.split(':', 1)[1].strip()
    except OSError:
        pass
    return platform.processor()


def memory_gb():
    try:
        if os.name == 'nt':
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong),
                            ('total', ctypes.c_ulonglong), ('free', ctypes.c_ulonglong),
                            ('page_total', ctypes.c_ulonglong), ('page_free', ctypes.c_ulonglong),
                            ('virtual_total', ctypes.c_ulonglong), ('virtual_free', ctypes.c_ulonglong),
                            ('extended', ctypes.c_ulonglong)]
            s = Status()
            s.length = ctypes.sizeof(Status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            return round(s.total / 2 ** 30, 1)
        return round(os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2 ** 30, 1)
    except (OSError, AttributeError, ValueError):
        return None


def blas():
    try:
        cfg = np.show_config(mode='dicts')['Build Dependencies']['blas']
        return f'{cfg.get("name")} {cfg.get("version")}'
    except Exception:                                           # noqa: BLE001  only a label
        return None


def machine():
    return {'host': platform.node(), 'cpu': cpu_name(), 'logical_cores': os.cpu_count(),
            'memory_gb': memory_gb(), 'os': platform.platform(), 'python': sys.version.split()[0],
            'numpy': np.__version__, 'blas': blas(), 'stamp': learn.stamp(),
            'workers': pools.spare_workers()}


def replay():
    t0 = time.time()
    changed = assess.replay(MODEL)
    return {'changed': changed, 'seconds': round(time.time() - t0, 1)}


def iteration():
    out = os.path.join(learn.OUT, RUN)
    shutil.rmtree(out, ignore_errors=True)
    t0 = time.time()
    learn.train(RUN, 1, seed=0, heuristics=['farmer'], init=MODEL, warmup=5)
    total = time.time() - t0
    with open(os.path.join(out, 'curve.jsonl')) as f:
        row = json.loads(f.readline())
    shutil.rmtree(out)
    return {'row': row, 'seconds': row['seconds'], 'judge_seconds': round(total - row['seconds'], 1)}


def compare(mine, ref):
    """What differs from the reference, empty when this machine trains as it does."""
    out = []
    if mine['machine']['stamp'] != ref['machine']['stamp']:
        out.append(f'code stamp {mine["machine"]["stamp"]}, the reference has {ref["machine"]["stamp"]}: '
                   'unpack the reference\'s code before comparing')
    if mine['replay']['changed']:
        out.append(f'{mine["replay"]["changed"]} of the replayed games changed')
    a, b = mine['iteration']['row'], ref['iteration']['row']
    for key in sorted(set(a) | set(b)):
        if key not in UNTIMED and a.get(key) != b.get(key):
            out.append(f'iteration row {key}: {a.get(key)!r}, the reference has {b.get(key)!r}')
    return out


def pack(folder):
    """A zip of the committed code and the model the check reads."""
    head = subprocess.check_output(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, text=True).strip()
    dirty = subprocess.check_output(['git', 'status', '--porcelain', '--', 'sim'], cwd=ROOT, text=True).strip()
    if dirty:
        raise SystemExit(f'sim has uncommitted changes, which the pack would leave out:\n{dirty}')
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f'resurgence-{head}.zip')
    code = subprocess.check_output(['git', 'archive', '--format=zip', 'HEAD'], cwd=ROOT)
    with open(path, 'wb') as f:
        f.write(code)
    with zipfile.ZipFile(path, 'a', zipfile.ZIP_DEFLATED) as z:
        for name in (MODEL, assess.saved(MODEL)):
            z.write(name, os.path.relpath(name, ROOT).replace(os.sep, '/'))
    print(f'{path}: {os.path.getsize(path) / 2 ** 20:.1f} MB, commit {head}')


def main(argv=None):
    ap = argparse.ArgumentParser(description='Check that this machine trains as the main one does.')
    ap.add_argument('--reference', action='store_true', help='write the reference, on the main machine')
    ap.add_argument('--pack', metavar='DIR', help='zip the code and the model to send, on the main machine')
    ap.add_argument('--out', default=ROOT, help='where the report goes; by default the checkout')
    args = ap.parse_args(argv)
    if args.pack:
        pack(args.pack)
        return 0
    for path in (MODEL, assess.saved(MODEL)):
        if not os.path.exists(path):
            raise SystemExit(f'missing {path}: unpack it from the pack')
    report = {'machine': machine(), 'when': time.strftime('%Y-%m-%d %H:%M')}
    print(json.dumps(report['machine'], indent=1), flush=True)
    print('\nreplaying m13_s0\'s best assessment', flush=True)
    report['replay'] = replay()
    print('\ntraining one iteration from it', flush=True)
    report['iteration'] = iteration()
    if args.reference:
        with open(REFERENCE, 'w', newline='\n') as f:
            json.dump(report, f, indent=1)
        print(f'\nwrote {REFERENCE}')
        return 0
    with open(REFERENCE) as f:
        ref = json.load(f)
    report['differences'] = compare(report, ref)
    mine, theirs = report['iteration']['seconds'], ref['iteration']['seconds']
    report['speed'] = round(theirs / mine, 2)
    path = os.path.join(args.out, f'machine_check_{platform.node()}.json')
    with open(path, 'w', newline='\n') as f:
        json.dump(report, f, indent=1)
    print(f'\nreplay: {report["replay"]["changed"]} games changed, {report["replay"]["seconds"]} s '
          f'(the reference took {ref["replay"]["seconds"]} s)')
    print(f'iteration: {mine} s and {report["iteration"]["judge_seconds"]} s judging '
          f'(the reference took {theirs} s and {ref["iteration"]["judge_seconds"]} s); '
          f'{report["speed"]} times the reference\'s speed')
    print('trains as the reference does' if not report['differences'] else
          'differs from the reference:\n  ' + '\n  '.join(report['differences']))
    print(f'\nwrote {path}: send it back to the main machine')
    return 1 if report['differences'] else 0


if __name__ == '__main__':
    sys.exit(main())
