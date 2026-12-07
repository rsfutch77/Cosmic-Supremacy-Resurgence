"""
moderation.py: content an admin removed, applied at the turn boundary

    pending = moderation.pending(store.state())
    blob, done = moderation.apply(pending, blob, log=log)     # before publish
    moderation.commit(store, pending, done, new_turn, log=log)  # after it

What waits is the galaxy state's `moderation`, written by
`dev_tools/moderation_tool.py`, read by the referee and never served:

  messages   [key]   a player message, by `message_key`: its subject and body
                     are replaced in the string table, so every copy of it, the
                     sender's and each recipient's, reads as removed
  civ_names  [civ]   a civilization name the player chose, reset to
                     NEUTRAL_NAME; the civ is told in its note for the new turn

Text is replaced rather than items removed, so every news list keeps its
shape. Whatever was pending when the turn closed is cleared once the new turn
is published, applied or not, and the log says which.
"""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (HERE, os.path.join(HERE, 'dev_tools')):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import turn_store                                               # noqa: E402

KEY = turn_store.MODERATION_KEY
MESSAGES, CIV_NAMES = 'messages', 'civ_names'

SUBJECT_SEP = b' - Subject: '
REMOVED_SUBJECT = b'(removed by an admin)'
REMOVED_BODY = (b'This message was removed by an admin because it broke the '
                b'community guidelines.')
NEUTRAL_NAME = 'Empire {oid}'
RENAMED_NOTE = [
    'An admin reset your civilization name because it broke the community '
    'guidelines.',
    'Your empire is now called {name}. Nothing else about it has changed.',
]


def message_key(subject: bytes, body: bytes) -> str:
    """A message's key: the same for the sender's copy and each recipient's."""
    return hashlib.sha256(subject + b'\0' + body).hexdigest()[:12]


def pending(state) -> dict:
    """`{MESSAGES: [key], CIV_NAMES: [civ]}` waiting in the state."""
    raw = (state or {}).get(KEY) or {}
    return {kind: [str(x) for x in (raw.get(kind) or []) if isinstance(x, str)]
            for kind in (MESSAGES, CIV_NAMES)}


def messages(blob) -> list:
    """Every player message in every civ's news list.

    Each is `{key, civ, type, turn, subject, body, title_id, body_id}`, `civ`
    the list it is in. A list or table that does not read is skipped.
    """
    import inject_civ as icv
    import news
    table = news.read_table(blob)
    if table is None:
        return []
    strings = table[1]
    out = []
    for owner in icv.owner_records(blob):
        for item in news.items_of(blob, owner['oid']) or []:
            if item['type'] not in (news.RECEIVED, news.SENT):
                continue
            title = strings.get(item['title_id'])
            body = strings.get(item['body_id'])
            if title is None or body is None or SUBJECT_SEP not in title:
                continue
            subject = title.split(SUBJECT_SEP, 1)[1]
            out.append({'key': message_key(subject, body), 'civ': owner['name'],
                        'type': item['type'], 'turn': item['turn'],
                        'subject': subject, 'body': body,
                        'title_id': item['title_id'],
                        'body_id': item['body_id']})
    return out


def neutral_name(oid: int) -> str:
    return NEUTRAL_NAME.format(oid=oid)


def apply(waiting: dict, blob: bytes, log=print):
    """`blob` with what is waiting removed, and `{MESSAGES: [key], CIV_NAMES:
    [civ]}` for what was found and changed."""
    done = {MESSAGES: [], CIV_NAMES: []}
    keys = set(waiting.get(MESSAGES) or ())
    if keys:
        import news
        next_id, strings = news.read_table(blob) or (None, None)
        if strings is not None:
            for m in messages(blob):
                if m['key'] not in keys:
                    continue
                head = strings[m['title_id']].split(SUBJECT_SEP, 1)[0]
                strings[m['title_id']] = head + SUBJECT_SEP + REMOVED_SUBJECT
                strings[m['body_id']] = REMOVED_BODY
                if m['key'] not in done[MESSAGES]:
                    done[MESSAGES].append(m['key'])
            if done[MESSAGES]:
                blob = news.write_table(blob, next_id, strings)
        for key in sorted(keys - set(done[MESSAGES])):
            log(f'  moderation: message {key} is not in this turn; nothing '
                f'to remove')
        for key in done[MESSAGES]:
            log(f'  moderation: removed message {key}')

    civs = waiting.get(CIV_NAMES) or ()
    if civs:
        import inject_civ as icv
        import merge_orders as mo
        oids = {o['name']: o['oid'] for o in icv.owner_records(blob)}
        for civ in civs:
            oid = oids.get(civ)
            got = None if oid is None else mo.civ_identity(blob, oid)
            if got is None or not got[0]:
                log(f'  moderation: {civ} has no civilization name to reset')
                continue
            _name, reveal, arms = got
            blob = mo.set_civ_identity(blob, oid,
                                       neutral_name(oid).encode('ascii'),
                                       reveal, arms)
            done[CIV_NAMES].append(civ)
            log(f'  moderation: reset {civ}\'s civilization name to '
                f'{neutral_name(oid)!r}')
    return blob, done


def commit(store, waiting: dict, done: dict, new_turn: int, blob=None,
           log=print) -> None:
    """After the publish: tell each renamed civ, and clear what was waiting.

    Anything the operator queued while the turn was closing stays queued.
    `blob` is the published turn, for each renamed civ's new name.
    """
    if not any(waiting.values()):
        return
    names = {}
    if blob is not None and done.get(CIV_NAMES):
        import inject_civ as icv
        names = {o['name']: neutral_name(o['oid'])
                 for o in icv.owner_records(blob)}
    for civ in done.get(CIV_NAMES) or ():
        lines = [line.format(name=names.get(civ, 'renamed'))
                 for line in RENAMED_NOTE]
        try:
            store.put_note(civ, new_turn,
                           list(store.note(civ, new_turn)) + lines)
        except OSError as exc:
            log(f'  moderation: could not tell {civ} about its new name, '
                f'{exc}')
    now = pending(store.state())
    left = {kind: [x for x in now[kind] if x not in waiting[kind]]
            for kind in now}
    store.update_state({KEY: left})
