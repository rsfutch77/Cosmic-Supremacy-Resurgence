"""
end_vote.py: the operator hears when a galaxy's players vote to end it

The referee calls `check` after each published turn with the civs whose
"Vote to End the Galaxy" box stands. When those reach a majority of the
galaxy's voters, the operator is sent one notice, and the galaxy state holds
`turn_store.END_NOTICE_KEY` until the votes fall below a majority again. A
notice that fails to send is retried at the next turn.

Nothing here ends a galaxy. The operator decides, with `galaxy_tool.py close`.

The voters are the roster's civs that a player holds and is using: bots,
reclaimed seats and idle seats do not vote and do not count. A seat is idle once
it has missed as many turns in a row as the galaxy's reclaim threshold
(`abandonment.thresholds`, 48 by default, 0 turns the rule off). A Sandbox
would take such a seat back; any other galaxy keeps it, and it is left out of
the count only. Playing a turn makes the seat count again.

The operator's email is rate limited to one a day by the Cloud Monitoring
policy "A galaxy's players vote to end it", not here.

On a Firebase store the notice is a WARNING entry in the project's `end-vote`
log, which a Cloud Monitoring log-based alert emails to the operator. The
referee's service account needs `roles/logging.logWriter`. A folder store has
no channel, and the notice goes to the referee's log alone.
"""
import time

import abandonment
import turn_store

LOG_NAME = 'end-vote'
LOGGING_URL = 'https://logging.googleapis.com/v2/entries:write'
LOGGING_SCOPE = 'https://www.googleapis.com/auth/logging.write'


def idle_civs(store, state, through: int) -> list:
    """The roster's civs that have missed the reclaim threshold's worth of
    turns in a row, counted through turn `through`. Empty when the rule is off
    or the archive cannot be read."""
    _warn, reclaim_at = abandonment.thresholds(state)
    if not reclaim_at:
        return []
    out = []
    for civ in (state or {}).get('civs') or []:
        try:
            missed = abandonment.missed_streak(store, civ, through,
                                               limit=reclaim_at)
        except Exception:                                   # noqa: BLE001
            continue
        if missed >= reclaim_at:
            out.append(civ)
    return out


def voters(state, idle=()) -> list:
    """The roster's civs a player holds and is using, in roster order."""
    state = state or {}
    bots = set(turn_store.bots_of(state))
    taken = set(turn_store.reclaimed_of(state) or {})
    away = set(idle or ())
    return [c for c in state.get('civs') or []
            if c not in bots and c not in taken and c not in away]


def tally(state, votes, idle=()) -> dict:
    """{voted, of, majority}: the voters among `votes` in roster order, how
    many voters there are, and whether more than half of them voted."""
    who = voters(state, idle)
    voted = [c for c in who if c in set(votes or ())]
    return {'voted': voted, 'of': len(who),
            'majority': bool(who) and 2 * len(voted) > len(who)}


def write_warning(project: str, log_name: str, payload: dict,
                  labels: dict = None) -> None:
    """Write one WARNING entry to `project`'s `log_name` log. A log-based
    alert on that log emails the operator."""
    import google.auth
    from google.auth.transport.requests import AuthorizedSession
    creds, _ = google.auth.default(scopes=[LOGGING_SCOPE])
    if hasattr(creds, 'with_quota_project'):
        creds = creds.with_quota_project(project)
    entry = {
        'logName': f'projects/{project}/logs/{log_name}',
        'resource': {'type': 'global', 'labels': {'project_id': project}},
        'severity': 'WARNING',
        'labels': labels or {},
        'jsonPayload': payload,
    }
    got = AuthorizedSession(creds).post(LOGGING_URL,
                                        json={'entries': [entry]},
                                        timeout=30)
    if got.status_code != 200:
        raise OSError(f'Cloud Logging answered {got.status_code}: '
                      f'{got.text[:200]}')


def cloud_sender(project: str):
    """A sender that writes the notice to `project`'s `end-vote` log."""
    def send(galaxy: str, notice: dict) -> None:
        write_warning(project, LOG_NAME, {
            'message': (f'{galaxy}: {len(notice["voted"])} of '
                        f'{notice["of"]} civs vote to end the galaxy, as '
                        f'of turn {notice["turn"]}. Nothing ends it until '
                        f'the operator does.'),
            'galaxy': galaxy, **notice}, labels={'galaxy': galaxy})
    return send


def sender_for(store):
    """The notice channel for a store, or None for a folder store."""
    project = getattr(store, 'project', None)
    return cloud_sender(project) if project else None


def check(store, turn: int, votes, send=None, log=print, now=None) -> str:
    """Send the operator a notice when the votes first reach a majority, and
    clear the mark once they fall below one. Returns what happened: 'sent',
    'held' (already sent for this majority), 'cleared', 'failed' or ''."""
    state = store.state()
    t = tally(state, votes, idle_civs(store, state, turn - 1))
    noticed = state.get(turn_store.END_NOTICE_KEY)
    galaxy = getattr(store, 'galaxy', None) or 'this galaxy'
    if not t['majority']:
        if noticed:
            store.update_state({turn_store.END_NOTICE_KEY: None})
            log(f'  end vote: {len(t["voted"])} of {t["of"]}, below a '
                f'majority again; the next majority sends a new notice')
            return 'cleared'
        return ''
    if noticed:
        return 'held'
    notice = {'turn': turn, 'voted': t['voted'], 'of': t['of'],
              'at': time.time() if now is None else now}
    line = (f'{len(t["voted"])} of {t["of"]} civs vote to end {galaxy} '
            f'({", ".join(t["voted"])}), as of turn {turn}')
    if send is None:
        log(f'  end vote: {line}; this store has no notice channel, so only '
            f'this log says so')
    else:
        try:
            send(galaxy, notice)
        except Exception as exc:                            # noqa: BLE001
            log(f'  end vote: WARNING the notice of {line} was not sent, '
                f'{type(exc).__name__}: {exc}; it is tried again next turn')
            return 'failed'
        log(f'  end vote: the operator was sent notice: {line}')
    store.update_state({turn_store.END_NOTICE_KEY: notice})
    return 'sent'
