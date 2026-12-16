"""
galaxy_tool.py: the operator ends a galaxy and starts the next one
    python galaxy_tool.py firebase://cs-resurgence list
    python galaxy_tool.py firebase://cs-resurgence close sandbox --reason "Season one is over."
    python galaxy_tool.py firebase://cs-resurgence reopen sandbox
    python galaxy_tool.py firebase://cs-resurgence min-build sandbox 0.4.0
    python galaxy_tool.py firebase://cs-resurgence type sandbox sandbox
    python galaxy_tool.py firebase://cs-resurgence placement sandbox random
    python galaxy_tool.py firebase://cs-resurgence notice sandbox notice.txt
    python galaxy_tool.py firebase://cs-resurgence notice sandbox --default
    python galaxy_tool.py firebase://cs-resurgence seat-now galaxy-one --dry-run
    python galaxy_tool.py firebase://cs-resurgence start season2 --name "Season Two" \\
        --generate fresh.b64 --player Alice --player Bob --replaces sandbox \\
        --min-build 0.2.0
    python galaxy_tool.py firebase://cs-resurgence start season2 ... --dry-run

Runs with the operator's administrator credentials against a galaxy
directory: a `firebase://project` spec, or a folder of galaxies for
development. The relay has no route for any of it.

`close` writes `status: closed` and the required reason into the galaxy's
state through `galaxy_directory.set_status`. Nothing is deleted; turns and the
archive still read, submissions are refused, and the launcher shows the
reason. The current turn and its archive are read back after the write. A
Ranked galaxy then pays its players' Fame (`fame.award`); a dry run shows
what it would pay.

`type` marks a galaxy `sandbox` or `unranked` (`turn_store.galaxy_type`). Only
a Sandbox takes back an abandoned seat. Neither pays Fame: only a Ranked
galaxy does, and none is Ranked yet.
`start --type` sets it at the start, Unranked when not given.

`min-build` raises the oldest launcher build a running galaxy accepts. It
refuses to lower one, and reads the value back after the write.

`notice` sets the text a player reads before joining that galaxy, from a text
file or from the default (`server/beta_notice.txt`), and reads it back. The
launcher shows the title line as the window's heading. `start` writes the
default into a new galaxy, or the file named by `--notice`.

`placement` sets how the referee places a joiner's homeworld, `farthest` or
`random` (`joins.placement_of`), and reads the value back after the write.

`seat-now` seats the joins waiting on a galaxy's opening turn into that turn
(`referee.seat_early`), which the referee worker does on its own every
minute, and reads the roster back after the write.

`start` registers a galaxy and publishes its first turn with the roster, from
one of:

  --generate FILE   a freshly generated galaxy, made into one civ per player by
                    `make_multiplayer_galaxy.build`
  --blob FILE       a galaxy that already holds a civ for every --player

It refuses an id that already has a turn. `--warn` and `--reclaim` set the
abandonment thresholds, `--seat-claim first-use` opens a Firebase galaxy's
roster to first-use claims, and `--min-build` (a dotted number) is the oldest
launcher build that may play. `--replaces OLD` closes OLD only after the new
galaxy is published.

A referee worker started on `firebase://<project>/*` picks the new galaxy up
at its next listing; one started on a single galaxy does not, and the tool
prints the command for one that does. It runs neither. `--dry-run` checks everything, including
building a generated galaxy in memory, and writes nothing.
"""
from __future__ import annotations

import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
for _d in (SERVER, HERE, os.path.join(os.path.dirname(SERVER), 'client',
                                      'dev_tools')):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import abandonment                                              # noqa: E402
import fame                                                     # noqa: E402
import galaxy_directory as gd                                   # noqa: E402
import inject_civ as icv                                        # noqa: E402
import joins                                                    # noqa: E402
import set_blob_player as sbp                                   # noqa: E402
import turn_store                                               # noqa: E402

TURN_SECONDS = 14400                # the beta's turn length

# What a replaced galaxy tells its players when the operator gives no reason.
REPLACED = 'This galaxy has ended. {name} has started in its place.'

SEAT_CLAIMS = ('first-use',)
GUESTS_KEY = 'guests'           # seat_tool.GUESTS_KEY; a Firebase galaxy refuses guests

# A build the launcher's `build_parts` can order; anything else is no minimum.
MIN_BUILD = re.compile(r'\d+(?:\.\d+)*')


class Refused(Exception):
    """An operator request this tool declined, with the reason as its text."""


def is_firebase(directory) -> bool:
    return isinstance(directory, gd.FirebaseGalaxyDirectory)


def row(directory, gid: str):
    g = directory.galaxy(gid)
    if g is None:
        raise Refused(f'there is no galaxy {gid} in {directory!r}')
    return g


def readable(store) -> dict:
    """What still reads after a close: the current turn and its archive."""
    turn = store.current()[0]
    out = {'turn': turn, 'turn_bytes': len(store.turn_blob(turn))}
    record = store.archive_record(turn - 1) if turn > 0 else None
    out['archive_turn'] = turn - 1 if record is not None else None
    return out


def check_close(directory, gid: str, reason: str):
    """The row being closed, or Refused. Changes nothing."""
    if not (reason or '').strip():
        raise Refused('a galaxy is closed with a reason, which its players '
                      'are shown; pass --reason')
    g = row(directory, gid)
    if g.status == gd.CLOSED:
        raise Refused(f'{gid} is already closed')
    return g


def close(directory, gid: str, reason: str, dry_run: bool = False,
          out=None) -> dict:
    out = out or sys.stdout
    g = check_close(directory, gid, reason)
    store = directory.store(gid)
    earns = store.exists() and fame.awards(store.state())
    if dry_run:
        print(f'would close {gid} ({g.name}, turn {g.turn}, {g.players} '
              f'player(s)) with the reason: {reason}', file=out)
        if earns:
            print('and award this Fame:', file=out)
            fame.show(fame.plan(store), out)
        return {'gid': gid, 'dry_run': True}
    directory.set_status(gid, gd.CLOSED, reason=reason.strip())
    done = {'gid': gid, 'dry_run': False,
            'status': row(directory, gid).status}
    if store.exists() and store.status() != gd.CLOSED:
        raise Refused(f'{gid} was written closed and reads back as '
                      f'{store.status()}')
    print(f'closed {gid} ({g.name}): {reason.strip()}', file=out)
    if store.exists():
        try:
            done.update(readable(store))
        except Exception as exc:                            # noqa: BLE001
            print(f'  WARNING: {gid} is closed and its current turn does not '
                  f'read back: {type(exc).__name__}: {exc}', file=out)
        else:
            print(f'  turn {done["turn"]} still reads, '
                  f'{done["turn_bytes"]:,} bytes; archive of turn '
                  f'{done["archive_turn"]} '
                  f'{"reads" if done["archive_turn"] is not None else "absent"}',
                  file=out)
    if earns:
        # Fame is paid the moment a galaxy ends. A failure leaves the galaxy
        # closed, and `fame.py --award` pays it later.
        try:
            done['fame'] = fame.award(store)
        except Exception as exc:                            # noqa: BLE001
            print(f'  WARNING: {gid} is closed and its Fame was not awarded: '
                  f'{type(exc).__name__}: {exc}; run server/fame.py '
                  f'<galaxy> --award', file=out)
        else:
            print('  Fame awarded:', file=out)
            fame.show(done['fame'], out)
    return done


def set_type(directory, gid: str, kind: str, dry_run: bool = False,
             out=None) -> dict:
    """Mark a galaxy Sandbox or Unranked, and read it back."""
    out = out or sys.stdout
    if kind not in turn_store.GALAXY_TYPES:
        raise Refused(f'{kind!r} is not a galaxy type; want one of '
                      f'{", ".join(turn_store.GALAXY_TYPES)}')
    g = row(directory, gid)
    store = directory.store(gid)
    was = turn_store.galaxy_type(store.state())
    if dry_run:
        print(f'would make {gid} ({g.name}) {kind}, from {was}', file=out)
        return {'gid': gid, 'dry_run': True, 'was': was}
    store.update_state({turn_store.TYPE_KEY: kind})
    got = turn_store.galaxy_type(store.state())
    if got != kind:
        raise Refused(f'{gid} was written {kind} and reads back {got}')
    print(f'{gid} ({g.name}) is now {kind}, from {was}', file=out)
    return {'gid': gid, 'dry_run': False, 'was': was}


def notice_body(path: str = None) -> str:
    """The notice in `path`, or the default when no path is given. Refused
    when it is empty or still carries a marker the operator has to fill."""
    import beta_notice
    if path:
        try:
            with open(path, encoding='utf-8') as fh:
                body = fh.read()
        except OSError as exc:
            raise Refused(f'the notice file cannot be read ({exc})')
    else:
        body, why = beta_notice.text_or_reason()
        if body is None:
            raise Refused(f'the default notice is missing ({why})')
    if not body.strip():
        raise Refused('the notice is empty, and a player would be asked to '
                      'join without being told anything')
    pending = beta_notice.unfilled(body)
    if pending:
        raise Refused('the notice still has a marker to fill: '
                      + ', '.join(pending))
    return body


def set_notice(directory, gid: str, path: str = None, dry_run: bool = False,
               out=None) -> dict:
    """Set the text this galaxy shows before joining, and read it back."""
    out = out or sys.stdout
    body = notice_body(path)
    g = row(directory, gid)
    store = directory.store(gid)
    was = store.state().get(turn_store.NOTICE_KEY)
    where = path or 'the default'
    if dry_run:
        print(f'would set the notice of {gid} ({g.name}) from {where}, '
              f'{len(body)} characters, titled {body.splitlines()[0]!r}',
              file=out)
        return {'gid': gid, 'dry_run': True, 'was': was}
    store.update_state({turn_store.NOTICE_KEY: body})
    got = store.state().get(turn_store.NOTICE_KEY)
    if got != body:
        raise Refused(f'{gid} was written a notice and reads back a '
                      f'different one')
    print(f'{gid} ({g.name}) now shows the notice from {where}, titled '
          f'{body.splitlines()[0]!r}', file=out)
    return {'gid': gid, 'dry_run': False, 'was': was}


def reopen(directory, gid: str, dry_run: bool = False, out=None) -> dict:
    out = out or sys.stdout
    g = row(directory, gid)
    if g.status != gd.CLOSED:
        raise Refused(f'{gid} is {g.status}, not closed')
    if dry_run:
        print(f'would reopen {gid} ({g.name})', file=out)
        return {'gid': gid, 'dry_run': True}
    directory.set_status(gid, gd.OPEN)
    print(f'reopened {gid} ({g.name})', file=out)
    return {'gid': gid, 'dry_run': False}


def build_parts(build: str) -> tuple:
    return tuple(int(p) for p in build.split('.'))


def set_min_build(directory, gid: str, build: str, dry_run: bool = False,
                  out=None) -> dict:
    out = out or sys.stdout
    build = (build or '').strip()
    if not MIN_BUILD.fullmatch(build):
        raise Refused(f'{build!r} is not a dotted number like 0.2.0, and a '
                      f'launcher reads it as no minimum at all')
    g = row(directory, gid)
    store = directory.store(gid)
    was = store.state().get(turn_store.MIN_BUILD_KEY)
    if was and MIN_BUILD.fullmatch(was):
        width = max(len(build_parts(was)), len(build_parts(build)))
        old, new = (build_parts(b) + (0,) * (width - len(build_parts(b)))
                    for b in (was, build))
        if new < old:
            raise Refused(f'{gid} already needs build {was}, and a minimum '
                          f'build only rises')
    if dry_run:
        print(f'would set {gid} ({g.name}) to need build {build}, from '
              f'{was or "none"}', file=out)
        return {'gid': gid, 'dry_run': True, 'was': was}
    store.update_state({turn_store.MIN_BUILD_KEY: build})
    got = store.state().get(turn_store.MIN_BUILD_KEY)
    if got != build:
        raise Refused(f'{gid} was written to need build {build} and reads '
                      f'back {got!r}')
    print(f'{gid} ({g.name}) now needs build {build}, from {was or "none"}',
          file=out)
    return {'gid': gid, 'dry_run': False, 'was': was}


def set_placement(directory, gid: str, placement: str, dry_run: bool = False,
                  out=None) -> dict:
    out = out or sys.stdout
    if placement not in icv.PLACEMENTS:
        raise Refused(f'{placement!r} is not a placement; want one of '
                      f'{", ".join(icv.PLACEMENTS)}')
    g = row(directory, gid)
    store = directory.store(gid)
    was = store.state().get(turn_store.PLACEMENT_KEY)
    if dry_run:
        print(f'would place joiners in {gid} ({g.name}) {placement}, from '
              f'{was or icv.FARTHEST}', file=out)
        return {'gid': gid, 'dry_run': True, 'was': was}
    store.update_state({turn_store.PLACEMENT_KEY: placement})
    got = store.state().get(turn_store.PLACEMENT_KEY)
    if got != placement:
        raise Refused(f'{gid} was written to place joiners {placement} and '
                      f'reads back {got!r}')
    print(f'{gid} ({g.name}) now places joiners {placement}, from '
          f'{was or icv.FARTHEST}', file=out)
    return {'gid': gid, 'dry_run': False, 'was': was}


def seat_now(directory, gid: str, dry_run: bool = False, out=None) -> list:
    """Seat the joins waiting on a galaxy's opening turn into that turn, as
    the referee worker does every `referee.SEAT_EVERY` seconds. Returns the
    granted outcomes."""
    import referee
    out = out or sys.stdout
    g = row(directory, gid)
    store = directory.store(gid)
    state = store.state()
    if not referee.seats_early(state):
        raise Refused(f'{gid} is {g.status} on turn {state.get("turn")}; joins '
                      f'are seated early only on turn {referee.OPENING_TURN} '
                      f'of an open galaxy, more than '
                      f'{referee.SEAT_MARGIN:.0f}s before its deadline')
    waiting = joins.pending(store, log=lambda *a: None)
    print(f'{gid} ({g.name}): {len(waiting)} join request(s) waiting, roster '
          f'{state.get("civs") or []}', file=out)

    def log(*parts):
        print(*parts, file=out)

    seated = referee.seat_early(store, log=log, dry_run=dry_run)
    if not seated:
        print('  nobody seated', file=out)
        return seated
    for o in seated:
        print(f'  {"would seat" if dry_run else "seated"} {o["name"]} on '
              f'planet #{o["planet"]} in {o["system"]}', file=out)
    if not dry_run:
        state = store.state()
        missing = [o['name'] for o in seated
                   if o['name'] not in (state.get('civs') or [])]
        if missing:
            raise Refused(f'{missing} were seated and are not on the roster '
                          f'read back')
        copies = len(referee.earlier_copies(store, state['turn']))
        print(f'  roster {state["civs"]}, {copies} earlier copy(ies) of turn '
              f'{state["turn"]} kept', file=out)
    return seated


def first_blob(players, blob_path: str = None, generate: str = None,
               log=None) -> bytes:
    """The first turn of the new galaxy, or Refused."""
    import save_parser as sp
    import inject_civ as icv
    quiet = log or (lambda *a, **k: None)
    if bool(blob_path) == bool(generate):
        raise Refused('a galaxy starts from exactly one of --blob and '
                      '--generate')
    if len(players) < 2:
        raise Refused('a galaxy needs at least two players')
    if len(set(players)) != len(players):
        raise Refused('player names have to be distinct')
    path = blob_path or generate
    if not os.path.exists(path):
        raise Refused(f'no file {path}')
    try:
        blob = sp.load_any(path)
    except Exception as exc:                                # noqa: BLE001
        raise Refused(f'{path} is not a galaxy: {exc}')
    if generate:
        import make_multiplayer_galaxy as mmg
        try:
            blob = mmg.build(blob, list(players), log=quiet)
        except SystemExit as exc:
            raise Refused(f'{path} could not be made into a galaxy for '
                          f'{list(players)}: {exc}')
    civs = [o['name'] for o in icv.owner_records(blob)]
    missing = [p for p in players if p not in civs]
    if missing:
        raise Refused(f'{path} holds no civ called {missing}; its civs are '
                      f'{civs}')
    # A TestBed capture carries 99999, which selects the unreleased stat tables.
    return sbp.released(blob, log=quiet)


def check_start(directory, gid: str, name: str, players, seat_claim=None,
                warn=None, reclaim=None, min_build=None):
    """Refused, or nothing. Changes nothing."""
    if not gid or '/' in gid or '\\' in gid or gid.startswith(('.', '_')):
        raise Refused(f'{gid!r} cannot be a galaxy id')
    g = directory.galaxy(gid)
    if g is not None and g.turn is not None:
        raise Refused(f'{gid} already has a turn ({g.turn}); a galaxy is '
                      f'started once, so pick a new id')
    if seat_claim and seat_claim not in SEAT_CLAIMS:
        raise Refused(f'seat claim {seat_claim!r} is not one of {SEAT_CLAIMS}')
    if seat_claim and not is_firebase(directory):
        raise Refused('a seat claim is a relay setting, and only a Firebase '
                      'galaxy is served through the relay')
    for label, value in (('--warn', warn), ('--reclaim', reclaim)):
        if value is not None and value < 0:
            raise Refused(f'{label} is a count of turns; 0 turns it off')
    if min_build is not None and not MIN_BUILD.fullmatch(min_build):
        raise Refused(f'--min-build {min_build!r} is not a dotted number like '
                      f'0.2.0, and a launcher reads it as no minimum at all')


def start(directory, gid: str, name: str, players, blob_path: str = None,
          generate: str = None, turn_seconds: int = TURN_SECONDS,
          warn: int = None, reclaim: int = None, seat_claim: str = None,
          replaces: str = None, reason: str = None, min_build: str = None,
          kind: str = turn_store.UNRANKED, dry_run: bool = False,
          out=None, notice: str = None) -> dict:
    out = out or sys.stdout
    name = name or gid
    notice_text = notice_body(notice)
    if kind not in turn_store.GALAXY_TYPES:
        raise Refused(f'{kind!r} is not a galaxy type; want one of '
                      f'{", ".join(turn_store.GALAXY_TYPES)}')
    if min_build is not None:
        min_build = min_build.strip()
    check_start(directory, gid, name, players, seat_claim, warn, reclaim,
                min_build)
    if replaces:
        if replaces == gid:
            raise Refused('a galaxy cannot replace itself')
        reason = (reason or '').strip() or REPLACED.format(name=name)
        check_close(directory, replaces, reason)
    if turn_seconds <= 0:
        raise Refused('--turn-seconds is the length of a turn and has to be '
                      'positive')
    blob = first_blob(players, blob_path, generate)
    first = turn_store.turn_of(blob)

    what = (f'{gid} ({name}), {kind}, turn {first}, {turn_seconds}s turns, '
            f'roster {list(players)}')
    if warn is not None or reclaim is not None:
        what += f', warn after {warn}, reclaim after {reclaim}'
    if seat_claim:
        what += f', seat claim {seat_claim}'
    if min_build is not None:
        what += f', min build {min_build}'
    if dry_run:
        print(f'would start {what}', file=out)
        if replaces:
            print(f'would then close {replaces} with the reason: {reason}',
                  file=out)
        return {'gid': gid, 'dry_run': True, 'turn': first}

    store = directory.register(gid, name=name, status=gd.OPEN)
    turn = store.start(blob, list(players), turn_seconds=turn_seconds)
    fields = {turn_store.TYPE_KEY: kind, turn_store.NOTICE_KEY: notice_text}
    if is_firebase(directory):
        fields[GUESTS_KEY] = 'refuse'
    if warn is not None:
        fields[abandonment.WARN_KEY] = int(warn)
    if reclaim is not None:
        fields[abandonment.RECLAIM_KEY] = int(reclaim)
    if seat_claim:
        fields['seat_claim'] = seat_claim
    if min_build is not None:
        fields[turn_store.MIN_BUILD_KEY] = min_build
    if fields:
        store.update_state(fields)
    print(f'started {what}', file=out)
    spec = directory.galaxy(gid).store
    done = {'gid': gid, 'dry_run': False, 'turn': turn, 'store': spec}
    if replaces:
        done['closed'] = close(directory, replaces, reason, out=out)
    print(f'\na referee worker on every galaxy of the project picks this one up '
          f'at its next listing; one on a single galaxy needs this one added:'
          f'\n  python server/referee_worker.py --store "{spec}"',
          file=out)
    return done


def cmd_list(directory, out) -> int:
    rows = directory.galaxies()
    if not rows:
        print(f'no galaxies in {directory!r}', file=out)
    for g in rows:
        turn = '-' if g.turn is None else g.turn
        print(f'  {g.id:<20} {g.status:<8} turn {turn:<5} {g.players} '
              f'player(s)  {g.name}', file=out)
    return 0


def main(argv=None, out=None) -> int:
    out = out or sys.stdout
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('directory', help='firebase://project, or a folder of '
                                      'galaxies')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list', help='every galaxy, with its status and turn')
    c = sub.add_parser('close', help='end a galaxy, keeping it readable')
    c.add_argument('galaxy')
    c.add_argument('--reason', required=True,
                   help='shown to every player of the galaxy')
    c.add_argument('--dry-run', action='store_true')
    r = sub.add_parser('reopen', help='undo a close')
    r.add_argument('galaxy')
    r.add_argument('--dry-run', action='store_true')
    m = sub.add_parser('min-build', help='raise the oldest launcher build a '
                                         'galaxy accepts')
    m.add_argument('galaxy')
    m.add_argument('build', help='a dotted number, such as 0.4.0')
    m.add_argument('--dry-run', action='store_true')
    t = sub.add_parser('type', help='Sandbox or Unranked')
    t.add_argument('galaxy')
    t.add_argument('kind', choices=turn_store.GALAXY_TYPES)
    t.add_argument('--dry-run', action='store_true')
    p = sub.add_parser('placement', help="how a joiner's homeworld is "
                                         "placed")
    p.add_argument('galaxy')
    p.add_argument('placement', choices=icv.PLACEMENTS)
    p.add_argument('--dry-run', action='store_true')
    w = sub.add_parser('notice', help='the text a player reads before '
                                      'joining this galaxy')
    w.add_argument('galaxy')
    w.add_argument('file', nargs='?', help='a text file; its first line is '
                                           'the window heading')
    w.add_argument('--default', action='store_true',
                   help='the default notice, server/beta_notice.txt')
    w.add_argument('--dry-run', action='store_true')
    n = sub.add_parser('seat-now', help='seat the joins waiting on an opening '
                                        'turn into it')
    n.add_argument('galaxy')
    n.add_argument('--dry-run', action='store_true')
    s = sub.add_parser('start', help='register a galaxy and publish turn one')
    s.add_argument('galaxy')
    s.add_argument('--name', help='what the Galaxies page calls it')
    s.add_argument('--player', action='append', default=[],
                   help='a seat on the roster, repeatable')
    s.add_argument('--generate', help='a freshly generated galaxy capture')
    s.add_argument('--blob', help='a galaxy already holding each --player')
    s.add_argument('--turn-seconds', type=int, default=TURN_SECONDS)
    s.add_argument('--type', dest='kind', choices=turn_store.GALAXY_TYPES,
                   default=turn_store.UNRANKED)
    s.add_argument('--warn', type=int, help='missed turns before a warning')
    s.add_argument('--reclaim', type=int, help='missed turns before a reclaim')
    s.add_argument('--seat-claim', choices=SEAT_CLAIMS)
    s.add_argument('--min-build', help='the oldest launcher build that may '
                                       'play, such as 0.2.0')
    s.add_argument('--replaces', help='close this galaxy once the new one is '
                                      'published')
    s.add_argument('--reason', help='with --replaces, what its players are '
                                    'shown')
    s.add_argument('--notice', help='a text file shown before joining; the '
                                    'default notice when not given')
    s.add_argument('--dry-run', action='store_true')
    a = ap.parse_args(argv)
    try:
        directory = gd.open_directory(a.directory)
        if isinstance(directory, gd.HttpGalaxyDirectory):
            raise Refused('a galaxy is opened and closed with the '
                          'administrator\'s credentials, not through the '
                          'relay; pass firebase://project')
        if a.cmd == 'list':
            return cmd_list(directory, out)
        if a.cmd == 'close':
            close(directory, a.galaxy, a.reason, dry_run=a.dry_run, out=out)
            return 0
        if a.cmd == 'reopen':
            reopen(directory, a.galaxy, dry_run=a.dry_run, out=out)
            return 0
        if a.cmd == 'min-build':
            set_min_build(directory, a.galaxy, a.build, dry_run=a.dry_run,
                          out=out)
            return 0
        if a.cmd == 'type':
            set_type(directory, a.galaxy, a.kind, dry_run=a.dry_run, out=out)
            return 0
        if a.cmd == 'placement':
            set_placement(directory, a.galaxy, a.placement,
                          dry_run=a.dry_run, out=out)
            return 0
        if a.cmd == 'notice':
            if bool(a.file) == bool(a.default):
                raise Refused('give a notice file, or --default, and not both')
            set_notice(directory, a.galaxy, a.file, dry_run=a.dry_run,
                       out=out)
            return 0
        if a.cmd == 'seat-now':
            seat_now(directory, a.galaxy, dry_run=a.dry_run, out=out)
            return 0
        start(directory, a.galaxy, a.name, a.player, blob_path=a.blob,
              generate=a.generate, turn_seconds=a.turn_seconds, warn=a.warn,
              reclaim=a.reclaim, seat_claim=a.seat_claim,
              replaces=a.replaces, reason=a.reason, min_build=a.min_build,
              kind=a.kind, dry_run=a.dry_run, out=out, notice=a.notice)
        return 0
    except Refused as exc:
        print(f'refused: {exc}', file=out)
        return 2


if __name__ == '__main__':
    sys.exit(main())
