"""
offsite_backup.py: a copy of the project's Firestore and Storage outside it
    python offsite_backup.py backup D:\\Backups\\CSBackup
    python offsite_backup.py list D:\\Backups\\CSBackup
    python offsite_backup.py restore D:\\Backups\\CSBackup\\2026-12-07 --project demo-restore
    python offsite_backup.py stage D:\\Backups\\CSBackup

Firestore keeps its own daily and weekly backups and seven days of
point-in-time recovery, and Storage keeps deleted files seven days, but all of
those go if the project does (Operations Checklist OPS-2). This keeps a copy on
the operator's PC.

`backup` writes `<dir>\\<date>\\`: `firestore.jsonl`, one line per document,
`{"path", "data"}`, its timestamps, bytes and references tagged so they read
back as they were; `storage\\`, every object in the bucket; and
`manifest.json`, the counts and the time. A file unchanged since the last
snapshot is a hard link to it, so a day costs only what changed. Snapshots past
`--keep` days are deleted, oldest first; a snapshot without a manifest is an
interrupted one and is deleted too.

Left out: the relay's diagnostic logs and their daily counts, which expire on
their own and hold what players sent to diagnose a problem, and the standby
bundle, which `standby_vm.py prepare` makes again.

`restore` writes a snapshot into a project and bucket, for the emulators or a
replacement project; it refuses `cs-resurgence` unless `--into-live`. `stage`
copies this script beside the snapshots, so the scheduled task does not depend
on a checkout's branch; the staged copy reads the server's modules from
`CS_SERVER_DIR` (`docs/Runbook.md`, Backups).
"""
from __future__ import annotations

import argparse
import base64
import datetime
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# A staged copy finds the server's modules through CS_SERVER_DIR.
SERVER = os.environ.get('CS_SERVER_DIR') or os.path.dirname(HERE)
for _d in (SERVER, os.path.join(SERVER, 'dev_tools'), HERE):
    if _d not in sys.path:
        sys.path.insert(0, _d)

LIVE = 'cs-resurgence'
BUCKET = 'cs-resurgence.firebasestorage.app'
PREFIX = 'beta'
KEEP = 14
SKIP_COLLECTIONS = ('_logs', '_log_quota')   # after the prefix
SKIP_OBJECTS = ('standby/',)
MANIFEST = 'manifest.json'
DOCS = 'firestore.jsonl'
OBJECTS = 'storage'


def open_project(project: str, bucket: str):
    from firebase_store import FirebaseTurnStore
    store = FirebaseTurnStore(project, '*', bucket=bucket)
    return store.fs, store.bucket


# Firestore values that JSON has no type for.
def encode(value):
    from google.cloud.firestore_v1 import DocumentReference, GeoPoint
    if isinstance(value, dict):
        return {k: encode(v) for k, v in value.items()}
    if isinstance(value, list):
        return [encode(v) for v in value]
    if isinstance(value, datetime.datetime):
        return {'$ts': value.isoformat()}
    if isinstance(value, bytes):
        return {'$bytes': base64.b64encode(value).decode('ascii')}
    if isinstance(value, DocumentReference):
        return {'$ref': value.path}
    if isinstance(value, GeoPoint):
        return {'$geo': [value.latitude, value.longitude]}
    return value


def decode(value, fs):
    from google.cloud.firestore_v1 import GeoPoint
    if isinstance(value, list):
        return [decode(v, fs) for v in value]
    if isinstance(value, dict):
        if len(value) == 1:
            (tag, raw), = value.items()
            if tag == '$ts':
                return datetime.datetime.fromisoformat(raw)
            if tag == '$bytes':
                return base64.b64decode(raw)
            if tag == '$ref':
                return fs.document(raw)
            if tag == '$geo':
                return GeoPoint(*raw)
        return {k: decode(v, fs) for k, v in value.items()}
    return value


def skipped(collection_id: str, prefix: str = PREFIX) -> bool:
    return collection_id in tuple(prefix + s for s in SKIP_COLLECTIONS)


def documents(fs, prefix: str = PREFIX):
    """Every document snapshot, with each subcollection's, depth first."""
    def walk(collection):
        refs = list(collection.list_documents())
        for snap in fs.get_all(refs):
            if snap.exists:
                yield snap
        for ref in refs:
            for sub in ref.collections():
                yield from walk(sub)
    for top in fs.collections():
        if not skipped(top.id, prefix):
            yield from walk(top)


def _same(a: str, b: str) -> bool:
    try:
        return (os.path.getsize(a) == os.path.getsize(b)
                and open(a, 'rb').read() == open(b, 'rb').read())
    except OSError:
        return False


def snapshots(root: str) -> list:
    """Complete snapshot folders under `root`, oldest first."""
    if not os.path.isdir(root):
        return []
    return sorted(d for d in os.listdir(root)
                  if os.path.exists(os.path.join(root, d, MANIFEST)))


def backup(fs, bucket, root: str, keep: int = KEEP, today: str = None,
           prefix: str = PREFIX, log=print) -> dict:
    today = today or datetime.date.today().isoformat()
    previous = [d for d in snapshots(root) if d != today]
    last = os.path.join(root, previous[-1]) if previous else None
    dst = os.path.join(root, today)
    part = dst + '.partial'
    shutil.rmtree(part, ignore_errors=True)
    os.makedirs(os.path.join(part, OBJECTS))

    docs = 0
    with open(os.path.join(part, DOCS), 'w', encoding='utf-8',
              newline='\n') as out:
        for snap in documents(fs, prefix):
            out.write(json.dumps({'path': snap.reference.path,
                                  'data': encode(snap.to_dict())},
                                 sort_keys=True) + '\n')
            docs += 1

    objects = linked = size = 0
    for blob in bucket.list_blobs():
        if blob.name.endswith('/') or blob.name.startswith(SKIP_OBJECTS):
            continue
        path = os.path.join(part, OBJECTS, *blob.name.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        blob.download_to_filename(path)
        objects += 1
        size += os.path.getsize(path)
        old = (os.path.join(last, OBJECTS, *blob.name.split('/'))
               if last else None)
        if old and _same(path, old):
            os.remove(path)
            os.link(old, path)
            linked += 1

    done = {'at': time.time(), 'documents': docs, 'objects': objects,
            'bytes': size, 'linked': linked}
    with open(os.path.join(part, MANIFEST), 'w', encoding='utf-8') as f:
        json.dump(done, f, indent=1)
    shutil.rmtree(dst, ignore_errors=True)
    os.replace(part, dst)
    log(f'  backup: {today}: {docs} documents, {objects} objects '
        f'({size / 1e6:.1f} MB, {linked} unchanged and linked)')

    for name in os.listdir(root):
        full = os.path.join(root, name)
        if (os.path.isdir(full) and name not in snapshots(root)
                and name[:4].isdigit()):
            shutil.rmtree(full, ignore_errors=True)
            log(f'  backup: removed the interrupted {name}')
    for name in snapshots(root)[:-keep] if keep else []:
        shutil.rmtree(os.path.join(root, name), ignore_errors=True)
        log(f'  backup: removed {name}, past {keep} days')
    return done


def restore(fs, bucket, snapshot: str, log=print) -> dict:
    docs = objects = 0
    batch = fs.batch()
    with open(os.path.join(snapshot, DOCS), encoding='utf-8') as f:
        for line in f:
            row = json.loads(line)
            batch.set(fs.document(row['path']), decode(row['data'], fs))
            docs += 1
            if docs % 400 == 0:
                batch.commit()
                batch = fs.batch()
    batch.commit()
    base = os.path.join(snapshot, OBJECTS)
    for here, _dirs, files in os.walk(base):
        for name in files:
            path = os.path.join(here, name)
            key = os.path.relpath(path, base).replace(os.sep, '/')
            bucket.blob(key).upload_from_filename(path)
            objects += 1
    log(f'  restore: {docs} documents and {objects} objects from {snapshot}')
    return {'documents': docs, 'objects': objects}


def stage(root: str, log=print) -> str:
    os.makedirs(os.path.join(root, 'tool'), exist_ok=True)
    dst = os.path.join(root, 'tool', os.path.basename(__file__))
    shutil.copy2(__file__, dst)
    log(f'  stage: {dst}')
    return dst


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('backup')
    p.add_argument('root')
    p.add_argument('--keep', type=int, default=KEEP)
    p.add_argument('--project', default=LIVE)
    p.add_argument('--bucket', default=BUCKET)
    p = sub.add_parser('list')
    p.add_argument('root')
    p = sub.add_parser('restore')
    p.add_argument('snapshot')
    p.add_argument('--project', required=True)
    p.add_argument('--bucket', required=True)
    p.add_argument('--into-live', action='store_true')
    p = sub.add_parser('stage')
    p.add_argument('root')
    args = ap.parse_args(argv)

    if args.cmd == 'stage':
        stage(args.root)
        return 0
    if args.cmd == 'list':
        for name in snapshots(args.root):
            with open(os.path.join(args.root, name, MANIFEST),
                      encoding='utf-8') as f:
                m = json.load(f)
            print(f'  {name}  {m["documents"]} documents, {m["objects"]} '
                  f'objects, {m["bytes"] / 1e6:.1f} MB')
        return 0
    if args.cmd == 'restore':
        if args.project == LIVE and not args.into_live:
            print(f'refused: restoring into {LIVE} overwrites the live '
                  f'galaxies; pass --into-live to mean it')
            return 2
        fs, bucket = open_project(args.project, args.bucket)
        restore(fs, bucket, args.snapshot)
        return 0
    fs, bucket = open_project(args.project, args.bucket)
    backup(fs, bucket, args.root, keep=args.keep)
    return 0


if __name__ == '__main__':
    sys.exit(main())
