"""
turn_store.py: where a galaxy's turns and submissions live
===========================================================
    from turn_store import TurnStore
    store = TurnStore(root)
    store.start(blob, civs=["DemoPlayer", "Neighbor"], turn_seconds=3600)

    turn, deadline = store.current()          # what a player should be playing
    blob = store.turn_blob(turn)              # the state for that turn
    store.submit("DemoPlayer", turn, mine)    # what that player handed back
    store.publish(turn + 1, next_blob)        # the referee moves the clock on

A player's launcher, other players' launchers and the referee agree about one
galaxy only through this interface. `TurnStore` is a directory (one machine or a
shared folder), `HttpTurnStore` talks to the relay function in `functions/` or,
in tests, to `turn_server.py`, and `FirebaseTurnStore` (`firebase_store.py`) is
Firestore and Cloud Storage, used by the referee only because it needs admin
credentials.
`open_store` takes a spec string for any of the three.

The directory layout:

    state.json              turn number, deadline, turn length, the civ roster
    turns/0007.b64          the authoritative state for turn 7
    copies/0000/1.b64       turn 0 as it was before an early seating replaced it
    submissions/0007/X.b64  what civ X handed back for turn 7
    notes/0007/X.txt        what the referee refused from civ X's turn 7
    archive/0007.json       what the referee did, once it has done it
    joins/X.json            a seat a stranger has asked for
    joins/done/X.json       what the worker decided about it

Writes go to a temporary file and are renamed, so contents are never torn. Over
SMB the file can be briefly absent or locked during the rename, so readers retry
on `FileNotFoundError` and `PermissionError`.

The deadline is an absolute epoch time, written only by the referee.

`status` is set by the operator. A closed galaxy refuses submissions and stays
readable. `reclaimed` records seats taken back for missed turns (which turn, how
many missed) so a refusal can explain itself.
"""
import base64
import hashlib
import json
import math
import os
import re
import struct
import sys
import threading
import time
import urllib.parse
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'dev_tools'))

import save_parser as sp

STATE_RETRY_SECONDS = 2.0    # reader wait for a state.json being replaced


WRITE_RETRY_SECONDS = 10.0   # writer retry while a reader holds the target

# How long one `/state` answer serves `HttpTurnStore`'s state accessors. Must
# stay under `player_turn.POLL_FLOOR` so every scheduled poll reaches the
# service.
STATE_SECONDS = 1.5

# The largest a submission may decompress to. Equal to
# `referee.MAX_SUBMISSION_BYTES`, written out because `referee` imports this
# module; the two must agree.
MAX_DECODED_BYTES = 8 * 1024 * 1024

# The most read of one answer from the relay or Storage: an uncompressed turn
# at the cap above, in base64, with room to spare.
MAX_ANSWER_BYTES = 2 * MAX_DECODED_BYTES
# The most read of a refusal's body, which holds one sentence.
MAX_ERROR_BYTES = 64 * 1024

# A galaxy's status key and values. A state with no status is open.
STATUS_KEY = 'status'
OPEN, CLOSED = 'open', 'closed'

# Optional fields read by a launcher explaining a refusal.
CLOSED_REASON_KEY = 'closed_reason'
RECLAIMED_KEY = 'reclaimed'

# Optional state fields: who was seated at a boundary (written by
# `joins.commit`), the oldest build allowed to play, and the missed-turn
# thresholds `abandonment` reads. Defined here so
# `firebase_store.STATE_FIELDS` can list them.
# `release/launcher.py` holds its own `MIN_BUILD_KEY`; the two must agree.
JOINED_KEY = 'joined'
MIN_BUILD_KEY = 'min_build'

# The text a player reads before joining this galaxy. A launcher reads it from
# `/state` on the join step; one that finds none shows its bundled default.
# Written by `galaxy_tool.py notice`.
NOTICE_KEY = 'notice'


def build_parts(build) -> tuple:
    """The orderable part of a build name: "0.1.10+dev" gives (0, 1, 10).
    As `launcher.build_parts`."""
    lead = re.match(r'\d+(?:\.\d+)*', str(build or '').strip())
    return tuple(int(p) for p in lead.group(0).split('.')) if lead else ()


def build_below_minimum(build, state) -> bool:
    """Whether `build` is older than the galaxy's `min_build`, as
    `launcher.build_is_below` decides. A minimum that is not a build holds
    nobody back; a build with no number is below every minimum."""
    want = build_parts((state or {}).get(MIN_BUILD_KEY))
    if not want:
        return False
    have = build_parts(build)
    width = max(len(have), len(want))
    return (have + (0,) * (width - len(have))
            < want + (0,) * (width - len(want)))

# The civs served their own view of a turn (`fog.project`), as
# `{"<turn>": [civ, ...]}`, for the current turn and the one before it. A
# roster civ not named is served the turn itself, which is its view; see
# `served_copy`. Every turn's views are kept for the replay (`replay_problem`).
VIEWS_KEY = 'views'
# The view a caller with none of its own is served: the turn with every civ's
# news withheld. Longer than NAME_LIMIT, so no civ can hold the name.
PUBLIC_VIEW = 'public-without-news'
WARN_KEY, RECLAIM_KEY = 'warn_after_misses', 'reclaim_after_misses'

# How many copies of a turn an early seating replaced, as `{"<turn>": n}`.
# Copy 1 is the turn as first published; the current copy is not counted.
# Kept for the referee only, never served.
COPIES_KEY = 'copies'

# Where `rewind` sets aside the turns it takes back, under the galaxy, as
# `rewound/<stamp>/` with the layout the galaxy had. Never served.
REWOUND_DIR = 'rewound'

# Whose messages each civ refuses, as `{civ: [sender civ, ...]}`; an empty list
# blocks nobody. Written by `block_tool.py`, read by the referee, never served.
BLOCKS_KEY = 'blocks'

# Civs whose messages nobody receives, as `{civ: last turn}`: a penalty an admin
# gives for a set number of turns. Messages sent in turns up to and including
# the last are withheld. Written by `block_tool.py mute`, never served.
MUTED_KEY = 'muted'

# The end-galaxy majority the operator was told of, as `{turn, voted, of, at}`,
# or None. Written by `end_vote.check`, never served.
END_NOTICE_KEY = 'end_vote_notice'

# Content an admin removed, waiting for the next boundary, as
# `{"messages": [key], "civ_names": [civ]}`. Written by
# `moderation_tool.py`, read by the referee (`moderation.py`), never served.
MODERATION_KEY = 'moderation'

# Submissions an admin holds out of a turn, as `{"<turn>": [civ, ...]}`, for a
# turn the referee cannot process with them. Written by `submission_tool.py`,
# read by the referee, never served.
HELD_KEY = 'held_submissions'

# State fields only the referee reads.
REFEREE_ONLY_KEYS = (BLOCKS_KEY, END_NOTICE_KEY, MODERATION_KEY,
                     MUTED_KEY, HELD_KEY)

# What kind of galaxy this is. A Sandbox never ends, earns no Fame, and is the
# only kind that takes back a seat its player stopped using. Absent is
# Unranked. Written by `galaxy_tool.py type`.
TYPE_KEY = 'galaxy_type'
SANDBOX, UNRANKED = 'sandbox', 'unranked'
GALAXY_TYPES = (SANDBOX, UNRANKED)


def galaxy_type(state) -> str:
    """`sandbox` or `unranked`. Anything else reads as Unranked, so a bad
    field can never wipe a player."""
    return SANDBOX if (state or {}).get(TYPE_KEY) == SANDBOX else UNRANKED

# How a joiner's homeworld is placed, one of `inject_civ.PLACEMENTS`; absent is
# `farthest`. Read by `joins.apply`, written by `galaxy_tool.py placement`.
PLACEMENT_KEY = 'placement'

# The civs the AI plays, as a list of names. Written by `bot_worker.py --add`;
# a civ not named is never played by a bot.
BOTS_KEY = 'bots'

# How many join requests are waiting, on a galaxy's listing row. Counted when
# the galaxies are listed, never stored in the state.
JOINING_KEY = 'joining'

# A turn that would open with less than this share of its length left skips
# to the next slot.
MIN_TURN_SHARE = 0.5

# Player name rules: the engine's civ name is a 15-character ASCII buffer, and a
# folder store names files for the civ, so Windows-forbidden characters and a
# trailing full stop are refused. `release/launcher.py` `validate_player_name`
# checks the same rules.
NAME_LIMIT = 15
NAME_FORBIDDEN = '\\/:*?"<>|'


def name_problem(name) -> str:
    """Why `name` cannot be a player name, or ''."""
    if not isinstance(name, str) or not name.strip():
        return 'a player name is required'
    if name != name.strip():
        return 'a player name has no leading or trailing spaces'
    if len(name) > NAME_LIMIT:
        return f'a player name is at most {NAME_LIMIT} characters'
    if any(not (' ' <= c <= '~') for c in name):
        return 'a player name is printable ASCII only'
    if any(c in NAME_FORBIDDEN for c in name):
        return f'a player name cannot contain any of {NAME_FORBIDDEN}'
    if name.endswith('.'):
        return 'a player name cannot end in a full stop'
    return ''


class GalaxyClosed(RuntimeError):
    """A submission refused because the operator has ended this galaxy.

    Not a `ValueError`: a malformed submission is worth retrying and this one
    never is.
    """


class SubmissionTooLarge(ValueError):
    """A submission refused for expanding past `MAX_DECODED_BYTES`.

    A `ValueError` so the referee's per-civ fallback drops just that submission.
    """


class AnswerTooLarge(ValueError):
    """An answer longer than its reader allows. Reading stopped at the cap."""


def read_capped(response, limit: int = MAX_ANSWER_BYTES) -> bytes:
    """A response's body, read one byte past `limit` and refused past it."""
    body = response.read(limit + 1)
    if len(body) > limit:
        raise AnswerTooLarge(f'the answer was over {limit // (1024 * 1024)} MB, '
                             f'so it was not read')
    return body


def decode_capped(raw, limit: int = MAX_DECODED_BYTES) -> bytes:
    """`save_parser.decode_save`, refusing a payload that inflates past a cap.

    Decompresses incrementally so the cap applies during the read. The size
    dword is checked first but not trusted.
    """
    if isinstance(raw, str):
        raw = raw.encode('ascii')
    return inflate_capped(base64.b64decode(raw), limit)


def inflate_capped(decoded: bytes, limit: int = MAX_DECODED_BYTES) -> bytes:
    """`decode_capped` for bytes already out of base64: the size dword and the
    zlib stream, the form the Firebase store keeps."""
    if len(decoded) < 4:
        raise ValueError('a submission is at least a four-byte size header')
    expected = struct.unpack_from('<I', decoded, 0)[0]
    if expected > limit:
        raise SubmissionTooLarge(
            f'this submission says it is {expected:,} bytes decompressed, over '
            f'the {limit:,} byte limit')
    engine = zlib.decompressobj()
    blob = engine.decompress(decoded[4:], limit + 1)
    if len(blob) > limit:
        raise SubmissionTooLarge(
            f'this submission expands past the {limit:,} byte limit and was '
            f'refused while it was being read')
    if not engine.eof:
        # Under the cap but unfinished: a truncated payload. Same error as
        # `save_parser.decode_save` raises.
        raise zlib.error('incomplete or truncated stream')
    if len(blob) != expected:
        raise ValueError(f'size mismatch: header says {expected}, '
                         f'got {len(blob)}')
    return blob


def load_capped(path: str, limit: int = MAX_DECODED_BYTES) -> bytes:
    """`save_parser.load_any` for a submission, with the cap applied.

    The file is read with one byte of headroom, never whole, so an oversized
    raw blob is refused without being held.
    """
    with open(path, 'rb') as f:
        raw = f.read(limit + 1)
        over = bool(f.read(1)) or len(raw) > limit
    if raw[:4] in sp.KNOWN_TAGS:
        if over:
            raise SubmissionTooLarge(
                f'this submission is over the {limit:,} byte limit')
        return raw
    if over:
        # A wire form this long is refused without inflating it.
        raise SubmissionTooLarge(
            f'this submission is over the {limit:,} byte limit before it has '
            f'been decompressed')
    return decode_capped(raw.strip(), limit)


def status_of(state) -> str:
    """`open` or `closed` for a galaxy's state. Absent means open."""
    value = (state or {}).get(STATUS_KEY)
    return CLOSED if value == CLOSED else OPEN


def next_deadline(prev, seconds, now=None) -> float:
    """The deadline one turn length after `prev`, so the clock keeps the same
    times however long a tick runs. A slot that leaves less than
    `MIN_TURN_SHARE` of a turn is skipped. Without `prev` the clock starts
    from now."""
    now = time.time() if now is None else now
    seconds = float(seconds)
    if not prev or seconds <= 0:
        return now + seconds
    nxt = float(prev) + seconds
    short = now + seconds * MIN_TURN_SHARE - nxt
    if short > 0:
        nxt += math.ceil(short / seconds) * seconds
    return nxt


def bots_of(state) -> list:
    """The bot civs a galaxy's state names that are also in its roster."""
    state = state or {}
    roster = set(state.get('civs') or [])
    return [c for c in (state.get(BOTS_KEY) or []) if c in roster]


class NotServed(PermissionError):
    """A turn this caller is not served: its views name neither the caller nor
    a view without news, or it is no longer current."""


def served_copy(state, turn: int, civ: str = None):
    """Which copy of `turn` a caller playing `civ` is served (`fog.project`).

    `civ` when the turn's views name it. None, the turn itself, for a roster
    civ the views do not name, since its view is the turn. `PUBLIC_VIEW` for
    any other caller when that view was published. None for anyone while the
    turn is current and was published with no views. Otherwise raises
    `NotServed`. `civ` None is a caller with no seat.
    """
    state = state or {}
    turn = int(turn)
    named = (state.get(VIEWS_KEY) or {}).get(str(turn))
    if named:
        if civ is not None and civ in named:
            return civ
        if civ is not None and civ in (state.get('civs') or ()):
            return None
        if PUBLIC_VIEW in named:
            return PUBLIC_VIEW
        raise NotServed(f'turn {turn} has views and none of them is served '
                        f'to {civ or "a caller with no seat"}')
    if turn == state.get('turn'):
        return None
    raise NotServed(f'turn {turn} is not served; the current turn is '
                    f'{state.get("turn")}')


def serve(store, state, civ: str, turn: int) -> bytes:
    """The copy of `turn` that `served_copy` names, read from `store`."""
    copy = served_copy(state, turn, civ)
    if copy is None:
        return store.turn_blob(turn)
    blob = store.view_blob(copy, turn)
    if blob is None:
        raise NotServed(f'the view of turn {turn} for {copy} is missing')
    return blob


def before_seat(state, civ: str, turn: int) -> str:
    """Why `turn` is not `civ`'s to read, or ''.

    A civ that joined holds nothing from before the turn it was seated, so a
    player who takes a reclaimed name never reads the earlier holder's turns,
    orders or notes. A civ with no joined record was on the roster from the
    start.
    """
    joined = (((state or {}).get(JOINED_KEY) or {}).get(civ) or {}).get('turn')
    if isinstance(joined, int) and not isinstance(joined, bool) \
            and int(turn) < joined:
        return f'{civ} was seated at turn {joined}'
    return ''


def replay_problem(state, civ: str, turn: int) -> str:
    """Why `civ` may not replay `turn`, or ''.

    The replay opens only once the galaxy has ended, as in the original. It
    serves only a civ's own view (`kept_view`), never the turn itself, of a
    turn up to the current one. A civ that joined is served nothing before the
    turn it was seated, so a later holder of a name never reads an earlier
    holder's turns.
    """
    state = state or {}
    if not civ or civ not in (state.get('civs') or ()):
        return 'the replay is served only to a civ on the roster'
    if state.get(STATUS_KEY) != CLOSED:
        return 'the replay opens once the galaxy has ended'
    turn = int(turn)
    if turn < 1 or turn > int(state.get('turn') or 0):
        return f'turn {turn} has not been played; the current turn is ' \
               f'{state.get("turn")}'
    return before_seat(state, civ, turn)


def _error_of(exc) -> str:
    """The `error` of a refusal's JSON body, or ''."""
    try:
        return str(json.loads(exc.read(MAX_ERROR_BYTES)).get('error') or '')
    except (OSError, ValueError, AttributeError):
        return ''


def replay_view(store, state, civ: str, turn: int) -> bytes:
    """`civ`'s own view of `turn` for the replay. Raises `NotServed` with
    `replay_problem`'s reason, or when the view was not kept."""
    problem = replay_problem(state, civ, turn)
    if problem:
        raise NotServed(problem)
    blob = store.kept_view(civ, turn)
    if blob is None:
        raise NotServed(f'turn {turn} is not kept for {civ}')
    return blob


def reclaimed_of(state, civ: str = None):
    """Seats taken back, or one of them, or None when that seat was not.

    Keyed by civ name, holding `{turn, missed, at}`. A caller asking about one
    name gets only that record, so it cannot enumerate other players.
    """
    taken = (state or {}).get(RECLAIMED_KEY) or {}
    if not isinstance(taken, dict):
        return None if civ else {}
    return taken.get(civ) if civ else dict(taken)


def blocks_of(state) -> dict:
    """`{civ: set of sender civs}` for every civ that blocks someone.

    Anything malformed blocks nothing, so a bad field can only let a message
    through, never stop a turn.
    """
    raw = (state or {}).get(BLOCKS_KEY) or {}
    if not isinstance(raw, dict):
        return {}
    out = {}
    for civ, senders in raw.items():
        if isinstance(senders, (list, tuple)):
            got = {s for s in senders if isinstance(s, str) and s != civ}
            if got:
                out[civ] = got
    return out


def muted_of(state, turn: int) -> set:
    """The civs muted for messages sent in `turn`."""
    raw = (state or {}).get(MUTED_KEY) or {}
    if not isinstance(raw, dict):
        return set()
    return {civ for civ, last in raw.items()
            if isinstance(last, int) and not isinstance(last, bool)
            and turn <= last}


def held_civs(state, turn: int) -> list:
    """The civs whose submissions an admin holds out of `turn`."""
    held = (state or {}).get(HELD_KEY) or {}
    return list(held.get(str(int(turn))) or [])


def message_blocks(state, turn: int) -> dict:
    """`blocks_of` with every muted civ blocked by every other civ, for the
    merge that closes `turn`."""
    out = blocks_of(state)
    muted = muted_of(state, turn)
    if muted:
        for civ in (state or {}).get('civs') or []:
            got = out.get(civ, set()) | (muted - {civ})
            if got:
                out[civ] = got
    return out


def muted_without(state, civ: str) -> dict:
    """The `MUTED_KEY` field with `civ`'s mute ended, for a seat taken back."""
    raw = (state or {}).get(MUTED_KEY) or {}
    if not isinstance(raw, dict):
        return {}
    return {c: (0 if c == civ else last) for c, last in raw.items()}


def blocks_without(state, civ: str) -> dict:
    """The `BLOCKS_KEY` field with `civ` gone from it, both as a blocker and
    as a sender, for a seat that is taken back.

    A blocker's entry becomes an empty list rather than going, since a
    Firestore merge write cannot drop a key.
    """
    raw = (state or {}).get(BLOCKS_KEY) or {}
    if not isinstance(raw, dict):
        return {}
    out = {}
    for blocker, senders in raw.items():
        keep = [] if blocker == civ else [
            s for s in (senders if isinstance(senders, (list, tuple)) else [])
            if s != civ]
        out[blocker] = keep
    return out


# A join is a request the launcher lodges; the worker (`server/joins.py`)
# applies it at the next turn boundary. The request shape is defined here so
# all three stores read the same request.

# Directory-store folders for requests and answers. `release/launcher.py` holds
# its own `JOIN_DIR`; the two must agree.
JOIN_DIR = 'joins'
JOIN_DONE_DIR = 'done'

# The longest request key, so a key is always a valid file name or document id.
MAX_JOIN_KEY = 200


def join_key(req) -> str:
    """What one request is filed under: the uid, or the name when there is none.

    All three stores and the relay use this to decide which request a second
    Join replaces.
    """
    uid = req.get('uid') if isinstance(req, dict) else None
    key = uid if isinstance(uid, str) and uid.strip() else (
        req.get('name') if isinstance(req, dict) else None)
    return str(key or '').strip()


def join_problem(rec) -> str:
    """Why this is not a join request, or ''.

    Stores set an invalid request aside without raising, so one cannot stop a
    turn. All three stores use this rule.
    """
    if not isinstance(rec, dict):
        return 'the record does not hold a join request'
    name = rec.get('name')
    if not isinstance(name, str) or not name.strip():
        return 'the request names no player'
    key = join_key(rec)
    if not key:
        return 'the request has nothing to file it under'
    if len(key) > MAX_JOIN_KEY:
        return (f'the request is filed under more than {MAX_JOIN_KEY} '
                f'characters')
    if any(c in key for c in '/\\\0') or key in ('.', '..'):
        # A key must be usable as a file name in a directory store, so a
        # galaxy can be copied between store kinds.
        return 'the request is filed under a name that cannot be a file'
    return ''


def join_record(req) -> dict:
    """A request as it is stored: what the launcher wrote and nothing else.

    Drops `key` and `path`, which stores add when reading a request back.
    """
    return {k: v for k, v in dict(req).items() if k not in ('key', 'path')}


def join_order(rec):
    """The sort a waiting list is in: when the player asked, then their key.

    Oldest first, ties broken by key, so every store gives the same order.
    """
    at = rec.get('requested_at')
    ok = isinstance(at, (int, float)) and not isinstance(at, bool)
    return (at if ok else 0.0, str(rec.get('key') or ''))


def skipped(log, what, why: str) -> None:
    """Log that something in `joins/` was not a request and was left alone."""
    if log:
        log(f'  joins: ignoring {what}, {why}')


# A scan the client sends online (`DOSC`), answered by the referee. One record
# per scan under a random id. The referee answers or refuses an asked scan.
# The launcher marks an answered scan delivered once the client holds the
# answer, or cancels a scan it gives up on. Only a delivered scan is charged.
SCAN_DIR = 'scans'
SCAN_ASKED = 'asked'
SCAN_ANSWERED = 'answered'
SCAN_REFUSED = 'refused'
SCAN_DELIVERED = 'delivered'
SCAN_CANCELLED = 'cancelled'
SCAN_TYPES = 8                  # ids 0 to 7, the factory 0x0054E030's
MAX_SCAN_TARGETS = 256          # far more than the scan screen selects
MAX_SCAN_ANSWER = 1024 * 1024   # a few reports, an OWPR and a KNPL
SCAN_LOCK_SECONDS = 10.0        # a lock file older than this is abandoned

# Which states each move is made from.
SCAN_MOVES = {
    SCAN_ANSWERED: (SCAN_ASKED,),
    SCAN_REFUSED: (SCAN_ASKED,),
    SCAN_DELIVERED: (SCAN_ANSWERED,),
    SCAN_CANCELLED: (SCAN_ASKED, SCAN_ANSWERED),
}
SCAN_STAMPS = {SCAN_ANSWERED: 'answered_at', SCAN_REFUSED: 'answered_at',
               SCAN_DELIVERED: 'delivered_at',
               SCAN_CANCELLED: 'cancelled_at'}


def parse_scan_request(payload: bytes):
    """(scan type, [target object id]) from a `DOSC` v0 payload: a `u32`
    count, each target's object id, then the type. Raises ValueError."""
    if not isinstance(payload, (bytes, bytearray)) or len(payload) < 8:
        raise ValueError('a scan request is at least 8 bytes')
    n = struct.unpack_from('<I', payload)[0]
    if n > MAX_SCAN_TARGETS or len(payload) != 8 + 4 * n:
        raise ValueError(f'a scan request of {len(payload)} bytes does not '
                         f'hold {n} target(s)')
    targets = list(struct.unpack_from(f'<{n}I', payload, 4))
    kind = struct.unpack_from('<I', payload, 4 + 4 * n)[0]
    if kind >= SCAN_TYPES:
        raise ValueError(f'there is no scan type {kind}')
    return kind, targets


def scan_request(kind: int, targets) -> bytes:
    """The `DOSC` v0 payload the client sends for this scan."""
    targets = list(targets)
    return (struct.pack('<I', len(targets))
            + struct.pack(f'<{len(targets)}I', *targets)
            + struct.pack('<I', kind))


def new_scan(civ: str, turn: int, kind: int, targets, now=None) -> dict:
    """An asked scan's record. Raises ValueError on a bad request."""
    problem = name_problem(civ)
    if problem:
        raise ValueError(problem)
    targets = [int(t) for t in targets]
    if not 0 <= int(kind) < SCAN_TYPES or len(targets) > MAX_SCAN_TARGETS \
            or any(not 0 <= t < 2 ** 32 for t in targets):
        raise ValueError(f'scan type {kind} on {len(targets)} target(s) '
                         f'is not a scan the client sends')
    return {'id': os.urandom(16).hex(), 'civ': civ, 'turn': int(turn),
            'type': int(kind), 'targets': targets, 'state': SCAN_ASKED,
            'asked_at': time.time() if now is None else now}


def scan_moved(rec: dict, to: str, answer: bytes = None, reason: str = None,
               now=None):
    """`rec` moved to state `to`, or None when that move is not allowed.

    Every store moves a scan through this, so a cancel and an answer that
    race end the same way in each: whichever lands first wins.
    """
    if rec is None or rec.get('state') not in SCAN_MOVES.get(to, ()):
        return None
    out = dict(rec, state=to)
    out[SCAN_STAMPS[to]] = time.time() if now is None else now
    if to == SCAN_ANSWERED:
        if not isinstance(answer, (bytes, bytearray)) or \
                len(answer) > MAX_SCAN_ANSWER:
            raise ValueError(f'an answer is bytes, at most {MAX_SCAN_ANSWER}')
        out['answer'] = bytes(answer)
    if to == SCAN_REFUSED:
        out['reason'] = str(reason or 'the referee could not run the scan')
    return out


def scan_order(rec):
    """Oldest first, ties broken by id, so every store gives the same order."""
    return (rec.get('asked_at') or 0.0, str(rec.get('id') or ''))


def scan_to_json(rec: dict) -> dict:
    """A record with its answer as base64, for a file or an HTTP body."""
    out = dict(rec)
    if isinstance(out.get('answer'), (bytes, bytearray)):
        out['answer'] = base64.b64encode(out['answer']).decode('ascii')
    return out


def scan_from_json(rec: dict) -> dict:
    """A record read from a file or an HTTP body, its answer as bytes."""
    out = dict(rec)
    if isinstance(out.get('answer'), str):
        out['answer'] = base64.b64decode(out['answer'])
    return out


def scan_id_ok(scan_id) -> bool:
    """Whether this can be a scan id: 32 lowercase hex characters."""
    return (isinstance(scan_id, str) and len(scan_id) == 32
            and all(c in '0123456789abcdef' for c in scan_id))


def _atomic_write(path: str, data: bytes) -> None:
    """Write, then replace, retrying while a reader holds the target.

    Over SMB a reader holding the file open makes `os.replace` fail with
    WinError 5. The write is idempotent, so it is retried for up to
    `WRITE_RETRY_SECONDS`.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f'{path}.{os.getpid()}.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    deadline = time.time() + WRITE_RETRY_SECONDS
    while True:
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if time.time() >= deadline:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise
            time.sleep(0.25)


class TurnStore:
    """One galaxy's turns, submissions and clock."""

    def __init__(self, root: str):
        self.root = os.path.abspath(root)

    @property
    def state_path(self) -> str:
        return os.path.join(self.root, 'state.json')

    def turn_path(self, turn: int) -> str:
        return os.path.join(self.root, 'turns', f'{turn:04d}.b64')

    def submission_dir(self, turn: int) -> str:
        return os.path.join(self.root, 'submissions', f'{turn:04d}')

    def view_path(self, civ: str, turn: int) -> str:
        return os.path.join(self.root, 'views', f'{turn:04d}', f'{civ}.b64')

    def submission_path(self, civ: str, turn: int) -> str:
        return os.path.join(self.submission_dir(turn), f'{civ}.b64')

    def archive_path(self, turn: int) -> str:
        return os.path.join(self.root, 'archive', f'{turn:04d}.json')

    def note_path(self, civ: str, turn: int) -> str:
        return os.path.join(self.root, 'notes', f'{turn:04d}', f'{civ}.txt')

    def exists(self) -> bool:
        return os.path.exists(self.state_path)

    def state(self) -> dict:
        """The galaxy's clock and roster, tolerating a writer mid-replace.

        Over SMB a replace can leave `state.json` briefly absent, so the read
        retries for up to `STATE_RETRY_SECONDS` before raising.
        """
        deadline = time.time() + STATE_RETRY_SECONDS
        while True:
            try:
                with open(self.state_path, encoding='utf-8') as f:
                    return json.load(f)
            except (FileNotFoundError, PermissionError, ValueError):
                # Windows reports opening a delete-pending file as
                # PermissionError, the usual outcome of this race. ValueError
                # is a half-written file.
                if time.time() >= deadline:
                    raise
                time.sleep(0.05)

    def _put_state(self, state: dict) -> None:
        _atomic_write(self.state_path,
                      json.dumps(state, indent=2).encode('utf-8'))

    def current(self):
        """(turn, deadline) for the turn players should be playing now."""
        s = self.state()
        return s['turn'], s['deadline']

    def seconds_left(self) -> float:
        """How long players have. Negative once the turn is overdue."""
        return self.state()['deadline'] - time.time()

    def civs(self) -> list:
        return list(self.state().get('civs', []))

    def update_state(self, fields: dict) -> dict:
        """Merge fields into the state and return what it now holds.

        Read, merge, write, without a lock: a concurrent publish can lose one
        of the two writes.
        """
        state = self.state() if self.exists() else {}
        state.update(fields)
        self._put_state(state)
        return state

    def status(self) -> str:
        return status_of(self.state())

    def is_closed(self) -> bool:
        return self.status() == CLOSED

    def closed_reason(self):
        return self.state().get(CLOSED_REASON_KEY)

    def close(self, reason: str = None) -> dict:
        """End this galaxy. Submissions stop; everything else still answers."""
        fields = {STATUS_KEY: CLOSED}
        if reason:
            fields[CLOSED_REASON_KEY] = reason
        return self.update_state(fields)

    def reopen(self) -> dict:
        """Undo a close, clearing the closed reason."""
        state = self.state()
        state[STATUS_KEY] = OPEN
        state.pop(CLOSED_REASON_KEY, None)
        self._put_state(state)
        return state

    def reclaimed(self, civ: str = None):
        return reclaimed_of(self.state(), civ)

    def start(self, blob: bytes, civs, turn_seconds: int = 3600,
              turn: int = None) -> int:
        """Publish the first turn and start the clock.

        `turn` defaults to the turn number the blob carries.
        """
        if turn is None:
            turn = turn_of(blob)
        import canonical
        _atomic_write(self.turn_path(turn), sp.encode_save(blob))
        self._put_state({
            'turn': int(turn),
            'deadline': time.time() + turn_seconds,
            'turn_seconds': int(turn_seconds),
            'civs': list(civs),
            'hash': canonical.canonical_hash(blob),
        })
        os.makedirs(self.submission_dir(turn), exist_ok=True)
        return turn

    def turn_blob(self, turn: int) -> bytes:
        return sp.load_any(self.turn_path(turn))

    def has_turn(self, turn: int) -> bool:
        return os.path.exists(self.turn_path(turn))

    def view_blob(self, civ: str, turn: int):
        """The view of a turn published under `civ`, or None."""
        if civ not in (self.state().get(VIEWS_KEY) or {}).get(str(int(turn)), ()):
            return None
        try:
            return sp.load_any(self.view_path(civ, turn))
        except FileNotFoundError:
            return None

    def served_turn(self, civ: str, turn: int) -> bytes:
        """The turn as a caller playing `civ` is served it (`served_copy`).

        Anyone who can open the folder can read every file in it; this is what
        a launcher reads, not a lock on the rest."""
        return serve(self, self.state(), civ, turn)

    def put_view(self, civ: str, turn: int, blob: bytes) -> None:
        """Write one view ahead of the `publish` that names it."""
        _atomic_write(self.view_path(civ, turn), sp.encode_save(blob))

    def publish(self, turn: int, blob: bytes, turn_seconds: int = None,
                views: dict = None) -> None:
        """The referee's move: a new turn exists, and the clock restarts.

        `views` is `{civ: blob}` for the civs served their own view. They are
        written before the turn. `VIEWS_KEY` names this turn's and the one
        before, for a launcher that asks for that turn as this one is
        published. Every view stays on disk for the replay (`kept_view`).
        """
        import canonical
        state = self.state()
        named = state.get(VIEWS_KEY) or {}
        last = str(int(turn) - 1)
        seconds = turn_seconds or state['turn_seconds']
        views = views or {}
        for civ, view in views.items():
            _atomic_write(self.view_path(civ, turn), sp.encode_save(view))
        _atomic_write(self.turn_path(turn), sp.encode_save(blob))
        prev = (state.get('deadline')
                if state.get('turn') == int(turn) - 1 else None)
        state.update(turn=int(turn), deadline=next_deadline(prev, seconds),
                     turn_seconds=int(seconds),
                     hash=canonical.canonical_hash(blob))
        state[VIEWS_KEY] = {**({last: named[last]} if last in named else {}),
                            str(int(turn)): sorted(views)}
        self._put_state(state)
        os.makedirs(self.submission_dir(turn), exist_ok=True)

    def copy_path(self, turn: int, n: int) -> str:
        return os.path.join(self.root, 'copies', f'{turn:04d}', f'{n}.b64')

    def reseat(self, turn: int, blob: bytes, views: dict = None) -> int:
        """The current turn again, holding civs an early seating added.

        The copy it replaces is kept (`earlier_copies`) and the deadline, the
        roster and the submissions stay. `views` replaces this turn's views.
        Returns the number the replaced copy is kept under.
        """
        import canonical
        state = self.state()
        if state.get('turn') != int(turn):
            raise ValueError(f'turn {turn} is not the current turn, '
                             f'{state.get("turn")}')
        copies = dict(state.get(COPIES_KEY) or {})
        n = int(copies.get(str(int(turn)), 0)) + 1
        _atomic_write(self.copy_path(turn, n),
                      sp.encode_save(self.turn_blob(turn)))
        views = views or {}
        for civ, view in views.items():
            _atomic_write(self.view_path(civ, turn), sp.encode_save(view))
        _atomic_write(self.turn_path(turn), sp.encode_save(blob))
        copies[str(int(turn))] = n
        state = self.state()
        state[COPIES_KEY] = copies
        state['hash'] = canonical.canonical_hash(blob)
        state[VIEWS_KEY] = {**(state.get(VIEWS_KEY) or {}),
                            str(int(turn)): sorted(views)}
        self._put_state(state)
        return n

    def earlier_copies(self, turn: int) -> list:
        """`[(n, blob)]`, the copies of `turn` an early seating replaced,
        oldest first."""
        count = int((self.state().get(COPIES_KEY) or {}).get(str(int(turn)), 0))
        return [(n, sp.load_any(self.copy_path(turn, n)))
                for n in range(1, count + 1)]

    def rewind(self, turn: int, views: dict, keep_orders: bool = False,
               aside: str = None) -> dict:
        """Make `turn`, already published, the current turn again.

        Everything after it moves to `REWOUND_DIR/<aside>`: later turns,
        views and copies, the archive records and notes from `turn` on, the
        submissions from `turn` on (from the next turn with `keep_orders`),
        and later scans. `views` replaces this turn's views. The clock
        restarts and the status is left as it is. Running it again finishes
        an interrupted run. Returns `{what: count}` set aside.
        """
        import canonical
        turn = int(turn)
        state = self.state()
        if not self.has_turn(turn):
            raise FileNotFoundError(f'no turn {turn} in {self.root}')
        if turn > int(state['turn']):
            raise ValueError(f'turn {turn} is after the current turn, '
                             f'{state["turn"]}')
        aside = aside or time.strftime('%Y%m%d-%H%M%S')
        dest = os.path.join(self.root, REWOUND_DIR, aside)
        for civ, view in views.items():
            _atomic_write(self.view_path(civ, turn), sp.encode_save(view))
        state.update(turn=turn,
                     deadline=time.time() + int(state['turn_seconds']),
                     hash=canonical.canonical_hash(self.turn_blob(turn)))
        state[VIEWS_KEY] = {str(turn): sorted(views)}
        state[COPIES_KEY] = {k: v for k, v in
                             (state.get(COPIES_KEY) or {}).items()
                             if int(k) <= turn}
        if int((state.get(END_NOTICE_KEY) or {}).get('turn') or 0) > turn:
            state.pop(END_NOTICE_KEY)
        self._put_state(state)
        orders = turn + 1 if keep_orders else turn
        moved = {}
        for sub, first in (('turns', turn + 1), ('views', turn + 1),
                           ('copies', turn + 1), ('archive', turn),
                           ('notes', turn), ('submissions', orders)):
            where = os.path.join(self.root, sub)
            if not os.path.isdir(where):
                continue
            for entry in sorted(os.listdir(where)):
                src = os.path.join(where, entry)
                if (entry[:4].isdigit() and int(entry[:4]) >= first
                        and not (os.path.isdir(src) and not os.listdir(src))):
                    os.renames(src, os.path.join(dest, sub, entry))
                    moved[sub] = moved.get(sub, 0) + 1
        for rec in self._scans():
            if int(rec.get('turn', 0)) > turn:
                os.renames(self.scan_path(rec['id']),
                           os.path.join(dest, SCAN_DIR, f'{rec["id"]}.json'))
                moved['scans'] = moved.get('scans', 0) + 1
        os.makedirs(self.submission_dir(turn), exist_ok=True)
        return moved

    def kept_view(self, civ: str, turn: int):
        """`civ`'s own view of any published turn, or None (`replay_problem`)."""
        try:
            return sp.load_any(self.view_path(civ, turn))
        except FileNotFoundError:
            return None

    def replay_view(self, civ: str, turn: int) -> bytes:
        """`civ`'s own view of `turn` for the replay (`replay_view`)."""
        return replay_view(self, self.state(), civ, turn)

    def submit(self, civ: str, turn: int, blob: bytes) -> str:
        """Hand a player's state back. A later submission replaces an earlier
        one. Raises `GalaxyClosed` on a closed galaxy.
        """
        if self.is_closed():
            raise GalaxyClosed(f'this galaxy is closed and is not taking '
                               f'submissions ({self.root})')
        path = self.submission_path(civ, turn)
        _atomic_write(path, sp.encode_save(blob))
        return path

    def has_submitted(self, civ: str, turn: int) -> bool:
        return os.path.exists(self.submission_path(civ, turn))

    def submission(self, civ: str, turn: int):
        """What one civ handed back for this turn, or None when they have not.

        Only a missing file answers None. A present but unreadable file raises,
        so a caller cannot mistake it for no submission and overwrite it.
        """
        try:
            return load_capped(self.submission_path(civ, turn))
        except FileNotFoundError:
            return None

    def submitted_civs(self, turn: int) -> list:
        """Who has handed something back, by name and without the blobs."""
        d = self.submission_dir(turn)
        if not os.path.isdir(d):
            return []
        return sorted(n[:-4] for n in os.listdir(d) if n.endswith('.b64'))

    def submissions(self, turn: int) -> dict:
        """{civ: blob} for everyone who handed something back for this turn.
        The referee's view at the turn boundary."""
        out = {}
        d = self.submission_dir(turn)
        if not os.path.isdir(d):
            return out
        for name in sorted(os.listdir(d)):
            if not name.endswith('.b64'):
                continue
            out[name[:-4]] = load_capped(os.path.join(d, name))
        return out

    def archive(self, turn: int, record: dict) -> None:
        _atomic_write(self.archive_path(turn),
                      json.dumps(record, indent=2).encode('utf-8'))

    def archive_record(self, turn: int):
        """What the referee recorded for a turn, or None."""
        path = self.archive_path(turn)
        if not os.path.exists(path):
            return None
        with open(path, encoding='utf-8') as f:
            return json.load(f)

    def put_note(self, civ: str, turn: int, lines) -> None:
        """Leave one player the referee's reasons for refusing part of a turn.
        """
        _atomic_write(self.note_path(civ, turn),
                      '\n'.join(lines).encode('utf-8'))

    def note(self, civ: str, turn: int) -> list:
        """Those reasons, or [] when the turn was taken whole."""
        try:
            with open(self.note_path(civ, turn), encoding='utf-8') as f:
                return [line for line in f.read().split('\n') if line]
        except (FileNotFoundError, PermissionError, UnicodeDecodeError):
            return []

    def join_dir(self) -> str:
        return os.path.join(self.root, JOIN_DIR)

    def join_path(self, key: str) -> str:
        return os.path.join(self.join_dir(), f'{key}.json')

    def join_answer_path(self, key: str) -> str:
        return os.path.join(self.join_dir(), JOIN_DONE_DIR, f'{key}.json')

    def request_join(self, req: dict) -> str:
        """Lodge a join request, and say where it landed.

        Filed under `join_key`, so lodging twice replaces.
        """
        problem = join_problem(req)
        if problem:
            raise ValueError(problem)
        path = self.join_path(join_key(req))
        _atomic_write(path,
                      json.dumps(join_record(req), indent=2).encode('utf-8'))
        return path

    def join_requests(self, log=None) -> list:
        """Every request waiting on this galaxy, oldest first.

        A file in `joins/` that is not a request is reported to `log` and set
        aside, never raised.
        """
        where = self.join_dir()
        if not os.path.isdir(where):
            return []
        out = []
        for entry in sorted(os.listdir(where)):
            if not entry.endswith('.json'):
                continue
            path = os.path.join(where, entry)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, encoding='utf-8') as f:
                    rec = json.load(f)
            except (OSError, ValueError) as exc:
                skipped(log, entry, f'{type(exc).__name__}: {exc}')
                continue
            problem = join_problem(rec)
            if problem:
                skipped(log, entry, problem)
                continue
            rec = join_record(rec)
            rec['key'] = entry[:-len('.json')]
            out.append(rec)
        return sorted(out, key=join_order)

    def join_count(self) -> int:
        """How many requests are waiting, naming nobody."""
        return len(self.join_requests())

    def join_request(self, key: str):
        """The one request filed under this key, or None while there is none."""
        path = self.join_path(key)
        try:
            with open(path, encoding='utf-8') as f:
                rec = json.load(f)
        except (FileNotFoundError, PermissionError, ValueError):
            return None
        if join_problem(rec):
            return None
        rec = join_record(rec)
        rec['key'] = key
        return rec

    def answer_join(self, key: str, answer: dict) -> None:
        """Consume one request and record what was decided about it.

        The answer is written to `joins/done/` before the request is removed,
        so an interrupted worker never loses an answer.
        """
        _atomic_write(self.join_answer_path(key),
                      json.dumps(dict(answer), indent=2).encode('utf-8'))
        try:
            os.remove(self.join_path(key))
        except FileNotFoundError:
            pass

    def join_answer(self, key: str):
        """What was decided about one request, or None while it is waiting.
        Keyed, so a player cannot list other players' requests."""
        try:
            with open(self.join_answer_path(key), encoding='utf-8') as f:
                return json.load(f)
        except (FileNotFoundError, PermissionError, ValueError):
            return None

    # Scans. The worker and `turn_server.py` both move them, so each move is
    # made under a lock file.
    def scan_dir(self) -> str:
        return os.path.join(self.root, SCAN_DIR)

    def scan_path(self, scan_id: str) -> str:
        if not scan_id_ok(scan_id):
            raise ValueError(f'{scan_id!r} is not a scan id')
        return os.path.join(self.scan_dir(), f'{scan_id}.json')

    def _scan_lock(self):
        path = os.path.join(self.scan_dir(), '.lock')
        os.makedirs(self.scan_dir(), exist_ok=True)
        deadline = time.time() + WRITE_RETRY_SECONDS
        while True:
            try:
                os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return path
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(path) > SCAN_LOCK_SECONDS:
                        os.remove(path)
                        continue
                except OSError:
                    continue
                if time.time() >= deadline:
                    raise TimeoutError('the scan lock is held')
                time.sleep(0.05)

    def _read_scan(self, path: str):
        try:
            with open(path, encoding='utf-8') as f:
                return scan_from_json(json.load(f))
        except (FileNotFoundError, PermissionError, ValueError):
            return None

    def _write_scan(self, rec: dict) -> None:
        _atomic_write(self.scan_path(rec['id']),
                      json.dumps(scan_to_json(rec)).encode('utf-8'))

    def ask_scan(self, civ: str, turn: int, kind: int, targets) -> str:
        """File an asked scan. Returns its id."""
        rec = new_scan(civ, turn, kind, targets)
        self._write_scan(rec)
        return rec['id']

    def scan(self, scan_id: str):
        """One scan's record, or None while there is none."""
        return self._read_scan(self.scan_path(scan_id))

    def _scans(self) -> list:
        where = self.scan_dir()
        if not os.path.isdir(where):
            return []
        out = []
        for entry in os.listdir(where):
            if entry.endswith('.json') and scan_id_ok(entry[:-5]):
                rec = self._read_scan(os.path.join(where, entry))
                if rec is not None:
                    out.append(rec)
        return sorted(out, key=scan_order)

    def scans_waiting(self) -> list:
        """Every asked scan, oldest first."""
        return [r for r in self._scans() if r.get('state') == SCAN_ASKED]

    def delivered_scans(self, turn: int, civ: str = None) -> list:
        """The scans delivered on this turn, oldest first."""
        return [r for r in self._scans()
                if r.get('state') == SCAN_DELIVERED and r.get('turn') == turn
                and (civ is None or r.get('civ') == civ)]

    def move_scan(self, scan_id: str, to: str, answer: bytes = None,
                  reason: str = None):
        """Move a scan to state `to`. Returns the record as it now stands,
        moved or not, or None when there is no such scan."""
        lock = self._scan_lock()
        try:
            rec = self.scan(scan_id)
            moved = scan_moved(rec, to, answer=answer, reason=reason)
            if moved is None:
                return rec
            self._write_scan(moved)
            return moved
        finally:
            try:
                os.remove(lock)
            except OSError:
                pass

    def prune_scans(self, before: int) -> int:
        """Drop the scans of turns before `before`. Returns how many."""
        gone = 0
        for rec in self._scans():
            if rec.get('turn', before) < before:
                try:
                    os.remove(self.scan_path(rec['id']))
                    gone += 1
                except OSError:
                    pass
        return gone


def _same_host(a: str, b: str) -> bool:
    pa, pb = urllib.parse.urlparse(a), urllib.parse.urlparse(b)
    return (pa.scheme, pa.netloc) == (pb.scheme, pb.netloc)


# Hosts other than the store's own that a ticket or redirect may name, https
# only. Anything else is refused.
TRUSTED_BLOB_HOSTS = ('storage.googleapis.com',)


class UntrustedURL(Exception):
    """A ticket or redirect named a host this store does not talk to."""


def _allowed_url(url: str, base: str) -> bool:
    """Whether this store, based at `base`, may send a request to `url`."""
    if _same_host(url, base):
        return True
    p = urllib.parse.urlparse(url)
    return p.scheme == 'https' and (p.hostname or '') in TRUSTED_BLOB_HOSTS


def _drop_auth_on_redirect(base: str = None):
    """A redirect handler that does not carry the caller's token off-site.

    The `Authorization` header is dropped when a redirect leaves the original
    host: Cloud Storage answers 401 to a signed URL that also carries a bearer
    token. With `base`, a redirect to a host `_allowed_url` refuses raises
    `UntrustedURL`.
    """
    import urllib.request

    class Handler(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if base is not None and not _allowed_url(newurl, base):
                raise UntrustedURL(f'refused a redirect to {newurl}')
            new = super().redirect_request(req, fp, code, msg, headers, newurl)
            if new is not None and not _same_host(req.full_url, newurl):
                new.headers = {k: v for k, v in new.headers.items()
                               if k.lower() != 'authorization'}
            if new is not None:
                # Where the request went last, for `outage_of`.
                first = getattr(req, 'cs_first', req)
                new.cs_first = first
                first.cs_last_url = newurl
            return new

    return Handler


# What a failed store call was, in terms a player can act on. `outage_of`
# answers one of these, or None for a refusal or anything else.
OUTAGE_NETWORK = 'network'      # this machine reaches nothing
OUTAGE_SERVICE = 'service'      # the galaxy's server does not answer
OUTAGE_STORAGE = 'storage'      # the file storage a turn is fetched from

# Socket errors that mean this machine's own network is down: ENETDOWN,
# ENETUNREACH, EHOSTUNREACH, and the same as Windows numbers them.
NETWORK_ERRNOS = {100, 101, 113, 10050, 10051, 10065}


def outage_of(exc):
    """OUTAGE_NETWORK, OUTAGE_SERVICE or OUTAGE_STORAGE for a failed store
    call, or None when it is not an outage.

    A failed name lookup, a timeout and an unreachable network are this
    machine's network. A refused or dropped connection and an HTTP 5xx, 408 or
    429 are the far end: Storage when the request had been sent on to a
    `TRUSTED_BLOB_HOSTS` host (`HttpTurnStore` records it as `cs_host`), the
    galaxy's server otherwise. Any other HTTP status is a refusal.
    """
    import socket
    import urllib.error
    far = (OUTAGE_STORAGE if getattr(exc, 'cs_host', None) in TRUSTED_BLOB_HOSTS
           else OUTAGE_SERVICE)
    if isinstance(exc, urllib.error.HTTPError):
        code = exc.code
        return far if code >= 500 or code in (408, 429) else None
    reason = getattr(exc, 'reason', exc)
    if isinstance(reason, socket.gaierror) or isinstance(reason, TimeoutError):
        return OUTAGE_NETWORK
    if not isinstance(reason, OSError):
        return None
    if (getattr(reason, 'winerror', None) in NETWORK_ERRNOS
            or getattr(reason, 'errno', None) in NETWORK_ERRNOS):
        return OUTAGE_NETWORK
    if isinstance(reason, ConnectionError):
        return far
    return None


class HttpTurnStore:
    """The same interface, over `turn_server.py` or the relay function.

    Blobs cross this interface as raw decompressed bytes. `_blob` decodes
    either wire form (raw or base64) by the rule `save_parser.load_any` uses.

    `token` is a zero-argument callable returning a Firebase ID token, or None
    for no identity, called per request so the holder can refresh it.

    One `/state` answer serves every state accessor asked within
    `state_seconds`. Any write by this store discards it, so a caller sees its
    own writes at once; writes from elsewhere are seen at most `state_seconds`
    late.
    """

    def __init__(self, base: str, timeout: float = 30.0, token=None,
                 state_seconds: float = None):
        self.base = base.rstrip('/')
        self.timeout = timeout
        self.token = token
        self._opener = None
        self.state_seconds = (STATE_SECONDS if state_seconds is None
                              else float(state_seconds))
        # (monotonic time it arrived, the raw body or None for a 404), and a
        # count of writes so an answer fetched across one is not kept.
        self._held = None
        self._writes = 0
        self._held_lock = threading.Lock()
        # (civ, turn) -> (tag, blob) for the submission this store last sent
        # or was sent, so asking for it again can be answered 304 without a
        # body. See `submission`.
        self._known = {}

    def _url(self, path: str) -> str:
        """A ticket may name an absolute URL or a path back on this service.

        An absolute URL must be this service or a trusted blob host over https
        (`_allowed_url`); anything else raises `UntrustedURL`.
        """
        if path.startswith('http://') or path.startswith('https://'):
            if not _allowed_url(path, self.base):
                raise UntrustedURL(f'refused a ticket for {path}')
            return path
        return self.base + path

    def _headers(self, url: str) -> dict:
        """The Authorization header, sent only to this store's own host."""
        if self.token is None or not _same_host(url, self.base):
            return {}
        tok = self.token()
        return {'Authorization': f'Bearer {tok}'} if tok else {}

    def _open(self, req):
        import urllib.error
        try:
            return self._open_once(req)
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and self._renewed(req):
                return self._open_once(req)
            raise

    def _open_once(self, req):
        import urllib.request
        if self._opener is None:
            self._opener = urllib.request.build_opener(
                _drop_auth_on_redirect(self.base))
        try:
            return self._opener.open(req, timeout=self.timeout)
        except OSError as exc:
            # The host the request was at when it failed, for `outage_of`.
            url = getattr(req, 'cs_last_url', None) or req.full_url
            exc.cs_host = urllib.parse.urlparse(url).hostname
            raise

    def _renewed(self, req) -> bool:
        """Whether `req` now carries a fresh token, after a 401.

        A held token is renewed by its expiry on this machine's clock, so one
        the relay calls expired (a clock set wrong, a token revoked) is renewed
        here, once. Only a token whose identity has `renew` can be.
        """
        renew = getattr(getattr(self.token, '__self__', None), 'renew', None)
        if renew is None or not _same_host(req.full_url, self.base):
            return False
        try:
            tok = renew()
        except Exception:                                   # noqa: BLE001
            return False
        if not tok:
            return False
        req.add_header('Authorization', f'Bearer {tok}')
        return True

    def _get(self, path, want_json=True, headers=None, answer=None):
        """One GET, None for a 404.

        `answer`, when given, is a dict that receives the response's `status`
        and `etag`, which is how `submission` tells a 304 from a body.
        """
        import urllib.error
        import urllib.request
        url = self._url(path)
        req = urllib.request.Request(url, method='GET')
        for k, v in dict(headers or {}, **self._headers(url)).items():
            req.add_header(k, v)
        try:
            with self._open(req) as r:
                body = read_capped(r)
                if answer is not None:
                    answer['status'] = r.status
                    answer['etag'] = r.headers.get('ETag')
        except urllib.error.HTTPError as exc:
            if exc.code == 304 and answer is not None:
                answer['status'] = 304
                answer['etag'] = exc.headers.get('ETag')
                return None
            if exc.code == 404:
                return None
            raise
        return json.loads(body) if want_json else body

    def get_json(self, path):
        """One JSON route on this service, or None when it answers 404.
        Public so a galaxy directory can share this store's identity."""
        return self._get(path)

    def _blob(self, path, limit: int = None):
        """A blob route's bytes, in whichever form the far end serves them.

        None for a 404. `limit` caps decompression, `MAX_DECODED_BYTES` when
        not given.
        """
        return self._decode_blob(self._get(path, want_json=False), limit)

    @staticmethod
    def _decode_blob(data, limit: int = None):
        """`_blob`'s decoding half, for a caller that made the request itself.
        """
        if data is None or data[:4] in sp.KNOWN_TAGS:
            if limit is not None and data is not None and len(data) > limit:
                raise SubmissionTooLarge(
                    f'this submission is over the {limit:,} byte limit')
            return data
        if limit is not None:
            return decode_capped(data.strip(), limit)
        try:
            return decode_capped(data.strip(), MAX_DECODED_BYTES)
        except SubmissionTooLarge:
            raise AnswerTooLarge(
                f'the turn was over {MAX_DECODED_BYTES // (1024 * 1024)} MB '
                f'unpacked, so it was not read') from None

    def _send(self, path, body=b'', method='POST', headers=None,
              want_json=True):
        import urllib.request
        url = self._url(path)
        req = urllib.request.Request(url, data=body, method=method)
        sent = dict(headers or {})
        sent.setdefault('Content-Type', 'application/octet-stream')
        sent.update(self._headers(url))
        for k, v in sent.items():
            req.add_header(k, v)
        # The held state is dropped even on failure, since the write may have
        # landed.
        try:
            with self._open(req) as r:
                out = read_capped(r)
        finally:
            self._forget_state()
        return json.loads(out) if want_json and out else out

    def _post(self, path, body=b'', want_json=True):
        return self._send(path, body, 'POST', want_json=want_json)

    def _forget_state(self):
        with self._held_lock:
            self._held = None
            self._writes += 1

    def _state_body(self):
        """The `/state` body, or None for a 404, fetched at most once a window.

        Raw bytes are kept so each caller parses its own copy. An answer whose
        request overlapped a write is returned but not kept.
        """
        now = time.monotonic()
        with self._held_lock:
            held, writes = self._held, self._writes
        if held is not None and now - held[0] < self.state_seconds:
            return held[1]
        body = self._get('/state', want_json=False)
        if self.state_seconds > 0:
            with self._held_lock:
                if self._writes == writes:
                    self._held = (time.monotonic(), body)
        return body

    def exists(self) -> bool:
        return self._state_body() is not None

    def state(self) -> dict:
        body = self._state_body()
        if body is None:
            raise FileNotFoundError(f'no galaxy at {self.base}')
        return json.loads(body)

    def current(self):
        s = self.state()
        return s['turn'], s['deadline']

    def seconds_left(self) -> float:
        return self.state()['deadline'] - time.time()

    def civs(self) -> list:
        return list(self.state().get('civs', []))

    def update_state(self, fields: dict) -> dict:
        """Refused: state writes are the operator's, made on the store itself.
        Neither `turn_server.py` nor the relay offers a route for them."""
        raise NotImplementedError(
            'a galaxy is closed where it lives, not over the player interface')

    def status(self) -> str:
        return status_of(self.state())

    def is_closed(self) -> bool:
        return self.status() == CLOSED

    def closed_reason(self):
        return self.state().get(CLOSED_REASON_KEY)

    def close(self, reason: str = None) -> dict:
        return self.update_state({STATUS_KEY: CLOSED})

    def reopen(self) -> dict:
        return self.update_state({STATUS_KEY: OPEN})

    def reclaimed(self, civ: str = None):
        return reclaimed_of(self.state(), civ)

    def start(self, blob: bytes, civs, turn_seconds: int = 3600,
              turn: int = None) -> int:
        q = '&'.join([f'seconds={int(turn_seconds)}'] +
                     [f'civ={urllib.parse.quote(c)}' for c in civs])
        return self._post(f'/start?{q}', blob)['turn']

    def turn_blob(self, turn: int) -> bytes:
        """The turn itself. `whole` asks `turn_server` for the referee's copy;
        the relay drops the query and answers with the caller's view."""
        blob = self._blob(f'/turn/{turn}?whole=1')
        if blob is None:
            raise FileNotFoundError(f'no turn {turn} at {self.base}')
        return blob

    def has_turn(self, turn: int) -> bool:
        return self._get(f'/turn/{turn}?whole=1', want_json=False) is not None

    def served_turn(self, civ: str, turn: int) -> bytes:
        """The turn as a caller playing `civ` is served it. `turn_server` takes
        the civ from the query; the relay from the caller's sign-in."""
        import urllib.error
        q = f'?civ={urllib.parse.quote(civ)}' if civ else ''
        try:
            blob = self._blob(f'/turn/{turn}{q}')
        except urllib.error.HTTPError as exc:
            if exc.code == 403:
                raise NotServed(f'turn {turn} is not served to {civ} at '
                                f'{self.base}') from exc
            raise
        if blob is None:
            raise FileNotFoundError(f'no turn {turn} at {self.base}')
        return blob

    def replay_view(self, civ: str, turn: int) -> bytes:
        """`civ`'s own view of `turn` for the replay (`replay_view`).
        `turn_server` takes the civ from the query; the relay from the
        caller's seat. Raises `NotServed` with the far end's reason."""
        import urllib.error
        q = f'?civ={urllib.parse.quote(civ)}' if civ else ''
        try:
            blob = self._blob(f'/replay/{int(turn)}{q}')
        except urllib.error.HTTPError as exc:
            if exc.code == 403:
                raise NotServed(_error_of(exc) or f'turn {turn} is not '
                                f'served to {civ} for the replay') from exc
            raise
        if blob is None:
            raise NotServed(f'turn {turn} is not kept for {civ}')
        return blob

    def publish(self, turn: int, blob: bytes, turn_seconds: int = None,
                views: dict = None) -> None:
        """Each view is sent first, then the turn naming them."""
        views = views or {}
        for civ, view in views.items():
            self._post(f'/view/{turn}/{urllib.parse.quote(civ)}', view,
                       want_json=False)
        q = ([f'seconds={int(turn_seconds)}'] if turn_seconds else []) + \
            [f'view={urllib.parse.quote(c)}' for c in sorted(views)]
        self._post(f'/turn/{turn}' + (f'?{"&".join(q)}' if q else ''), blob)

    def submit(self, civ: str, turn: int, blob: bytes) -> str:
        """Hand a player's state back, by whichever route the far end offers.

        `/upload/...` returns a ticket naming the URL, method, encoding and an
        optional commit route. A 404 means no ticket route, and the bytes are
        posted directly. A 403 raises. A closed galaxy raises `GalaxyClosed`
        here, as in the other stores.
        """
        if self.is_closed():
            raise GalaxyClosed(f'this galaxy is closed and is not taking '
                               f'submissions ({self.base})')
        path = f'/submission/{turn}/{urllib.parse.quote(civ)}'
        self._known.pop((civ, turn), None)
        ticket = self._get(f'/upload{path}')
        if ticket is None:
            self._post(path, blob)
        else:
            body = (sp.encode_save(blob) if ticket.get('encoding') == 'b64'
                    else blob)
            self._send(ticket['url'], body,
                       method=ticket.get('method', 'PUT'),
                       headers=ticket.get('headers'), want_json=False)
            if ticket.get('commit'):
                self._post(ticket['commit'], b'')
        self._known[(civ, turn)] = (submission_tag(blob), blob)
        return f'{self.base}/submission/{turn}/{civ}'

    def has_submitted(self, civ: str, turn: int) -> bool:
        return civ in self.submitted_civs(turn)

    def submitted_civs(self, turn: int) -> list:
        """The names, from `/submissions/<n>`."""
        return sorted(self._get(f'/submissions/{turn}') or [])

    def submission(self, civ: str, turn: int):
        """One civ's submission, or None when there is not one.

        A submission this store already holds is requested with
        `If-None-Match` and its tag; a 304 returns the held bytes. A service
        that ignores the header sends the body.
        """
        path = f'/submission/{turn}/{urllib.parse.quote(civ)}'
        known = self._known.get((civ, turn))
        headers = {'If-None-Match': f'"{known[0]}"'} if known else None
        answer = {}
        data = self._get(path, want_json=False, headers=headers,
                         answer=answer)
        if answer.get('status') == 304 and known:
            return known[1]
        if data is None:
            self._known.pop((civ, turn), None)
            return None
        blob = self._decode_blob(data, limit=MAX_DECODED_BYTES)
        tag = (answer.get('etag') or '').strip('"')
        if tag and tag == submission_tag(blob):
            self._known[(civ, turn)] = (tag, blob)
        return blob

    def submissions(self, turn: int) -> dict:
        out = {}
        for civ in self.submitted_civs(turn):
            blob = self.submission(civ, turn)
            if blob is not None:
                out[civ] = blob
        return out

    def archive(self, turn: int, record: dict) -> None:
        self._post(f'/archive/{turn}',
                   json.dumps(record).encode('utf-8'), want_json=False)

    def archive_record(self, turn: int):
        return self._get(f'/archive/{turn}')

    def put_note(self, civ: str, turn: int, lines) -> None:
        self._post(f'/note/{turn}/{urllib.parse.quote(civ)}',
                   '\n'.join(lines).encode('utf-8'), want_json=False)

    def note(self, civ: str, turn: int) -> list:
        body = self._get(f'/note/{turn}/{urllib.parse.quote(civ)}',
                         want_json=False)
        if not body:
            return []
        return [line for line in body.decode('utf-8').split('\n') if line]

    def request_join(self, req: dict) -> str:
        """Lodge a join request through whichever service is answering.

        The only write a caller with no seat may make. `turn_server.py` accepts
        it from anyone who can reach the port; the relay verifies a Firebase ID
        token and overwrites the uid with the token's.
        """
        problem = join_problem(req)
        if problem:
            raise ValueError(problem)
        out = self._post('/join',
                         json.dumps(join_record(req)).encode('utf-8'))
        return (out or {}).get('where') or f'{self.base}/join'

    def join_requests(self, log=None) -> list:
        """Every request waiting on this galaxy, oldest first.

        `log` is unused; the service reports bad requests itself. Sorted here
        so the order matches the other stores.
        """
        rows = [r for r in (self._get('/joins') or []) if isinstance(r, dict)]
        return sorted((r for r in rows if not join_problem(r)),
                      key=join_order)

    def join_request(self, key: str):
        """The one request filed under this key, or None while there is none."""
        return self._get(f'/join/{urllib.parse.quote(key, safe="")}')

    def answer_join(self, key: str, answer: dict) -> None:
        self._post(f'/join/{urllib.parse.quote(key, safe="")}',
                   json.dumps(dict(answer)).encode('utf-8'), want_json=False)

    def join_answer(self, key: str):
        """What was decided about one request, or None while it is waiting."""
        return self._get(
            f'/join/{urllib.parse.quote(key, safe="")}/answer')

    # Scans, as a player asks them. Only the worker answers one, on its own
    # store, so these are the player's moves alone.
    def ask_scan(self, civ: str, turn: int, kind: int, targets) -> str:
        """File an asked scan as the request the client sent. Returns its id."""
        new_scan(civ, turn, kind, targets)
        out = self._post(f'/scan/{int(turn)}/{urllib.parse.quote(civ)}',
                         scan_request(kind, targets))
        scan_id = (out or {}).get('id')
        if not scan_id_ok(scan_id):
            raise ValueError(f'the service filed the scan as {scan_id!r}')
        return scan_id

    def scan(self, scan_id: str):
        """One scan's record, or None while there is none."""
        if not scan_id_ok(scan_id):
            raise ValueError(f'{scan_id!r} is not a scan id')
        rec = self._get(f'/scan/{scan_id}')
        return None if rec is None else scan_from_json(rec)

    def move_scan(self, scan_id: str, to: str, answer: bytes = None,
                  reason: str = None):
        """Mark a scan delivered or cancelled. Returns the record as it now
        stands, moved or not."""
        if to not in (SCAN_DELIVERED, SCAN_CANCELLED):
            raise ValueError(f'a player does not move a scan to {to!r}')
        if not scan_id_ok(scan_id):
            raise ValueError(f'{scan_id!r} is not a scan id')
        rec = self._post(f'/scan/{scan_id}/{to}')
        return None if not rec else scan_from_json(rec)

    # Coats of arms, which only the relay keeps. A `turn_server.py` answers
    # 404, which reads as none uploaded.
    def list_arms(self) -> list:
        """This sign-in's coat-of-arms ids that were not refused."""
        got = self._get('/arms')
        return [int(i) for i in (got or {}).get('ids') or []]

    def arms_png(self, arms_id: int):
        """One coat of arms as PNG bytes, or None until it is approved."""
        return self._get(f'/arms/{int(arms_id)}', want_json=False)

    def fame(self) -> int:
        """This sign-in's Galaxy Fame. A store that keeps none answers 404,
        which reads as 0."""
        got = self._get('/fame')
        return int((got or {}).get('fame') or 0)

    def upload_arms(self, png: bytes) -> int:
        """Upload a coat of arms and return the id the relay gave it."""
        import base64
        body = json.dumps({'png': base64.b64encode(png).decode('ascii')})
        got = self._send('/arms', body.encode('ascii'),
                         headers={'Content-Type': 'application/json'})
        return int(got['id'])


def open_store(spec: str, token=None):
    """A store from a directory path, a base URL or a Firebase project.

        some/dir                            a directory, or a share
        http://host:8899                    turn_server.py on another host
        https://host/relay/sandbox          the relay function in front of it
        firebase://cs-resurgence/sandbox    Firestore and Cloud Storage

    `token` is a zero-argument source of a Firebase ID token, used by the HTTP
    store only and ignored for other specs. `firebase_store` is imported lazily
    because the Google client libraries are slow to import.
    """
    if spec.startswith('http://') or spec.startswith('https://'):
        return HttpTurnStore(spec, token=token)
    if spec.startswith('firebase://'):
        import firebase_store
        return firebase_store.open_firebase_store(spec)
    return TurnStore(spec)


def turn_of(blob: bytes) -> int:
    """The turn number a blob carries, from GLOB payload +0."""
    tree = sp.parse_blob(blob)
    glob = next(tree[0].find('GLOB'))
    return struct.unpack_from('<I', blob, glob.payload)[0]


def submission_tag(blob: bytes) -> str:
    """The tag a stored submission is known by: SHA-256 of the decompressed
    bytes, hex. The relay serves it as the ETag of `/submission/<n>/<civ>`,
    and `HttpTurnStore` sends it back as `If-None-Match`."""
    return hashlib.sha256(blob).hexdigest()


def check_save(blob: bytes, turn: int = None) -> int:
    """Refuse bytes that are not a save of this galaxy's current turn.

    Returns the turn the blob carries; raises `ValueError` naming the problem.
    Checks only that the section tree parses and the `GLOB` turn matches;
    order legality is `merge_orders`' job.
    """
    if not blob:
        raise ValueError('an empty submission is not a save')
    try:
        carried = turn_of(blob)
    except Exception as exc:                                # noqa: BLE001
        raise ValueError(f'not a save blob: {type(exc).__name__}: {exc}')
    if turn is not None and carried != turn:
        raise ValueError(f'this save is turn {carried}, not turn {turn}')
    return carried


# A PNG is rewritten from its critical chunks before another player's client
# decodes it.
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
PNG_DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8),
              4: (8, 16), 6: (8, 16)}
PNG_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
# Adam7 passes: (x start, y start, x step, y step).
PNG_ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
             (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


def _png_rows(width, height, bits, interlace):
    """(rows, bytes per row without its filter byte) for each pass."""
    if not interlace:
        return [(height, (width * bits + 7) // 8)]
    out = []
    for x0, y0, dx, dy in PNG_ADAM7:
        w = (width - x0 + dx - 1) // dx if width > x0 else 0
        h = (height - y0 + dy - 1) // dy if height > y0 else 0
        if w and h:
            out.append((h, (w * bits + 7) // 8))
    return out


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    import zlib
    return (struct.pack('>I', len(data)) + kind + data
            + struct.pack('>I', zlib.crc32(kind + data) & 0xFFFFFFFF))


def clean_png(png: bytes, max_side: int = 4096) -> bytes:
    """`png` rewritten from IHDR, PLTE, tRNS and its image data, or ValueError.

    Every chunk's length and CRC is checked, an unknown critical chunk is
    refused, every other chunk is dropped, and the image data must inflate to
    exactly the size IHDR gives, with a valid filter byte on every row.
    """
    import zlib
    if not png.startswith(PNG_SIGNATURE):
        raise ValueError('not a PNG')
    pos, ihdr, plte, trns, idat, ended = len(PNG_SIGNATURE), None, None, \
        None, [], False
    while pos < len(png):
        if pos + 12 > len(png):
            raise ValueError('a chunk runs past the end')
        size, kind = struct.unpack('>I4s', png[pos:pos + 8])
        if not kind.isalpha() or pos + 12 + size > len(png):
            raise ValueError('a chunk runs past the end')
        data = png[pos + 8:pos + 8 + size]
        crc, = struct.unpack('>I', png[pos + 8 + size:pos + 12 + size])
        if zlib.crc32(kind + data) & 0xFFFFFFFF != crc:
            raise ValueError(f'chunk {kind!r} fails its CRC')
        pos += 12 + size
        if ihdr is None and kind != b'IHDR':
            raise ValueError('IHDR is not first')
        if kind == b'IHDR':
            if ihdr is not None or size != 13:
                raise ValueError('IHDR is not one 13-byte chunk')
            ihdr = data
        elif kind == b'PLTE':
            if plte is not None or idat or size % 3 or not 3 <= size <= 768:
                raise ValueError('PLTE is out of place or the wrong size')
            plte = data
        elif kind == b'tRNS':
            if trns is not None or idat:
                raise ValueError('tRNS is out of place')
            trns = data
        elif kind == b'IDAT':
            idat.append(data)
        elif kind == b'IEND':
            ended = True
            break
        elif kind[:1].isupper():
            raise ValueError(f'unknown critical chunk {kind!r}')
    if not ended or pos != len(png):
        raise ValueError('IEND is missing or is not last')
    width, height, depth, ctype, comp, filt, interlace = \
        struct.unpack('>IIBBBBB', ihdr)
    if not (0 < width <= max_side and 0 < height <= max_side):
        raise ValueError(f'{width} by {height} pixels')
    if depth not in PNG_DEPTHS.get(ctype, ()) or comp or filt \
            or interlace not in (0, 1):
        raise ValueError('IHDR names a format PNG does not have')
    if (ctype == 3) != (plte is not None) and not (plte and ctype in (2, 6)):
        raise ValueError('the palette does not match the colour type')
    if trns is not None and (ctype in (4, 6) or (ctype == 0 and len(trns) != 2)
                             or (ctype == 2 and len(trns) != 6)
                             or (ctype == 3 and len(trns) > len(plte) // 3)):
        raise ValueError('tRNS does not match the colour type')
    if not idat:
        raise ValueError('there is no image data')
    passes = _png_rows(width, height, depth * PNG_CHANNELS[ctype], interlace)
    want = sum(h * (1 + n) for h, n in passes)
    inflater = zlib.decompressobj()
    raw = inflater.decompress(b''.join(idat), want + 1)
    if len(raw) != want or inflater.unconsumed_tail or not inflater.eof:
        raise ValueError('the image data is not the size IHDR gives')
    at = 0
    for h, n in passes:
        for _ in range(h):
            if raw[at] > 4:
                raise ValueError('a row has an unknown filter')
            at += 1 + n
    out = PNG_SIGNATURE + _png_chunk(b'IHDR', ihdr)
    if plte is not None:
        out += _png_chunk(b'PLTE', plte)
    if trns is not None:
        out += _png_chunk(b'tRNS', trns)
    return out + _png_chunk(b'IDAT', zlib.compress(raw, 9)) \
        + _png_chunk(b'IEND', b'')
