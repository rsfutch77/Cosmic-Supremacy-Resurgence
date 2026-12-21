# Development

Everything needed to work on the project. If you only want to *play*, you do not
need any of this, see the [README](../README.md) and download a release. If you
want to help but do not write code, skip to
[Help without writing code](#help-without-writing-code).

## Project goals

1. **Understand the original client**, extract assets, map out the HTTP API it
   expects, and document game mechanics (tech tree, ship design, galaxy rules).
2. **Build a compatible server**, a Python backend that speaks the same
   protocol so the unmodified (patched for localhost) client can connect.
3. **Preserve and share**, make the findings, tools, and server code available
   so anyone who remembers the game can help bring it back.
4. **Let players steer it**, the people who play the game decide what
   gets built next. See
   [Help without writing code](#help-without-writing-code).

## Help without writing code

You don't need to be a developer to shape this project. Two things matter most,
and both happen on the

with nothing more than a GitHub account.

**Pick the next feature.** Go to the [issue tracker](https://github.com/rsfutch77/Cosmic-Supremacy-Resurgence/issues)
If one of those features matters to you, comment 
or add a 👍 reaction to an issue that already asks for it. If what you want is
not on the list, open an issue describing it.

**Make the AI play better.** The computer opponent follows a written strategy,
[STRATEGY.md](../client/dev_tools/ai_player/STRATEGY.md), organised by the four
X's: explore, expand, exploit, exterminate. Veteran knowledge of gaming strategy is the key to making a fun AI to play against.
Leave a comment or recommend a change. 

**Test the game.** Playing the game and reporting what broke, as described in the
[README](../README.md#something-went-wrong), helps just as much.

## Repository layout

```
client/                  Client EXEs and .csgalaxy pass files
  dev_tools/             Memory viewer, snapshotting, turn-driving scripts
    ai_player/           Heuristic AI that plays a full 4X game
server/                  Python stub server
  dev_tools/             Save-blob parsing and injection tools
release/                 Player-facing launcher and release build script
docs/                    This file, the plans, and the RE reports
dist/                    Build output (gitignored)
```

## Setup

Requires Windows and Python 3.10+. `setup.ps1` installs [uv](https://docs.astral.sh/uv/),
pins the interpreter from `.python-version`, and builds `server\.venv`. Nothing
is installed system-wide except uv itself.

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

Start the stub server:

```powershell
.\run_server.ps1              # port 8888, the port the patched client expects
.\run_server.ps1 -Port 9000
```

Then launch a client with a galaxy pass file. The client takes exactly one
command-line argument, the path to a `.csgalaxy`, which is all that dragging
the file onto the EXE ever did:

```powershell
client\CosmicSupremacy_TestBed.exe client\TestBedGalaxy_local.csgalaxy
```

Or run the launcher straight from the checkout, which finds `client\` instead of
a release's `game\` folder and saves you a build:

```powershell
server\.venv\Scripts\python.exe release\launcher.py
```

## The server

`server/cs_server.py` is the stub backend, plain `http.server` from the standard
library with no framework. It answers the game API the client knows how to send,
`HTTP/1.0 POST /clientinterface.php` with `Content-Type:
application/x-cosmicsupremacy` and a body of
`action=<name>&userid=<int>&passhash='<hash>'&...`. Every action and its response
format is in the [reconstruction report](CosmicSupremacy_Reconstruction_Report.md).

It also serves a small page at `GET /`, which is where the game opens a browser
on first run, and `GET /enter-demo`, which hands back
`DemoGalaxy_local.csgalaxy` as a download.

What it keeps, all under `CS_DATA_DIR`, the checkout's `server\` by default and
the release's `data\` when the launcher sets it:

| What | Where |
|------|-------|
| Save blobs | `saves\`, a `.b64`, `.body` and `.json` per save, listed in `saves\index.json`; with `CS_KEEP_CAPTURES` set (the launcher keeps 50) only that many of the newest stay, plus every file a slot names |
| Governor library | `governors\`, a `<id>.b64` per saved governor, listed in `governors\index.json` |
| Request log | `cs_server.log` |
| Civ names | `civs.json`, per userid |
| Tutorial completed | `tutorial.json`, written on `passedtutorial`; the launcher marks the Tutorial row |
| Coats of arms | `coa\<id>.png`, ids in each civ's `coas` in `civs.json` |

Both blob kinds are stored and returned verbatim, the server never parses one.
A coat of arms is an image dragged into the civ name dialog; the server keeps
the PNG the client uploads and serves it back as base64.

Multiplayer state is separate. `server/turn_store.py` holds a galaxy's turn blobs
and player submissions behind one interface with three implementations, a
directory, HTTP to the relay (or to `turn_server.py`), and Firestore plus Cloud
Storage. Its module docstring says which one a player gets and which one the
referee gets. `turn_server.py` is for testing only: it has no sign-in and no
privacy, and players reach a galaxy only through the relay.

## The three client EXEs

All three are the same 8 MB original binary with different byte patches applied.
**None of them is the pristine original**, `CosmicSupremacy.exe` is the least
modified, not unmodified. Its name is historical and misleading.

| EXE | Server target | Modified to | Used for |
|-----|---------------|-------------|----------|
| `CosmicSupremacy.exe` | `www.cosmicsupremacy.com` | skip some startup checks; still briefly shows the "analyzing system" popup | Tutorial, Demo |
| `CosmicSupremacy_TestBed.exe` | `127.0.0.1:8888` | TestBed galaxy join and load paths | TestBed galaxies |
| `CosmicSupremacy_Resurgence.exe` | `127.0.0.1:8888` | no "analyzing system" popup; works with custom turn lengths and the AI harness | Sandbox galaxy, AI harness |

A release also ships **`CosmicSupremacy_Player.exe`**, which `build.ps1` makes
from `CosmicSupremacy_TestBed.exe` under that name. It is what a served
multiplayer turn runs on, and its civ name and coat-of-arms prompt (dialog
225) opens as shipped, since the referee carries the choice. A checkout has
none and uses TestBed. A `client/CosmicSupremacy_Player.exe` left from an
older checkout is patched to hide dialog 225 and should be deleted.

**Resurgence is TestBed plus exactly 14 bytes at four sites** and nothing else,
measured by whole-file comparison. Those four are the turn-pipeline bypasses,
enumerated in the reconstruction report, and they are what let a client advance a
turn with no server. Two more used to NOP the guards on the homeworld setup
prompt, which made it come back every session however often it was confirmed;
they were restored in October 2026. So the choice of build is really the choice
of whether a client may compute a turn:

| build | ticks without a server | setup prompts | role |
|-------|------------------------|---------------|------|
| Resurgence | yes | gated as shipped | Single Player, the referee, the AI harness |
| TestBed | no | gated as shipped | - |
| Player | no | homeworld and traits until confirmed; never the name | a player's served turn |

`client/dev_tools/game_cycle.py` takes the build as a parameter
(`resolve_exe("player")`), and `server/player_turn.py` defaults players to the
player build while `server/referee.py` keeps Resurgence.

Neither Tutorial nor Demo reaches the internet, no DNS lookup for the old domain
occurs, so the `www.cosmicsupremacy.com` string above is never contacted. They
differ from each other on the local server, measured rather than assumed:

| Mode | Contacts `localhost:8888`? |
|------|----------------------------|
| Tutorial | Yes, `testconnection` at startup, one of the checks this EXE was modified to take |
| Demo | No, zero requests and zero connection attempts across a 45-second run with both loopback listeners up |

## Building a release

```powershell
powershell -ExecutionPolicy Bypass -File .\release\build.ps1
powershell -ExecutionPolicy Bypass -File .\release\build.ps1 -Version 0.2.0 -Clean
```

This freezes `release/launcher.py` into a single PyInstaller executable, stages
the player-facing folder, and zips it into `dist/`. Build dependencies live in
`release/.venv-build`, kept separate from `server/.venv` so a build never
perturbs the dev environment.

**`release/manifest.json` is the single source of truth** for what a mode is,
which EXE, which galaxy file, and whether it is shown. `build.ps1` reads it to
decide which client binaries to copy, so adding or retargeting a mode is a data
edit, not a code change.

The output is not committed: `dist/` duplicates the 8 MB client binaries already
tracked in `client/`, is regenerable from the manifest, and belongs on a GitHub
release instead of in the history.

PyInstaller emits the executable **directly into the staged folder**, so exactly
one launcher exists on disk after a build. This is deliberate: building
elsewhere and copying leaves a second, fully runnable launcher in the build tree
with no `game\` folder beside it, which fails with "Game files not found" and is
the first thing anyone double-clicks.

The build refuses to start while a launcher is running, since a live one holds
its own exe and `data\` open and the staging wipe would fail on a file lock.

Google login needs `release\google_client.json`, the Desktop OAuth client's
JSON from the Google Cloud console, which is gitignored. An unsigned build
without it warns and offers no Google login; a signed build refuses to run.

Test the result from the staged folder rather than the repo, that is the only
layout a player will ever have.

### Pre-release tests

```powershell
powershell -ExecutionPolicy Bypass -File .\release\tests\run_all.ps1
```

A few minutes. Close the launcher first, one already holding port
8888 makes the tests silently reuse it instead of exercising their own server.
The last four start and kill the real game, so leave the machine alone.

| Test | Covers |
|------|--------|
| `test_save_protocol.py` | The wire protocol against cs_server directly, no game: slot allocation from the `gameid=-1` sentinel, `savegamelist` format, blob round-trip, saving over a slot, delimiter injection in a save name |
| `test_log_send.py` | Sending the launcher's log against a local stand-in relay: when it is offered, what is sent, nothing without Send; the held-seat box during a turn |
| `test_port_and_support.py` | What holds port 8888, from command lines and then read only from whatever really holds it here (skipped when nothing does); the player code and the relay's seat refusals |
| `test_status_cycle.py <mode>` | Drives the real launcher and client: click, report running, kill, recover |
| `test_external_status.py` | The same for a client started outside the launcher, where there is no child handle |

### Release checklist

A release is cut from a version branch (`v0.1`, `v0.2`) and merged into
`main` with `--no-ff`. `main` has to be an ancestor of the version branch
before the merge, or fixes made on `main` for the last release are missing
from this one: check with `git merge-base --is-ancestor main v<major.minor>`
and merge `main` in first if it is not.

1. Set `version` in `release/manifest.json` and write
   `release/RELEASE_NOTES_v<version>.md`.
2. Merge the version branch into `main` with `--no-ff` and tag the merge
   `v<version>`. Push neither yet. Then copy what git does not carry from the
   version branch's worktree into the main checkout: `git status --ignored`
   there lists it. Keys and secrets (`release/google_client.json`,
   `release/virustotal_key.txt`) and anything edited under
   `docs/verification/private/` are the ones that matter; build output, venvs
   and logs are not.
3. Build from a clean checkout of the tag, signed: `az login`, set
   `CS_SIGN_AS_ENDPOINT`, `CS_SIGN_AS_ACCOUNT`, `CS_SIGN_AS_PROFILE` and
   `CS_SIGN_AS_DLIB`, then `build.ps1 -Version <version> -Clean`. The
   launcher's title line names the commit; one ending in `+` was built from a
   dirty tree.
4. Read the signatures back with `Get-AuthenticodeSignature`.
5. Run `release\tests\run_all.ps1`, all green, from the main checkout at the
   tag: the clean checkout has no `server\.venv`. Then
   `server\.venv\Scripts\python.exe release\supply_chain.py --out <the clean checkout>\dist\sbom`:
   pip-audit on each pinned dependency file, and a CycloneDX SBOM for each.
   A known vulnerability stops the release until the pin is raised (the
   command at the top of the file) and the build is repeated. Attach the
   SBOMs to the GitHub release.
6. Run the staged launcher, click through every visible mode, and confirm
   `data/` is created next to the launcher and both logs appear, with no
   `window:` traceback in `launcher.log`.
7. Work through `docs/verification/5 - Release_Checklist.md`. For REL-4,
   `release\vt_scan.py <zip>` sends the zip and each exe to VirusTotal; it
   publishes them, so it runs only on a build about to be released. Microsoft
   Defender gets a submission only when a detection is reported.
8. Push `main` and the tag, then `gh release create` as `build.ps1` prints
   it. The tag has to exist first: given a tag that does not, `gh` creates it
   on the default branch's head.
9. Draft a news item for the home page (a file in `site/news/`,
   `site/README.md`) and the launcher's news panel
   (`site/overrides/launcher_news.json`: `title` up to 60 characters, `date`,
   `text` up to 400, `image` a 200 by 200 square; no title and no text shows
   none), and show both before they go live: the site staged and served by
   `site/serve.py`, and the panel in the checkout launcher (`release\launcher.py`; a built one ignores it) started with
   `CS_LAUNCHER_NEWS` set to that preview's `launcher_news.json`, with a
   screenshot. Then update
   `site/overrides/download_client.php.html` with the file name, size, date
   and SHA-256, and stage and deploy the site (`site/README.md`), which
   publishes all three.
10. Restage the referee from the clean checkout of the tag, between turns.
    With the signing variables from step 3 set, run
    `server\sandbox\stage.ps1 -Store <store> -Bucket cs-resurgence.firebasestorage.app`,
    where `<store>` is the one `C:\CSReferee\stage\config.json` names. Close
    the running Windows Sandbox from its window and start
    `C:\CSReferee\referee.wsb`. Killing the sandbox processes does not stop
    the VM: it waits on a "logging off" page until someone accepts it, the old
    worker keeps running meanwhile, and a new start reattaches to it. Done
    when `C:\CSReferee\out\bootstrap.log` says `stage commit <the tag's
    commit>` with no `+`. The sandbox runs a copy of the code, so skipping
    this leaves the live referee on the last release's merge rules.
11. Deploy the relay from the clean checkout of the tag when `functions/`, or
    a file `functions/bundle.py` copies from `server/`, changed since the last
    deploy: `server\.venv\Scripts\python.exe functions\deploy.py --check`,
    then without `--check`, which runs the relay and store suites against
    the emulators first and deploys only if they pass. Firebase needs `functions\venv`; when it is
    missing or empty the deploy fails with "An unexpected error", and
    `py -3.12 -m venv functions\venv` with
    `functions\venv\Scripts\python.exe -m pip install -r functions\requirements.txt`
    builds it. `functions\requirements.txt` is pinned from
    `functions\requirements.in` by `uv pip compile`; edit the `.in` file. Done when
    `gcloud run revisions list --service relay --region us-west1 --project cs-resurgence`
    shows a revision created after the tag serving all traffic, and the
    relay's log shows signed-in requests answered 200 after it. The relay is
    deployed by hand, so skipping this leaves players on the last deploy's
    rules: v0.7.0 shipped without one.
12. For a major release (x.0.0 or a new minor, not a patch), upload the
    signed zip to the itch.io page, `borret.itch.io/cosmic-supremacy-resurgence`:
    Edit game, Upload files, then delete the old zip and keep Windows ticked.
    The launcher updates itself, so patch releases skip this. The zip is over
    the browser tool's 10 MB upload cap, so upload it by hand, or see
    `docs/verification/private/Listings_Drafts.md` for the chunked method.

The launcher and the patched clients are signed; the original
`CosmicSupremacy.exe` is not. SmartScreen can still warn while a new
signature builds reputation, which `README.txt` explains.

## Dev tools

`client/dev_tools/` reads and drives a live client by inspecting its memory:

- `ejbo_viewer.py` / `ejbo_viewer.html`, live game-state viewer
- `snapshot.py`, `checkpoint.py`, capture and restore game state
- `game_cycle.py`, `fast_turns.py`, `advance_turns.py`, drive turns
- `make_single_player_galaxy.py`, build a galaxy with the AI's designs seeded in
- `xrefs.py`, static cross-references: who calls this address, and what else does that
  caller call. Decodes `E8 rel32` and 32-bit absolute operands only, so it is blind to
  virtual dispatch; a negative result is weak evidence, a positive one is checkable.
  Validate it on a known address before trusting it on a new one
- `find_refs.py`, the runtime counterpart: who currently points at this object, searching
  every reference form (`tag-8`, `tag-12`, `tag-52`) because searching one finds a fraction
- `ai_player/`, the heuristic AI; see its [STRATEGY.md](../client/dev_tools/ai_player/STRATEGY.md)

`server/dev_tools/` works on save blobs: `save_parser.py`, `diff_saves.py`, and
the `inject_*.py` family for planting civs, designs, ships and orders.

## Reference

- [CosmicSupremacy_Reconstruction_Report.md](CosmicSupremacy_Reconstruction_Report.md), the full reverse-engineering reference
- [CosmicSupremacy_Memory_Reconstruction_Report.md](CosmicSupremacy_Memory_Reconstruction_Report.md), memory layout and structures
- [CosmicSupremacy_Stat_Tables.md](CosmicSupremacy_Stat_Tables.md), component, facility and
  formula stats from the manual, joined to the object ids the client uses
- [verification/](verification/), the verification checklists run when a change touches their
  area, and [0 - Checklist_Sources.md](verification/0%20-%20Checklist_Sources.md), the published standards
  they are built from
- [7 - Singleplayer_UI_Checklist.md](verification/7%20-%20Singleplayer_UI_Checklist.md), the human-eyes test
  pass for a release build
