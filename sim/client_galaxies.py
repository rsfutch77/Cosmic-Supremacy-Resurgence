"""
Galaxies built by the game client's own generator, for assessment.

    py -3.14 -m sim.client_galaxies COUNT

Each one is New Game's galaxy (release/launcher.py `generate_galaxy`): the
TestBed client builds it from TestBedGalaxy_local.csgalaxy and saves it to a
cs_server this tool starts on PORT. The raw save, before New Game seeds the
AI's designs, is kept as sim/client_galaxies/client_NN.dat, numbered on from
the last one there. Take the client lease first; the port must be free.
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


def port_free(port):
    with socket.socket() as s:
        return s.connect_ex(('127.0.0.1', port)) != 0


def build(count):
    sys.path.insert(0, os.path.join(ROOT, 'release'))
    import launcher
    if launcher.multiplayer_modules() is None:
        raise SystemExit('the turn machinery is not importable from this checkout')
    import gamectl
    if not port_free(PORT):
        raise SystemExit(f'port {PORT} is in use; this tool starts its own server there')
    data = tempfile.mkdtemp(prefix='cs_galaxies_')
    env = dict(os.environ, CS_DATA_DIR=data, CSPORT=str(PORT))
    server = subprocess.Popen([sys.executable, os.path.join(ROOT, 'server', 'cs_server.py')],
                              env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.makedirs(OUT, exist_ok=True)
    first = len(galaxies.client_names())
    try:
        for _ in range(50):
            if not port_free(PORT):
                break
            time.sleep(0.2)
        for k in range(first, first + count):
            started = time.time() - 1
            seeded = os.path.join(data, 'seeded.dat')
            launcher.generate_galaxy(os.path.join(ROOT, 'client'), PASS_FILE,
                                     os.path.join(data, 'saves'), seeded)
            cap = gamectl.newest_capture(os.path.join(data, 'saves'), started)
            with open(cap, encoding='ascii') as f:
                blob = gamectl.decode_blob(f.read())
            out = os.path.join(OUT, f'client_{k:02d}.dat')
            with open(out, 'wb') as f:
                f.write(blob)
            print(f'{os.path.basename(out)}: {len(blob)} bytes', flush=True)
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__ == '__main__':
    build(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
