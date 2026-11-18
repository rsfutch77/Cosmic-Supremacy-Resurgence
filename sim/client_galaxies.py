"""
Galaxies built by the game client's own generator, for judging and assessment.

    py -3.14 -m sim.client_galaxies COUNT [SET]

Each one is New Game's galaxy (release/launcher.py `generate_galaxy`): the
TestBed client builds it from TestBedGalaxy_local.csgalaxy and saves it to a
cs_server this tool starts on PORT. The galaxy New Game plays, with the AI's
designs and an id for the player's civ (without one the client never runs
its research), is kept as sim/client_galaxies/SET_NN.dat, numbered on from
the last one of that set. SET is `client` (assessment, the default) or
`judge` (the evaluation a run picks its best model on). Take the client lease
first; the port must be free.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time

from . import galaxies

ROOT = galaxies.ROOT
OUT = galaxies.CLIENT
PASS_FILE = os.path.join(ROOT, 'client', 'TestBedGalaxy_local.csgalaxy')
PORT = 8888                         # the pass file's server; the client reads no other
SETS = ('client', 'judge')


def port_free(port):
    with socket.socket() as s:
        return s.connect_ex(('127.0.0.1', port)) != 0


def build(count, kind='client'):
    if kind not in SETS:
        raise SystemExit(f'unknown set {kind!r}; one of {SETS}')
    sys.path.insert(0, os.path.join(ROOT, 'release'))
    import launcher
    if launcher.multiplayer_modules() is None:
        raise SystemExit('the turn machinery is not importable from this checkout')
    if not port_free(PORT):
        raise SystemExit(f'port {PORT} is in use; this tool starts its own server there')
    data = tempfile.mkdtemp(prefix='cs_galaxies_')
    env = dict(os.environ, CS_DATA_DIR=data, CSPORT=str(PORT))
    server = subprocess.Popen([sys.executable, os.path.join(ROOT, 'server', 'cs_server.py')],
                              env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.makedirs(OUT, exist_ok=True)
    first = len(galaxies.client_names(kind))
    try:
        for _ in range(50):
            if not port_free(PORT):
                break
            time.sleep(0.2)
        for k in range(first, first + count):
            out = os.path.join(OUT, f'{kind}_{k:02d}.dat')
            launcher.generate_galaxy(os.path.join(ROOT, 'client'), PASS_FILE,
                                     os.path.join(data, 'saves'), out)
            print(f'{os.path.basename(out)}: {os.path.getsize(out)} bytes', flush=True)
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__ == '__main__':
    build(int(sys.argv[1]) if len(sys.argv) > 1 else 1, *sys.argv[2:3])
