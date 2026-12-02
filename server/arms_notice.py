"""
arms_notice.py: the operator hears once a day of coats of arms waiting

The referee worker calls an `ArmsSummary` on every pass. At most once an hour
it reads the uploads still pending, and when there are any and no summary went
out in the last day, it sends the operator one summary naming them, oldest
first. A summary that fails to send is tried at the next look.

Each upload is named by its id, galaxy and empire, as `arms_tool.py list`
shows it. The operator pastes the ones to approve into a Claude Code session,
which shows each image (`arms_tool.py show`) and approves them with
`arms_tool.py approve`. Players are told nothing:
an owner sees their own upload while it waits, other players see it once it is
approved, and a refused one is shown to nobody.

On a Firebase store the summary is a WARNING entry in the project's `arms`
log, which a Cloud Monitoring log-based alert emails to the operator, as the
end-vote notice does. The time of the last summary is kept in
`<prefix>_arms_meta/summary`, shared by every worker on the project. A folder
store keeps no uploads and sends nothing.
"""
import datetime
import time

LOG_NAME = 'arms'
SUMMARY_EVERY = 24 * 3600       # at most one summary a day
LOOK_EVERY = 3600               # Firestore is read at most once an hour


def when(ts) -> str:
    try:
        return datetime.datetime.fromtimestamp(
            float(ts), datetime.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    except (TypeError, ValueError):
        return '?'


def summary(rows) -> dict:
    """The summary of pending uploads `rows`, oldest first."""
    rows = sorted(rows, key=lambda r: int(r.get('id') or 0))
    ids = [int(r.get('id') or 0) for r in rows]
    oldest = min((r.get('uploaded_at') for r in rows
                  if r.get('uploaded_at') is not None), default=None)
    n = len(ids)
    what = 'coat of arms waits' if n == 1 else 'coats of arms wait'
    each = '; '.join(f'{label(r)} since {when(r.get("uploaded_at"))}'
                     for r in rows)
    return {
        'count': n, 'ids': ids, 'oldest_at': oldest,
        'message': (f'{n} {what} for approval: {each}. Paste the ones to '
                    f'approve into Claude Code in the resurgence folder.'),
    }


def label(rec) -> str:
    """'6 galaxy-one/tmog66': an upload's id, its galaxy and its empire."""
    return (f'{rec.get("id")} {rec.get("galaxy") or "?"}/'
            f'{rec.get("civ") or "?"}')


def check(pending, last_sent, mark_sent, send=None, now=None,
          log=print) -> str:
    """Send one summary when uploads wait and none went out in the last day.

    `pending()` returns the pending uploads, `last_sent()` the time of the
    last summary or None, `mark_sent(at, ids)` records one. Returns 'sent',
    'held' (one went out within the day), 'failed' or '' (nothing waits)."""
    now = time.time() if now is None else now
    rows = pending()
    if not rows:
        return ''
    last = last_sent()
    if last is not None and now - last < SUMMARY_EVERY:
        return 'held'
    s = summary(rows)
    if send is None:
        log(f'  arms: {s["message"]} This store has no notice channel, so '
            f'only this log says so.')
    else:
        try:
            send(s)
        except Exception as exc:                            # noqa: BLE001
            log(f'  arms: WARNING the summary of {s["count"]} waiting was '
                f'not sent, {type(exc).__name__}: {exc}; it is tried again '
                f'at the next look')
            return 'failed'
        log(f'  arms: the operator was sent a summary: {s["message"]}')
    mark_sent(now, s['ids'])
    return 'sent'


def summary_doc(fs, prefix: str):
    import firebase_store
    return fs.collection(prefix + firebase_store.ARMS_META_SUFFIX).document(
        'summary')


def check_store(store, now=None, log=print, send=None) -> str:
    """`check` against a Firebase store's project, or '' for a folder store."""
    project = getattr(store, 'project', None)
    if not project:
        return ''
    import arms_tool
    import end_vote
    fs, prefix = store.fs, store.prefix
    doc = summary_doc(fs, prefix)

    def last_sent():
        snap = doc.get()
        return (snap.to_dict() or {}).get('sent_at') if snap.exists else None

    def mark_sent(at, ids):
        doc.set({'sent_at': at, 'ids': ids})

    if send is None:
        def send(s):
            end_vote.write_warning(project, LOG_NAME, s)
    return check(lambda: arms_tool.list_arms(fs, prefix), last_sent,
                 mark_sent, send=send, now=now, log=log)


class ArmsSummary:
    """The worker's daily look at the uploads waiting. Called with the
    galaxies of each pass; it uses the first one on a Firebase store, since
    uploads are kept per project, not per galaxy."""

    def __init__(self, look=check_store, log=print, every=LOOK_EVERY):
        self.look, self.log, self.every = look, log, every
        self.looked_at = None

    def __call__(self, galaxies, now: float) -> str:
        if self.looked_at is not None and now - self.looked_at < self.every:
            return ''
        store = next((g.store for g in galaxies
                      if getattr(g.store, 'project', None)), None)
        if store is None:
            return ''
        self.looked_at = now
        try:
            return self.look(store, now=now, log=self.log)
        except Exception as exc:                            # noqa: BLE001
            self.log(f'  arms: uploads not read ({type(exc).__name__}: '
                     f'{exc}); looking again in an hour')
            return 'failed'
