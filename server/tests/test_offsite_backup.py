"""
test_offsite_backup.py: the off-project copy backs up and restores (OPS-2)
===========================================================================
    python functions/emulators.py --only firestore,storage,auth

    set FIRESTORE_EMULATOR_HOST=127.0.0.1:8080
    set STORAGE_EMULATOR_HOST=http://127.0.0.1:9199
    server\\.venv\\Scripts\\python.exe server\\tests\\test_offsite_backup.py

A galaxy in one emulator project is backed up to a folder, restored into a
second project and bucket, and read back the same: documents with their
timestamps, bytes and references, subcollections, and every object. The
relay's logs are left out. A second day links what did not change, an
interrupted day is cleared, and days past `--keep` go.
"""
import datetime
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for d in (HERE, os.path.join(ROOT, 'server'),
          os.path.join(ROOT, 'server', 'dev_tools')):
    if d not in sys.path:
        sys.path.insert(0, d)

import offsite_backup as ob                                     # noqa: E402

PASS, FAIL = [], []
SRC_PROJECT, DST_PROJECT = 'demo-cs-resurgence', 'demo-cs-restore'
SRC_BUCKET, DST_BUCKET = 'demo-backup-src', 'demo-backup-dst'


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def wipe(fs, bucket):
    for top in fs.collections():
        fs.recursive_delete(top)
    for blob in list(bucket.list_blobs()):
        blob.delete()


def seed(fs, bucket, tag):
    when = datetime.datetime(2026, 12, 7, 4, 0, tzinfo=datetime.timezone.utc)
    g = fs.collection(f'{tag}').document('galaxy-one')
    g.set({'turn': 12, 'civs': ['A', 'B'], 'seats': {'uid1': 'A'},
           'when': when, 'raw': b'\x00\x01', 'me': g, 'n': None})
    g.collection('archive').document('0011').set({'hash': 'abc'})
    fs.collection(f'{tag}_fame').document('uid1').set({'total': 3})
    fs.collection(f'{tag}_logs').document('x').set({'text': 'player log'})
    fs.collection(f'{tag}_log_quota').document('d').set({'n': 1})
    for name, body in (('beta/galaxy-one/turns/0012.b64', b'turn12'),
                       ('beta/galaxy-one/archive/0011.json', b'{}'),
                       ('standby/bundle.zip', b'big')):
        bucket.blob(name).upload_from_string(body)


def main():
    if not os.environ.get('FIRESTORE_EMULATOR_HOST'):
        print('SKIPPED: no FIRESTORE_EMULATOR_HOST. This run says nothing '
              'about backups.')
        return 0
    from google.cloud import storage
    src_fs, src_bucket = ob.open_project(SRC_PROJECT, SRC_BUCKET)
    dst_fs, dst_bucket = ob.open_project(DST_PROJECT, DST_BUCKET)
    for b, project in ((src_bucket, SRC_PROJECT), (dst_bucket, DST_PROJECT)):
        try:
            storage.Client(project=project).create_bucket(b.name)
        except Exception:                                   # noqa: BLE001
            pass
    tag = f'backup{int(time.time())}'
    wipe(src_fs, src_bucket)
    wipe(dst_fs, dst_bucket)
    seed(src_fs, src_bucket, tag)
    root = tempfile.mkdtemp(prefix='offsite_')
    said = []
    try:
        print('\nday one')
        got = ob.backup(src_fs, src_bucket, root, today='2026-12-01',
                        prefix=tag, log=said.append)
        check('two documents and their subcollection, logs left out',
              got['documents'], 3)
        check('the objects, the standby bundle left out', got['objects'], 2)
        lines = [json.loads(x) for x in
                 open(os.path.join(root, '2026-12-01', ob.DOCS),
                      encoding='utf-8')]
        check('no log collection is in the copy',
              any('_log' in x['path'] for x in lines), False)

        print('\nrestored into another project')
        ob.restore(dst_fs, dst_bucket, os.path.join(root, '2026-12-01'),
                   log=said.append)
        g = dst_fs.document(f'{tag}/galaxy-one').get().to_dict()
        check('fields, a timestamp, bytes and None read back',
              (g['turn'], g['civs'], g['seats'], g['when'].isoformat(),
               g['raw'], g['n']),
              (12, ['A', 'B'], {'uid1': 'A'}, '2026-12-07T04:00:00+00:00',
               b'\x00\x01', None))
        check('a reference reads back as a reference to the same path',
              g['me'].path, f'{tag}/galaxy-one')
        check('the subcollection document',
              dst_fs.document(f'{tag}/galaxy-one/archive/0011').get()
              .to_dict(), {'hash': 'abc'})
        check('the objects', sorted((b.name, b.download_as_bytes())
                                    for b in dst_bucket.list_blobs()),
              [('beta/galaxy-one/archive/0011.json', b'{}'),
               ('beta/galaxy-one/turns/0012.b64', b'turn12')])
        check('restore refuses the live project unless asked',
              ob.main(['restore', os.path.join(root, '2026-12-01'),
                       '--project', ob.LIVE, '--bucket', 'x']), 2)

        print('\nlater days')
        src_bucket.blob('beta/galaxy-one/turns/0013.b64') \
            .upload_from_string(b'turn13')
        got = ob.backup(src_fs, src_bucket, root, today='2026-12-02',
                        prefix=tag, log=said.append)
        check('an unchanged object is linked, a new one is not',
              (got['objects'], got['linked']), (3, 2))
        a = os.path.join(root, '2026-12-01', ob.OBJECTS, 'beta',
                         'galaxy-one', 'turns', '0012.b64')
        b = os.path.join(root, '2026-12-02', ob.OBJECTS, 'beta',
                         'galaxy-one', 'turns', '0012.b64')
        check('and is the same file on disk', os.path.samefile(a, b), True)
        os.makedirs(os.path.join(root, '2026-12-03.partial'))
        os.makedirs(os.path.join(root, '2026-12-03'))
        ob.backup(src_fs, src_bucket, root, today='2026-12-04', keep=2,
                  prefix=tag, log=said.append)
        check('an interrupted day is cleared and only the last two are kept',
              sorted(os.listdir(root)), ['2026-12-02', '2026-12-04'])
        check('the linked file outlives the day it was first written',
              open(b, 'rb').read(), b'turn12')
    finally:
        shutil.rmtree(root, ignore_errors=True)
        wipe(src_fs, src_bucket)
        wipe(dst_fs, dst_bucket)

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
