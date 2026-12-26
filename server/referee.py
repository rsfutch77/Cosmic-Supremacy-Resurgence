"""
referee.py: the authoritative turn, as two calls

    python referee.py auth.b64 --from BadGuy=sub.b64 --turns 1 -o next.b64

    from referee import apply_orders, tick
    blob = apply_orders(blob, [("BadGuy", submitted_blob)])
    blob = tick(blob)

`apply_orders` keeps the parts of each player's returned state that express
their intent. `tick` runs the engine: it writes the blob to a file, starts a
client on it, drives the turn clock, captures the result and closes the client.
A turn is a pure function of state plus orders, so it is reproducible.

A submission the referee cannot use is dropped with a note and the turn closes
without it; no submission may end the tick. `screen_submission` and
`merge_orders.merge` do this. They are not a security measure.

`loop` watches a `TurnStore` and resolves each turn when its deadline passes,
never waiting for a submission. During a galaxy's opening turn it also seats
each waiting join straight into that turn (`seat_early`).

Requirements: `cs_server.py` on port 8888 (the capture arrives over its
`savegame` endpoint) and the Resurgence client.
"""
import argparse
import os
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEV = os.path.join(REPO, "client", "dev_tools")
sys.path.insert(0, DEV)
sys.path.insert(0, os.path.join(DEV, "ai_player"))
sys.path.insert(0, os.path.join(HERE, "dev_tools"))

import save_parser as sp
import inject_civ as icv
import merge_orders
import battle_reports
import canonical
import abandonment
import end_vote
import activity
import fog
import joins
import moderation
import turn_store
from turn_store import TurnStore, open_store

MAX_SUBMISSION_BYTES = 8 * 1024 * 1024   # largest decompressed submission the referee reads

# Owner:320/324/328 is a civ's scan-report vector: begin, end, capacity.
OWNER_REPORTS_END = 324

# Keeps a console child from opening a window at every tick.
_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

TICK_ATTEMPTS = 3       # fresh loads tried before a tick is refused
ADVANCE_PAST = 3        # advance_turns.py's exit code past the target

# A join during this turn is seated into it (`seat_early`). The launcher's
# `starting` reads the same turn.
OPENING_TURN = 0
SEAT_MARGIN = 300.0     # seconds before the deadline after which joins wait
SEAT_EVERY = 60.0       # seconds between looks for joins to seat early


def turn_of(blob: bytes) -> int:
    """The turn a blob is at, as the engine numbers it."""
    import turn_store
    return turn_store.turn_of(blob)


def delivered_scans(store, turn: int) -> list:
    """The scans a launcher handed to a client on this turn, oldest first. A
    store that keeps no scans has none."""
    get = getattr(store, 'delivered_scans', None)
    return [] if get is None else list(get(turn))


def answered_reports(rec) -> list:
    """The report sections in a scan's answer: a `u32` count, then each."""
    body = rec.get('answer') or b''
    if len(body) < 4:
        return []
    out, p = [], 4
    for _ in range(struct.unpack_from('<I', body)[0]):
        end = p + 8 + (struct.unpack_from('<I', body, p + 4)[0] & sp.SIZE_MASK)
        out.append(bytes(body[p:end]))
        p = end
    return out


def scan_counts(recs) -> dict:
    """{civ: reports the referee answered it}, for the merge."""
    out = {}
    for rec in recs:
        out[rec['civ']] = out.get(rec['civ'], 0) + len(answered_reports(rec))
    return out


def with_scan_reports(blob: bytes, recs, log=print) -> bytes:
    """`blob` with each delivered scan's reports after the civ's own, in the
    order delivered: the reports the player was shown."""
    oids = {o['name']: o['oid'] for o in icv.owner_records(blob)}
    for rec in recs:
        new = answered_reports(rec)
        oid = oids.get(rec['civ'])
        have = merge_orders.reports_of(blob, oid) if oid is not None else None
        if not new:
            continue
        if have is None:
            log(f"  referee: {rec['civ']}'s scan reports do not read, so "
                f"scan {rec['id']} adds none")
            continue
        blob = merge_orders.set_reports(blob, oid, have + new)
    return blob


def replay_scans(snap, scans, log=print) -> None:
    """Run each delivered scan again in the tick's client before it advances.

    `scans` is [(civ, type, [target id])]. The engine takes each from stock,
    posts its detection items and sets a leader name. The reports it makes
    are dropped from the civ's list, since the delivered ones are already in
    the blob; the objects stay allocated until the client closes.
    """
    if not scans:
        return
    import remote
    import scan
    alloc = scan.allocations(snap, [t for _civ, _kind, targets in scans
                                    for t in targets])
    rem = remote.Remote(snap.state.pid, log=lambda *_: None)
    try:
        for civ, kind, targets in scans:
            owner = snap.civ(civ)
            missing = [t for t in targets if t not in alloc]
            if owner is None or missing:
                log(f"  referee: {civ}'s type {kind} scan not replayed, "
                    + (f"no object {missing}" if missing else "no such civ"))
                continue
            made = rem.use_scans(owner.addr, kind, [alloc[t] for t in targets])
            if made:
                at = owner.addr + OWNER_REPORTS_END
                end = struct.unpack('<I', rem.read(at, 4))[0]
                n = 4 * len(made)
                if list(struct.unpack(f'<{len(made)}I',
                                      rem.read(end - n, n))) != made:
                    raise SystemExit(f"{civ}'s replayed scan reports are not "
                                     f"the last in its list")
                rem.write(at, struct.pack('<I', end - n))
            log(f"  referee: replayed {civ}'s type {kind} scan on {targets}")
    finally:
        rem.close()


def replays(recs) -> list:
    """[(civ, type, [target id])] for `replay_scans`, in the order delivered."""
    return [(r['civ'], r['type'], list(r['targets'])) for r in recs]


def apply_orders(blob: bytes, submissions, log=print, notes=None,
                 arms=None, scans=None, served=None, blocks=None) -> bytes:
    """Take each player's orders out of the state they returned.

    submissions: [(civ_name, submitted_blob)]. Only changes on objects the
    authoritative blob says that civ owns are taken; everything else is dropped
    and named. See merge_orders.py for what "orders" currently covers.

    `notes` is an optional `{civ: [reason]}` filled with every refusal.
    `arms` is an optional `{civ: {coat-of-arms id}}` each civ may choose from.
    `scans` is the turn's delivered scans; their reports are added after the
    merge, never taken from a submission.
    `served` is an optional `{civ: blob}` naming the earlier copy of an opening
    turn a civ was served (`earlier_served`). A civ it leaves out was served
    `blob`. Each submission is judged against its own copy.
    `blocks` is an optional `{civ: {sender civ}}` whose messages that civ is
    not given (`turn_store.blocks_of`).

    Each submitting civ is marked active for the tick, so its Inactivity
    penalty does not grow.

    Each civ was served its `fog.project` view, so the planets that view
    rewrote are put back first and the merge judges the rest.
    """
    scans = list(scans or [])
    if submissions:
        served = served or {}
        groups = []
        for civ, sub in submissions:
            copy = served.get(civ, blob)
            group = next((g for g in groups if g[0] is copy), None)
            if group is None:
                group = (copy, [])
                groups.append(group)
            group[1].append((civ, _unfogged(copy, civ, sub, log)))
        merged = blob
        for copy, subs in groups:
            merged = merge_orders.merge(merged, subs, log=log, notes=notes,
                                        arms=arms, scans=scan_counts(scans),
                                        served=copy, blocks=blocks)
        blob = with_scan_reports(merged, scans, log=log)
        blob = activity.mark_present(blob, [civ for civ, _sub in submissions],
                                     log=log)
    else:
        blob = with_scan_reports(blob, scans, log=log)
    return merge_orders.repair_wars(blob, log=log)


def arms_of(store: TurnStore, civs, log=print) -> dict:
    """{civ: [coat-of-arms id]} for the civs given, from a store that keeps
    uploads (the relay's), or {} from one that does not.

    A store that cannot be read gives {}, so a civ choosing arms this turn is
    refused and asked again, and the turn still closes.
    """
    read = getattr(store, "arms", None)
    if read is None or not civs:
        return {}
    try:
        got = read()
    except Exception as exc:                                    # noqa: BLE001
        log(f"  referee: could not read the coats of arms, "
            f"{type(exc).__name__}: {exc}")
        return {}
    return {civ: sorted(got[civ]) for civ in civs if got.get(civ)}


def _unfogged(blob: bytes, civ: str, sub: bytes, log=print) -> bytes:
    """`fog.restore`, or the submission as sent when it cannot be read; the
    merge then refuses it with its own note."""
    try:
        return fog.restore(blob, civ, sub)
    except Exception as exc:                                    # noqa: BLE001
        log(f"  referee: {civ}: fog not restored, {type(exc).__name__}: {exc}")
        return sub


def views(blob: bytes, civs, log=print) -> dict:
    """{civ: the blob as that civ is served it}, for each named civ the
    blob holds, and under `turn_store.PUBLIC_VIEW` the blob as a caller with
    no seat is served it: every planet and every civ as a rival sees them,
    and no news."""
    import turn_store
    held = {o['name'] for o in icv.owner_records(blob)}
    out = {civ: fog.project(blob, civ, log=log) for civ in civs if civ in held}
    out[turn_store.PUBLIC_VIEW] = fog.project(blob, None, log=log)
    return out


def published_views(blob: bytes, held: dict) -> dict:
    """The views `publish` is given: each civ's that differs from the turn,
    and with any of them the view without news, so a caller with no seat is
    never refused (`turn_store.served_copy`). A civ left out is served the
    turn."""
    import turn_store
    out = {c: v for c, v in held.items() if v != blob}
    if out and turn_store.PUBLIC_VIEW in held:
        out[turn_store.PUBLIC_VIEW] = held[turn_store.PUBLIC_VIEW]
    return out


def galaxy_id(blob: bytes):
    """What says two blobs are the same galaxy: the civs in it by object id and
    name, the systems by object id, and the planets by object id.

    None of the three changes while a player takes a turn. Raises on a blob
    whose OWNR, SUN or PLNT sections are inconsistent.
    """
    civs = sorted((o['oid'], o['name']) for o in icv.owner_records(blob))
    return (tuple(civs),
            tuple(sorted(merge_orders.systems(blob))),
            tuple(sorted(merge_orders.planet_index(blob))))


def screen_submission(blob: bytes, civ: str, sub: bytes, turn: int,
                      served_id=None):
    """(ok, reason) for one submission, before any of it is believed.

    Checks only whether the bytes are usable (non-empty, within size, a save of
    this turn, a known civ, this galaxy), cheapest first; order legality is not
    checked here. The reason is sent to the player as a note.

    `served_id` is `galaxy_id(blob)` when the caller already has it; it is the
    expensive part and the same for every submission in a turn.
    """
    if not sub:
        return False, 'submission DROPPED, it is empty'
    if len(sub) > MAX_SUBMISSION_BYTES:
        return False, (f'submission DROPPED, {len(sub):,} bytes is over the '
                       f'{MAX_SUBMISSION_BYTES:,} byte limit')
    try:
        turn_store.check_save(sub, turn)
    except ValueError as exc:
        return False, f'submission DROPPED, {exc}'
    try:
        merge_orders.civ_by_name(blob, civ)
    except SystemExit:
        # merge_orders raises SystemExit for a civ the galaxy does not hold.
        return False, f'submission DROPPED, {civ} is not a civ in this galaxy'
    # Outside the guard: an unreadable served blob is the referee's error, not
    # the player's.
    if served_id is None:
        served_id = galaxy_id(blob)
    try:
        same = galaxy_id(sub) == served_id
    except Exception as exc:                                    # noqa: BLE001
        return False, (f'submission DROPPED, it does not read as a galaxy, '
                       f'{type(exc).__name__}: {exc}')
    if not same:
        return False, ('submission DROPPED, it is not this galaxy: its civs, '
                       'systems or planets are not the ones that were served')
    return True, ''


def earlier_copies(store, turn: int) -> list:
    """`[(n, blob)]`, the copies of `turn` an early seating replaced, oldest
    first (`seat_early`). Empty for a store that keeps none."""
    read = getattr(store, 'earlier_copies', None)
    return list(read(turn)) if read is not None else []


def earlier_served(copies, civ: str, sub: bytes, turn: int, ids=None):
    """`(n, copy)` for the earlier copy of the turn `sub` is a save of, or
    `(None, None)`. `copies` is `earlier_copies`; the newest is tried first.
    `ids` caches each copy's `galaxy_id` by n."""
    ids = {} if ids is None else ids
    for n, copy in reversed(copies):
        if n not in ids:
            ids[n] = galaxy_id(copy)
        ok, _why = screen_submission(copy, civ, sub, turn, served_id=ids[n])
        if ok:
            return n, copy
    return None, None


def read_submissions(store: TurnStore, turn: int, roster, log=print,
                     notes=None, dropped=None) -> dict:
    """{civ: blob} for a turn, with what cannot be decoded dropped and noted.

    Tries the whole listing first. If one undecodable submission makes that
    raise, the roster is read one civ at a time so the fault is attributed to
    its player. `notes` and `dropped` are filled as for `screen_submission`.
    """
    try:
        return store.submissions(turn)
    except Exception as exc:                                    # noqa: BLE001
        log(f"  referee: the submissions for turn {turn} could not be read "
            f"together ({type(exc).__name__}: {exc}); reading them one by one")
    out = {}
    for civ in roster:
        try:
            sub = store.submission(civ, turn)
        except Exception as exc:                                # noqa: BLE001
            reason = (f"submission DROPPED, its bytes are not a save the "
                      f"referee can decode, {type(exc).__name__}: {exc}")
            log(f"  referee: {civ}: {reason}")
            if notes is not None:
                notes.setdefault(civ, []).append(reason)
            if dropped is not None:
                dropped[civ] = reason
            continue
        if sub is not None:
            out[civ] = sub
    return out


def holds_a_planet(blob: bytes) -> bool:
    """Whether any civ in the blob owns a planet, which a tick needs."""
    civs = {o["oid"] for o in icv.owner_records(blob)}
    return any(p["owner"] in civs for p in icv.planet_records(blob))


def hold_empty(store: TurnStore, turn: int, outcomes, log=print) -> int:
    """Hold a galaxy nobody holds a planet in for one more turn. Returns `turn`.

    Nothing is ticked or published; the deadline moves one turn length on.
    Refused joins in `outcomes` are answered now.
    """
    joins.commit(store, turn, turn, outcomes or [], log=log)
    state = store.state()
    seconds = int(state.get("turn_seconds") or 3600)
    store.update_state({"deadline": turn_store.next_deadline(
        state.get("deadline"), seconds)})
    log(f"  referee: no civ in this galaxy holds a planet and nobody is "
        f"waiting to join; turn {turn} is held for {seconds}s")
    return turn


def stamp_for_a_holder(blob: bytes, log=print) -> bytes:
    """The blob with its local player set to a civ that holds a planet.

    The client exits during load when its local player owns no planet. A blob
    whose local player holds one is returned unchanged; otherwise the first
    civ in `OWNR` order that holds one is stamped.
    """
    import set_blob_player
    held = {p["owner"] for p in icv.planet_records(blob)}
    now = set_blob_player.get_player(blob)
    if now in held:
        return blob
    holder = next((o for o in icv.owner_records(blob) if o["oid"] in held), None)
    if holder is None:
        raise SystemExit("refusing to tick: no civ in this galaxy holds a "
                         "planet, and the client opens a galaxy only for a "
                         "civ that does")
    log(f"  referee: local player {now} holds no planet; stamping the tick "
        f"for {holder['name']!r}")
    return set_blob_player.set_player(blob, holder["name"], log=log)


def simulate_every_civ(blob: bytes, log=print) -> bytes:
    """The blob with every civ's `Owner:4` non-zero.

    The engine skips a civ holding 0 in the empire tick and in
    `Owner::AddNews` (0x543720), so that civ gains no research or score and is
    told nothing, its battle reports included. A civ holding 0 takes the
    lowest unused id from 20 up; any other blob is returned unchanged.
    """
    import make_multiplayer_galaxy as mmg
    return mmg.fix_owner_ids(blob, log=lambda m: log(f"  referee:{m}"))


def turn_seed(blob: bytes) -> int:
    """The `rand()` seed for ticking this blob: from its turn and its
    canonical hash, so a rerun of the same merge draws the same dice and no
    player, who sees only a fogged view and their own orders, can work it out
    beforehand."""
    import hashlib
    h = hashlib.sha256(b'cs-rand\0' + str(turn_of(blob)).encode() + b'\0'
                       + canonical.canonical_hash(blob).encode())
    return struct.unpack('<I', h.digest()[:4])[0]


def seed_dice(seed: int, log=print):
    """Write `seed` as the running client's `rand()` state. Returns the seed,
    or None when no state was found or the write failed."""
    import rand_state
    try:
        found = rand_state.seed(seed)
    except (OSError, SystemExit) as exc:
        log(f"  referee: WARNING the rand state was not seeded ({exc}); "
            f"this turn's dice start as a fresh load's")
        return None
    if not found:
        log("  referee: WARNING no rand state found in the client; this "
            "turn's dice start as a fresh load's")
        return None
    log(f"  referee: dice seeded {seed:#010x} in {len(found)} thread(s)")
    return seed


def tick(blob: bytes, turns: int = 1, secs: int = 10, work_dir=None,
         save_dir=None, log=print, check_save_path=True, scans=(),
         ungovern=True, seed=None, applied=None) -> bytes:
    """Advance the galaxy by `turns` turns and return the resulting blob.

    `save_dir` is the stub server's data directory, where the capture lands.
    The save path is checked before the client is launched, since the tick
    ends in a `SaveGame`. `scans`, [(civ, type, [target id])], are replayed
    in the client before it advances (`replay_scans`). `ungovern=False` skips
    unlinking governors from unowned planets, for a test of a blob as it is.

    `seed` is written over every client thread's `rand()` state after the
    scans are replayed, so the turn's dice differ from turn to turn
    (`rand_state.seed`). The scans are replayed unseeded, as they were
    answered. When no state is found the turn ticks unseeded and says so.
    `applied`, a dict, gets `seed` set to the seed the captured tick ran
    with, or None.

    A capture is returned only at exactly the load turn plus `turns`. One past
    or short of it is ticked again from a fresh load, up to `TICK_ATTEMPTS`
    times, and then refused.
    """
    import game_cycle as gc
    import player_turn

    if check_save_path:
        ok, why = player_turn.save_path_ready()
        if not ok:
            raise SystemExit(f'refusing to tick: {why}')

    # The engine writes back what it loads, so a ship repaired here is
    # readable by the merge from the next served turn on.
    blob = merge_orders.repair_donor_tails(blob, log=log)
    if ungovern:
        blob = merge_orders.ungovern_unowned(blob, log=log)
    blob = simulate_every_civ(blob, log=log)
    blob = stamp_for_a_holder(blob, log=log)
    work_dir = work_dir or os.path.join(HERE, "referee_work")
    os.makedirs(work_dir, exist_ok=True)
    dat = os.path.join(work_dir, f"tick_{int(time.time())}.dat")
    with open(dat, "wb") as f:
        f.write(blob)
    log(f"  referee: {len(blob):,} bytes -> {os.path.basename(dat)}")

    # At least a day between the target turn and the capture; a galaxy's own
    # longer length is kept, since shortening it ends another turn.
    hold = player_turn.HOLD_SECONDS
    got = want = None
    for attempt in range(1, TICK_ATTEMPTS + 1):
        # `restart` takes the client lock before closing anything, so a client
        # in use by a player is never closed.
        snap = gc.restart(dat, purpose="referee tick", wait_for_lock=240.0)
        start = snap.turn
        want = start + turns
        replay_scans(snap, list(scans), log=log)
        used = seed_dice(seed, log=log) if seed is not None else None
        if applied is not None:
            applied['seed'] = used
        log(f"  referee: galaxy up at turn {start}, advancing {turns}")

        # The referee runs from a checkout, so sys.executable is a real
        # interpreter.
        r = subprocess.run([sys.executable,
                            os.path.join(DEV, "advance_turns.py"),
                            str(turns), "--secs", str(secs),
                            "--hold", str(hold)],
                           capture_output=True, text=True, cwd=DEV,
                           creationflags=_NO_WINDOW)
        if r.returncode == ADVANCE_PAST:
            log(r.stdout + r.stderr)
            log(f"  referee: attempt {attempt} went past turn {want}")
            gc.close_client()
            continue
        if r.returncode != 0:
            log(r.stdout + r.stderr)
            raise SystemExit("advance_turns failed")

        capture = player_turn.collect("referee", save_dir=save_dir, log=log)
        out = sp.load_any(capture)
        gc.close_client()
        got = turn_of(out)
        if got == want:
            log(f"  referee: turn {start} -> {got}, captured {len(out):,} bytes")
            # An ally given a shared battle report reads it as an outsider,
            # and each civ name shows once at any display scaling.
            out = battle_reports.for_outsiders(out, log=log)
            return battle_reports.without_name_shadows(out, log=log)
        log(f"  referee: attempt {attempt} captured turn {got}, not {want}")
    raise SystemExit(f"refusing to publish: {TICK_ATTEMPTS} tick(s) of "
                     f"{turns} turn(s) did not end at turn {want}"
                     + (f", the last captured {got}" if got is not None else ""))


def seats_early(state, now: float = None) -> bool:
    """Whether a join is seated straight into the current turn: an open
    galaxy on its opening turn with more than `SEAT_MARGIN` seconds left."""
    state = state or {}
    now = time.time() if now is None else now
    return (turn_store.status_of(state) == turn_store.OPEN
            and state.get('turn') == OPENING_TURN
            and float(state.get('deadline') or 0) - now > SEAT_MARGIN)


def seat_early(store: TurnStore, log=print, dry_run: bool = False,
               placement=None) -> list:
    """Seat the joins waiting on an opening turn into that turn, so the
    players set it up before the galaxy starts. Returns the granted outcomes.

    The turn is republished with the new civs (`reseat`), which keeps the copy
    it replaces, and a submission sent against that copy is judged against it
    at the tick. The deadline and the submissions stay. A request whose name
    is refused, or that has no room, is left for the boundary to answer.
    `dry_run` writes nothing.
    """
    state = store.state()
    if not seats_early(state):
        return []
    waiting = joins.pending(store, log=lambda *a: None)
    if not waiting:
        return []
    turn = int(state['turn'])
    blob = store.turn_blob(turn)
    roster = list(state.get('civs') or [])
    # A name the boundary would refuse is left to it, so it is answered once.
    waiting = [r for r in waiting
               if not joins.refusal(str(r.get('name') or '').strip(), roster,
                                    blob)]
    if not waiting:
        return []
    seated, outcomes = joins.apply(store, turn, turn, blob, log=log,
                                   placement=placement, waiting=waiting)
    granted = [o for o in outcomes if o['outcome'] == joins.GRANTED]
    if len(granted) < len(outcomes):
        log(f"  referee: {len(outcomes) - len(granted)} request(s) left for "
            f"the turn {turn} boundary to answer")
    if not granted or dry_run:
        return granted
    held = views(seated, [o['name'] for o in icv.owner_records(seated)],
                 log=log)
    n = store.reseat(turn, seated, views=published_views(seated, held))
    joins.commit(store, turn, turn, granted, log=log)
    log(f"  referee: seated {', '.join(o['name'] for o in granted)} in turn "
        f"{turn}, the copy it replaced kept as copy {n}, canonical "
        f"{canonical.canonical_hash(seated)[:16]}")
    return granted


# The note a player gets when an admin holds their submission out of a turn.
HELD_NOTE = ("submission DROPPED by an admin: the turn could not be processed "
             "with it, so your empire stood still this turn")


def resolve_turn(store: TurnStore, save_dir=None, log=print) -> int:
    """Close the current turn and publish the next one. Returns the new turn.

    The save path is checked first so a referee that cannot save writes no
    refusal notes.
    """
    import player_turn
    ok, why = player_turn.save_path_ready()
    if not ok:
        raise SystemExit(f'refusing to close the turn: {why}')

    turn, _deadline = store.current()
    blob = store.turn_blob(turn)
    roster = store.civs()

    # Collects refusals from reading, screening and the merge alike.
    notes, refused = {}, {}
    submitted = read_submissions(store, turn, roster, log=log, notes=notes,
                                 dropped=refused)
    for civ in turn_store.held_civs(store.state(), turn):
        if submitted.pop(civ, None) is not None:
            refused[civ] = HELD_NOTE
            notes.setdefault(civ, []).append(HELD_NOTE)
            log(f"  referee: {civ}: held out of turn {turn} by an admin")

    taken, ignored = [], []
    served_id = galaxy_id(blob) if submitted else None
    # A submission sent against a copy of an opening turn that a later seating
    # replaced is judged against that copy.
    copies = earlier_copies(store, turn) if submitted else []
    served, served_n, copy_ids = {}, {}, {}
    for civ, sub in submitted.items():
        if roster and civ not in roster:
            ignored.append(civ)
            continue
        ok, why = screen_submission(blob, civ, sub, turn, served_id=served_id)
        if not ok and copies:
            n, copy = earlier_served(copies, civ, sub, turn, ids=copy_ids)
            if copy is not None:
                ok, why = True, ''
                served[civ], served_n[civ] = copy, n
                log(f"  referee: {civ} was served copy {n} of turn {turn}")
        if not ok:
            # Only the sender is told; the reason is archived for the operator.
            refused[civ] = why
            notes.setdefault(civ, []).append(why)
            log(f"  referee: {civ}: {why}")
            continue
        taken.append((civ, sub))
    if ignored:
        log(f"  referee: ignoring submissions from {ignored}, not in the roster")
    missing = [c for c in roster if c not in dict(taken)]
    if missing:
        log(f"  referee: no submission from {missing}; the clock does not wait")

    log(f"  referee: closing turn {turn} with {len(taken)} submission(s)"
        + (f", {len(refused)} dropped" if refused else ""))
    arms = arms_of(store, [civ for civ, _sub in taken], log=log)
    blocks = turn_store.message_blocks(store.state(), turn)
    scans = delivered_scans(store, turn)
    if scans:
        log(f"  referee: {len(scans)} scan(s) delivered this turn")
    merged = apply_orders(blob, taken, log=log, notes=notes, arms=arms,
                          scans=scans, served=served, blocks=blocks)

    # Refusal notes are written before the tick, appended to any note the turn
    # already holds (such as a welcome note).
    for civ, lines in sorted(notes.items()):
        try:
            joins.append_note(store, civ, turn, lines, log=log)
            log(f"  referee: {len(lines)} refusal(s) noted for {civ}")
        except OSError as exc:
            # A note that cannot be written is not worth losing a turn over.
            log(f"  referee: could not leave {civ} a note about turn {turn}, "
                f"{exc}")

    # A galaxy in which no civ holds a planet cannot be ticked. Joins are then
    # applied before the tick; with nobody waiting the turn is held.
    early = None
    if not holds_a_planet(merged):
        merged, early = joins.apply(store, turn, turn + 1, merged, log=log)
        if not holds_a_planet(merged):
            return hold_empty(store, turn, early, log=log)

    dice = {}
    nxt = tick(merged, turns=1, save_dir=save_dir, log=log,
               scans=replays(scans), seed=turn_seed(merged), applied=dice)
    new_turn = turn_of(nxt)
    if new_turn <= turn:
        log(f"  referee: WARNING the tick produced turn {new_turn}, "
            f"not past {turn}")

    # Abandonment and joins run on the tick's blob before it is published, and
    # abandonment runs first so a join can use the planets a reclaim frees.
    nxt = abandonment.enforce(store, turn, nxt, log=log, new_turn=new_turn)

    # What an admin removed since the last boundary.
    removals = moderation.pending(store.state())
    nxt, removed = moderation.apply(removals, nxt, log=log)

    # `joins.apply` changes only bytes; `joins.commit` must follow the publish.
    if early is None:
        nxt, joined = joins.apply(store, turn, new_turn, nxt, log=log)
    else:
        joined = early

    voted = sorted(c for c, v in merge_orders.end_votes(nxt).items() if v)
    held = views(nxt, [o['name'] for o in icv.owner_records(nxt)], log=log)
    store.publish(new_turn, nxt, views=published_views(nxt, held))
    joins.commit(store, turn, new_turn, joined, log=log)
    moderation.commit(store, removals, removed, new_turn, blob=nxt, log=log)
    store.archive(turn, {
        "turn": turn,
        "published": new_turn,
        "submitted": sorted(dict(taken)),
        "missing": missing,
        "ignored": ignored,
        # A dropped civ is also in `missing`.
        "dropped": refused,
        # Join outcomes granted and refused at this boundary.
        "joined": [{k: v for k, v in o.items() if k != "path"}
                   for o in joined],
        "bytes_in": len(blob),
        "bytes_out": len(nxt),
        "closed_at": time.time(),
        "refused": notes,
        # For `verify_turn` to recompute this turn and check the answer.
        "hash_version": canonical.HASH_VERSION,
        "hash_in": canonical.canonical_hash(blob),
        "hash_out": canonical.canonical_hash(nxt),
        "hash_submissions": {civ: canonical.canonical_hash(s)
                             for civ, s in taken},
        # The earlier copy of this turn each of those civs was served, when
        # an early seating replaced it.
        "served_copies": {civ: n for civ, n in served_n.items()
                          if civ in dict(taken)},
        # The coats of arms each civ could choose, for `verify_turn`.
        "arms": arms,
        # Whose messages each civ refused, for `verify_turn`.
        "blocks": {civ: sorted(s) for civ, s in blocks.items()},
        # The scans delivered and replayed, for `verify_turn`.
        "scans": [r['id'] for r in scans],
        # The rand() seed the tick ran with, None when it ran unseeded, for
        # `verify_turn`.
        "rand_seed": dice.get('seed'),
        # The civs whose end-galaxy vote stands in the published turn, for
        # the operator page.
        "end_votes": voted,
    })
    log(f"  referee: published turn {new_turn}, "
        f"canonical {canonical.canonical_hash(nxt)[:16]}")
    # The operator decides whether a galaxy ends; this only tells them.
    try:
        end_vote.check(store, new_turn, voted,
                       send=end_vote.sender_for(store), log=log)
    except Exception as exc:                                # noqa: BLE001
        log(f"  end vote: WARNING not checked, {type(exc).__name__}: {exc}")
    return new_turn


def verify_turn(store: TurnStore, turn: int, recompute: bool = True,
                save_dir=None, log=print) -> bool:
    """Check a past turn against what the referee recorded for it.

    Checks that the stored blob matches its recorded hash and, with
    `recompute`, that rerunning the turn gives the same answer (a real tick).
    """
    rec = store.archive_record(turn)
    if rec is None:
        log(f"  verify: turn {turn} has no archive record")
        return False
    if "hash_out" not in rec:
        log(f"  verify: turn {turn} was archived before hashes were recorded")
        return False

    published = rec["published"]
    version = rec.get("hash_version", 1)
    ok = True

    if store.has_turn(published):
        stored = canonical.canonical_hash(store.turn_blob(published), version)
        same = stored == rec["hash_out"]
        log(f"  verify: stored turn {published} "
            f"{'matches' if same else 'does NOT match'} its record "
            f"({stored[:16]} against {rec['hash_out'][:16]})")
        ok &= same
    else:
        log(f"  verify: turn {published} is not in the store")
        ok = False

    if not recompute:
        return ok

    blob = store.turn_blob(turn)
    if canonical.canonical_hash(blob, version) != rec["hash_in"]:
        log(f"  verify: turn {turn}'s own blob no longer matches what was "
            f"closed; a rerun would not be comparable")
        return False

    subs = store.submissions(turn)
    for civ, want in rec.get("hash_submissions", {}).items():
        if civ not in subs:
            log(f"  verify: {civ}'s submission is missing")
            return False
        if canonical.canonical_hash(subs[civ], version) != want:
            log(f"  verify: {civ}'s submission is not the one that was used")
            return False

    taken = [(civ, subs[civ]) for civ in sorted(rec.get("hash_submissions", {}))]
    log(f"  verify: recomputing turn {turn} with {len(taken)} submission(s)")
    arms = {civ: set(ids) for civ, ids in (rec.get("arms") or {}).items()}
    blocks = {civ: set(s) for civ, s in (rec.get("blocks") or {}).items()}
    scans = delivered_scans(store, turn)
    if [r['id'] for r in scans] != rec.get("scans", []):
        log(f"  verify: turn {turn}'s delivered scans are not the ones that "
            f"were replayed; a rerun would not be comparable")
        return False
    copies = dict(earlier_copies(store, turn))
    served = {}
    for civ, n in (rec.get("served_copies") or {}).items():
        if n not in copies:
            log(f"  verify: copy {n} of turn {turn}, which {civ} was served, "
                f"is missing")
            return False
        served[civ] = copies[n]
    merged = apply_orders(blob, taken, log=log, arms=arms, scans=scans,
                          served=served, blocks=blocks)
    # The dice as the turn drew them; a turn closed before seeding has none.
    again = tick(merged, turns=1, save_dir=save_dir, log=log,
                 scans=replays(scans), seed=rec.get("rand_seed"))
    got = canonical.canonical_hash(again, version)
    same = got == rec["hash_out"]
    log(f"  verify: recomputation {'agrees' if same else 'DISAGREES'} "
        f"({got[:16]} against {rec['hash_out'][:16]})")
    if not same:
        for off, x, y in canonical.differences(store.turn_blob(published),
                                               again, version=version):
            log(f"    {off:#08x}  {x:#04x} -> {y:#04x}   "
                f"{canonical.locate(again, off)}")
    return ok and same


def wait_for_client_free(timeout: float = 180.0, poll: float = 2.0,
                         log=print) -> bool:
    """Wait until no game client is running, so a tick does not close a
    player's client mid-capture. Returns False on timeout."""
    import game_cycle as gc
    end = time.time() + timeout
    said = False
    while time.time() < end:
        if not gc.client_pids():
            return True
        if not said:
            log("  referee: a client is still running, waiting for it to finish")
            said = True
        time.sleep(poll)
    log(f"  referee: a client is still running after {timeout:.0f}s; "
        f"ticking anyway")
    return False


def loop(store: TurnStore, poll: float = 5.0, once: bool = False,
         grace: float = 20.0, save_dir=None, log=print):
    """Resolve each turn as its deadline passes, for as long as asked.

    `grace` is how many seconds after the deadline to keep accepting
    submissions, for launchers still capturing and uploading.
    """
    seated_at = None
    while True:
        left = store.seconds_left()
        if left > 0:
            if seated_at is None or time.time() - seated_at >= SEAT_EVERY:
                seated_at = time.time()
                seat_early(store, log=log)
            if once:
                log(f"  referee: turn {store.current()[0]} has "
                    f"{left:.0f}s left, nothing to do")
                return
            time.sleep(min(poll, left))
            continue
        if -left < grace:
            log(f"  referee: turn {store.current()[0]} is due, holding "
                f"{grace - -left:.0f}s more for submissions")
            time.sleep(min(poll, grace - -left))
            continue
        wait_for_client_free(log=log)
        resolve_turn(store, save_dir=save_dir, log=log)
        if once:
            return


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("authoritative", nargs="?")
    ap.add_argument("--from", dest="subs", action="append", default=[],
                    metavar="CIV=FILE", help="a player submission; repeatable")
    ap.add_argument("--turns", type=int, default=1)
    ap.add_argument("--secs", type=int, default=10,
                    help="turn length used while driving; the engine clamps "
                         "below 60 without patch_turn_floor.py")
    ap.add_argument("--turn-seconds", type=int, default=3600,
                    help="with --start, how long players get per turn")
    ap.add_argument("-o", "--out", help="write the next state as a .b64 capture")
    ap.add_argument("--dat", help="also write it decompressed, for a client")
    ap.add_argument("--no-tick", action="store_true",
                    help="apply orders only, do not run the engine")
    ap.add_argument("--store",
                    help="a turn store: a directory, or the base URL of a "
                         "turn_server.py")
    ap.add_argument("--loop", action="store_true",
                    help="with --store, resolve turns as their deadlines pass")
    ap.add_argument("--once", action="store_true",
                    help="with --store, resolve at most one turn and exit")
    ap.add_argument("--verify", type=int, metavar="TURN",
                    help="with --store, check a past turn against its record")
    ap.add_argument("--no-recompute", action="store_true",
                    help="with --verify, check hashes only, do not run a tick")
    ap.add_argument("--grace", type=float, default=20.0,
                    help="seconds past the deadline to keep taking submissions")
    ap.add_argument("--save-dir",
                    help="where captures land, which is the data directory of "
                         "whoever is hosting cs_server; defaults to the "
                         "checkout's server/saves")
    ap.add_argument("--start", action="store_true",
                    help="with --store, publish the authoritative blob as the "
                         "first turn and start the clock")
    ap.add_argument("--civ", action="append", default=[],
                    help="with --start, a civ in the roster; repeatable")
    a = ap.parse_args()

    if a.store:
        store = open_store(a.store)
        if a.start:
            if not a.authoritative:
                raise SystemExit("--start needs a blob to publish")
            blob = sp.load_any(a.authoritative)
            turn = store.start(blob, civs=a.civ, turn_seconds=a.turn_seconds)
            print(f"turn {turn} published, {a.turn_seconds}s on the clock, "
                  f"roster {a.civ or '(none)'}")
            return 0
        if not store.exists():
            raise SystemExit(f"no galaxy in {a.store}; run --start first")
        if a.verify is not None:
            ok = verify_turn(store, a.verify, recompute=not a.no_recompute,
                             save_dir=a.save_dir)
            print('verified' if ok else 'NOT verified')
            return 0 if ok else 1
        if a.loop or a.once:
            loop(store, once=a.once, grace=a.grace, save_dir=a.save_dir)
            return 0
        turn, deadline = store.current()
        print(f"turn {turn}, {store.seconds_left():.0f}s left, "
              f"submitted: {sorted(store.submissions(turn)) or '(none)'}")
        print(f"canonical {canonical.canonical_hash(store.turn_blob(turn))}")
        return 0

    if not a.authoritative:
        raise SystemExit("give a blob, or --store with what to do to it")
    blob = sp.load_any(a.authoritative)
    submissions = []
    for spec in a.subs:
        if "=" not in spec:
            raise SystemExit(f"--from wants CIV=FILE, got {spec!r}")
        civ, path = spec.split("=", 1)
        submissions.append((civ, sp.load_any(path)))

    blob = apply_orders(blob, submissions)
    if not a.no_tick:
        blob = tick(blob, turns=a.turns, secs=a.secs, save_dir=a.save_dir)

    if a.out:
        open(a.out, "wb").write(sp.encode_save(blob))
        print(f"wrote {a.out}")
    if a.dat:
        if not a.dat.lower().endswith(".dat"):
            raise SystemExit("--dat path must end in .dat")
        open(a.dat, "wb").write(blob)
        print(f"wrote {a.dat}")
    if not a.out and not a.dat:
        print(f"{len(blob):,} bytes (nothing written; pass -o or --dat)")


if __name__ == "__main__":
    sys.exit(main())
