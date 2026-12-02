# Mobile Companion Plan (draft, 26 November 2026)

The companion is an Android app a beta player opens to check on their empire between turns.
It reads; it gives no orders and draws no map. The first milestone ships Android only,
through Google Play's internal testing track, to invited beta players. iOS is not in it.

Milestone 1 is lists only, so the work goes into the plumbing every later screen needs:
sign-in on a phone and the phone reading the player's own view with the project's own
Python. The turn alert and the map come after.

This milestone is the first step toward the Report's §14 item **Players can play from a
phone**, and does not close it: that item is done when a player gives a turn's orders from a
phone. The look comes from the Claude Design canvas "CS Mobile Interface"
(https://claude.ai/artifact/Kg5qZ1kk8v2ZQajjynfxwL), and the art from `mobile/build_art.py`.

Unlike the release plans, this file holds its own checkboxes, because no todos exist for the
companion yet. When work starts, the items can move into the Report and this file can point at
them instead.

---

## 1. What a player can do in milestone 1

Picked for the question a player asks between turns: did the turn close, what happened, and
are my orders in.

| # | Feature | What it shows | Canvas |
|---|---|---|---|
| 1 | Sign in | The same email or Google account as the launcher | New |
| 2 | My galaxies | Each galaxy the account holds a seat in: turn, when the next one is due, whether this turn's orders are in | New |
| 3 | Turn header | On every screen: "Turn 41", "Next turn due in 5h 12m", and "Orders in" or "No orders yet" | The map's header pill |
| 4 | News | This turn's news for the player's civ, received messages included (they are news items) | Main window pages: News |
| 5 | Planets | Each owned planet: name, its place label, system, citizens, what it is producing and how far along | Main window pages: Planets |
| 6 | Ships | Each fleet and lone ship: name, condition, crew, where it is, its command, ETA | Main window pages: Ships |
| 7 | Recon | The client's Recon screen: Scouted Planets (planet, owner, system, population) and Ships In Vicinity (ship or fleet, owner, location, destination), with Ships Posing A Threat as the subset at war or neutral | Main window pages: Recon |
| 8 | Overview | Population by job, credits, reputation, and the score table | Main window pages: Overview |

The canvas's Main window pages panel becomes the app's home: it shows the five pages above
and nothing else, under the turn header.

### Left out of milestone 1

- The galaxy map, its hold-for-info card and selection bar, and everything drawn on the map
  (Radar, Map Options, Territory and Ships, Move Near).
- Everything that gives an order: the planet and ship menus, sending messages, joining a
  galaxy, end votes.
- Research, Planet View, Ship Design, Scanning, Diplomacy and Battle Calc.
- The Overview's Financial Report, corruption and science wastage, and the Ships Statistical
  Report. The client works these out on screen with the engine's formulas; serving them means
  encoding those formulas, which can wait.
- Recon's filters and its right-click scan. Milestone 1 sorts by column only.
- The turn alert, a push notification when a galaxy the player sits in publishes a new
  turn (Robert, 29 November 2026). Its work is under **The turn alert, after milestone 1**
  in §2. Until then the player opens the app to see the new turn.
- A deadline reminder ("your orders are not in and the turn closes in 2 hours"). It needs a
  scheduler, and comes after the turn alert.
- Guest players. A guest's uid lives only in that launcher's `fb_identity.json`, so a phone
  cannot sign in as it. The app tells a guest to link an email or Google account in the
  launcher first; linking keeps the uid and seats (`server/fb_auth.py`).
- iOS.

### Recon needs the client's sight rule

Scouted Planets is safe as served: a player's view already holds each planet as their
`EXSY` memory last saw it (`server/fog.py`), which is what the client's list shows, stale
values included.

Ships In Vicinity is not. The view on `main` holds every rival ship in the galaxy, and the
client hides the ones out of sight on screen (rival ships served in the original's INFO form
is parked on `archive/ship-fog`, 8ca09aa). A list built from the view alone would show the
player every rival ship, with its destination. The phone holds the same view the PC client
does, so, like the client, the summary code applies the client's sight rule before a rival
ship goes in the list, as the Report records it: each of the civ's
planets is an eye at one range, each of its ships at its scanner range (30, 50, 70 or 100),
each live system scan at twice the civ's best scanner range, and a partner's shared line of
sight counts too; a cloaked ship is reached only at a reduced range unless the eye sees
cloaks. The planet range and the cloak factor are the two values to pin down from the client
before this ships.

Both values are pinned, read from the client's code (29 November 2026), and the rule is
`sim/fog.py`'s `client_seen`:

- A planet sees as far as the best scanner its civ has researched, with no trait
  (`0x542850` takes the last of `0x4A7EC0`'s list). Tech 0, which every civ starts with,
  grants the Neutron Scanner's 30.
- A ship or fleet sees as far as the best design scanner aboard, raised by its owner's trait
  13 as a percent and rounded half away from zero (`0x5479C0`).
- A live system scan sees twice the best researched range from its sun, cloaks included.
- An eye reaches a rival group strictly inside its range (`0x4DC6D0`). A group whose every
  ship carries a cloaking device is reached only inside the range times
  `(100 - (60 + the owner's trait 12)) / 100`, or `(100 - 75) / 100` below content version
  150 (`0x516350`); a partly cloaked fleet is reached at the full range.
- The partners `0x540F30` adds are teammates in a team galaxy (setting `team` above 1), not
  treaty partners. Team sight is not modelled; no live galaxy is a team galaxy.
- A rival shows as "Ship" or "Fleet" with its owner and place. Its size and destination take
  a fleet or route scan, so the list leaves them out.

- [ ] **The sight rule in the summary code**, with a test that compares it with the client's
  seen byte (`+0x18`) on a Single Player capture: every ship the client marks seen is in the
  list, and no other.
  - [x] `fog.client_seen`, used by `summary.py`, with `sim/tests/test_client_sight.py`: each
    branch of the client's code on a small galaxy, and `d4`, where the client drew BadGuy's
    ship 662 only after GoodGuy's system scan of sun 232 (Report, 20 November 2026).
  - [x] The capture comparison (29 November 2026). The seen byte is `+0x18` of the ship's
    allocation: 1 when the local civ sees it, and 1 on every ship of its own. Each galaxy
    was loaded into the client and every rival group's byte read from memory. All agree
    with `client_seen`:
    - Eleven fixtures (`d4`, `d7`, `d9`, `cs3`, `m6`, `n2`, `a0`, `a3`, `a10`, `af0`,
      `ar1`): 27 rival groups, 9 seen.
    - `d4` with GoodGuy's ships 29.9, 30 and 30.1 from BadGuy's ship 662 (range 30): only
      the one at 29.9 is seen.
    - `d4` with a cloaked copy of design 668 on two ships, 11.9 and 12.1 from 662, and an
      uncloaked one at 20: the cloaked one at 11.9 and the uncloaked one are seen (cloak
      share 0.4).
    A partly cloaked fleet and the owner traits 12 and 13 are covered only by the
    synthetic tests, since no fixture holds them.
  - [ ] Live system scans as eyes. The view holds them as `SCSY` reports, whose layout is
    not decoded and no save here holds one. Until then a ship only a system scan reaches
    is left out of the list, which hides more than the client does, never less.

If that slips, milestone 1 ships Recon with Scouted Planets only, and Ships In Vicinity
follows.

### Layout

Landscape only, locked, at the canvas's 844 by 390 (Robert, 26 November 2026). The lists
use the canvas's panels, headers and buttons as drawn, and the map slots in later without a
second layout. A player holding the phone upright turns it to read.

---

## 2. Where the data comes from

What exists today (checked 26 November 2026):

- A phone reads nothing from Firestore or Storage directly. `server/beta_firestore.rules`
  denies everything, and `server/beta_storage.rules` allows only `public/galaxies.json`.
  Every read goes through the relay (`functions/relay.py`) with a Firebase ID token.
- The relay already answers, as JSON: the galaxy listing (`GET /`), a galaxy's turn,
  deadline, turn length, roster and status (`GET /<g>/state`), and who has submitted
  (`GET /<g>/submissions/<n>`).
- The player's own fogged turn (`GET /<g>/turn/<n>`) is a compressed engine save, not JSON.
  Planets, fleets, credits, recon memory and news exist only inside it. The Python parsers
  (`sim/load.py`, `sim/state.py`, `server/dev_tools/news.py`) read it; nothing on Android
  does. `sim/load.py` parsed the 3-civ demo galaxy (165 planets) in 0.1 s; a Galaxy One
  turn is still to be timed.
- No route tells an account which galaxies it sits in. The launcher knows from its local
  `joined.json`.
- No notification of any kind exists.

### Decided: the phone reads its own view, with the project's Python

Robert, 26 November 2026: one parser only, and no new process to run. A phone that is a
little slower to open is acceptable for that.

- The app downloads the player's own fogged view from the route the launcher already uses
  (`GET /<g>/turn/<n>`), about 120 KB per civ per turn (Report, "How it is served"). It
  keeps the view on the phone and downloads again only when `/state` shows a newer turn.
- The app runs the project's own Python on it through Pyodide (Python built for
  WebAssembly, running inside Capacitor's web view). The Python is the same code the server
  and its tests use; nothing is ported.
- `server/summary.py` is the one new piece of reading code: a view goes in, the lists for
  §1 come out. It is plain Python with no outside packages, as the parsers it calls are
  (`sim/load.py` and what it imports, about 11,000 lines, and `server/dev_tools/news.py`).
- No summary is stored anywhere and no new server process runs. The relay gains only the
  account route below.

What this costs:

- **Startup.** Pyodide's runtime adds several MB to the app and takes time to start, on top
  of the parse (0.1 s for the demo galaxy on a PC, slower on a phone). Neither is measured on
  a phone yet; the first item of work is a spike that does.
- **A fix to the reading code ships as an app update**, through the internal track, rather
  than a server restage.
- **The phone holds the whole view**, every rival ship included, as the PC client does
  today. The app hides what the client hides (the sight rule in §1); the parked ship-fog
  work on `archive/ship-fog` would close it for both clients.

Considered and set aside: a summary worker on the referee's PC writing JSON per civ per turn
(one more process to run and watch), building the summary inside the referee's tick (a
failure there sits in the tick every player waits on), building it on the relay (parsing on
Cloud Run per open, and `sim` in the function bundle), and a JavaScript port of the parser
(a second parser to keep in step). Because `summary.py` is plain Python, it can move to the
relay or a worker later unchanged if phone startup proves too slow.

### The summary

One JSON object per civ per turn, built on the phone from that civ's view only. Fields
follow the features in §1 and come from what `sim/state.py` already parses:

- `turn`, `civ`, `credits`, `reputation`, `population` (citizens by job, soldiers stationed
  on planets, crew on ships, as the Overview splits them), and `scores`, the highscore list
  as the view saves it, highest first
- `planets`: own planets with `oid`, `name`, `label` (the client's `3/1/2-1`: each
  coordinate's sector, then the planet's place in its system), `system` and `system_label`,
  `citizens`, `max`, `military`, `founded`, and `production` (`kind`, `item`, `progress`,
  `cost`, `per_turn`, `turns`)
- `ships`: each fleet, then each ship in no fleet, with `oid`, `name`, `fleet`, `ships`,
  `condition`, `speed`, `crew` and `crew_needed`, `location`, `command` in the client's
  wording, and `eta` where the order has legs to fly
- `recon.planets`: each planet in a system the civ has entered and does not own, with
  owner, system and coordinates, population, and the turn the system was last seen
- `recon.ships`: each rival ship or fleet the sight rule reaches, with owner, location,
  destination, and whether its owner is at war with or neutral to the civ
- `news`: every news item the civ holds, oldest first, as type, turn, title and text as the
  client draws them without their markup, and the ids of the objects they name

Where the client works a value out on screen (an ETA, a planet's number), the summary carries
what the client would show. A field the view does not hold is left out, never filled in.

### Server work

- [x] **The archive route checks a seat** (26 November 2026, merged into `v0.9`).
  `GET /<g>/archive/<n>` served the whole turn record to any signed-in caller the galaxy
  did not refuse. The record's `joined` entries hold each joiner's `uid` and name, and
  `refused` holds every civ's notes, which is the uid-to-civ mapping `PRIVATE_FIELDS` keeps
  out of `/state`. It now serves only a seated player, and only the lines about their own
  civ.
- [x] **`GET /_me` lists the account's seats** (27 November 2026). Underscored like
  `/_logs` and `/_guest`, so no galaxy id can take its name. For each galaxy whose `seats`
  holds the token's uid: galaxy id, name, civ, turn, deadline, turn length, status, whether
  that civ has submitted, and whether the seat was reclaimed. It names no other civ and no
  uid, and leaves out a galaxy that refuses the caller as a guest. Tested in
  `test_relay_function.py`. The launcher can use it too, in place of `joined.json`.
- [ ] **`server/summary.py`**, with the sight rule from §1, and its tests on the PC: a
  summary never names an object the civ's view does not hold, and its recon ships match the
  client's seen byte.
  - [x] The Overview and the News (27 November 2026), tested in `test_summary.py` on both
    civs' views of the turn-181 fixture. The caller names the civ: a view keeps the whole
    turn's player field, so it does not say whose view it is.
  - [x] Planets and Ships (29 November 2026). Maximum population, production a turn, a
    build's cost and turns left, speed, crew needed and ETA come from the simulator's
    formulas (`sim/economy.py`, `sim/movement.py`, `orders.cost_of`). Tested on turns 110
    and 111 of the admirals fixtures: each build gained exactly its `per_turn`, each ship
    moved exactly its `speed`, and each ETA fell by one. The Command wording and
    "Piling-Up-Wealth" are the client's own strings. Unnamed systems read "Unnamed", as the
    client writes them.
  - [x] Recon's Scouted Planets (29 November 2026), from the civ's `EXSY` memory as the
    loader reads it (`civ.seen`): owner and population as last seen, and that turn. Tested
    in `test_summary.py`: every row is a planet the civ has scouted and does not own, with
    the values its memory holds, and the list reads the same from the view as from the
    whole turn.
  - [x] Recon's Ships In Vicinity, with the sight rule.

### The turn alert, after milestone 1

Out of milestone 1 (Robert, 29 November 2026). The design stands for when it comes back:

- [ ] **Devices register for the turn alert.** `POST /_me/device` stores an FCM token under
  the uid (a new `beta_devices/<uid>` document, written by the relay only, rules unchanged).
  `DELETE` removes it on sign-out.
- [ ] **The referee worker sends the alert.** After it publishes a turn, beside its
  `public_listing.publish` call, `referee_worker.py` sends one FCM message to each seated
  uid's devices ("Turn 42 in Galaxy One") with the admin credentials it already holds. A
  failed send is logged and never fails the tick. A token FCM reports dead is removed. Added
  to the live referee's next restage (release step 10). No Cloud Function and no new
  process.
- [ ] **The app registers its token** after sign-in, adds `google-services.json` to the
  build, and removes the token on sign-out.
- [ ] **The alert opens the app** on that galaxy's News page.
- [ ] **The privacy page and the Privacy Checklist** name the FCM device token, the
  companion's first new personal data, and what it is used for.

---

## 3. The app

### Decided: Capacitor

Robert, 26 November 2026. A web UI in an Android shell.

- The canvas screens are HTML and CSS, so the panel, header, button and list styles carry
  over with the art. The launcher is already a web UI, and Robert has shipped a Capacitor
  app before.
- The same code becomes the iOS app later.
- With the map out of milestone 1, a WebView's drawing speed is not a concern; lists of a few
  hundred rows are easy for it. If the map later proves too slow, it can be one native screen
  inside the Capacitor app, without rewriting the lists.
- To watch: Google sign-in and push come through plugins, whose versions have to keep up
  with Android's and Firebase's changes. Scrolling, the back button, text sizing and TalkBack
  need handling on purpose to feel native.

Native Kotlin with Jetpack Compose was the alternative: Android's own sign-in and push
libraries and native feel, at the cost of rebuilding every canvas screen by hand and a
second app for iOS.

### App work

- [x] **A Pyodide spike first**, before any screen: a bare Capacitor app that bundles
  Pyodide and the Python modules, downloads one real view from the sandbox, and builds its
  summary. Measure on a low-end Android phone: app size, time from tap to summary on a cold
  start and a warm one, and memory. Done when the numbers are written here and Robert finds
  them acceptable; if not, `summary.py` moves to the relay or a worker (§2).
  - [x] The spike app is built (`mobile/app`, Capacitor 8.6.2, Pyodide 314.0.8, which runs
    Python 3.14 as the project does). It reads a bundled sample view rather than downloading
    one, since sign-in comes later. The sample is GoodGuy's view of turn 129 of a two-civ
    Single Player capture (`capture_live_mix_t0128`): 137 KB decoded, 40 KB in wire form.
  - [x] Measured on a PC, the Pixel 8 emulator and a Pixel 8 phone (26 November 2026),
    three cold starts on the phone. The debug APK is 11.2 MB, of which Pyodide's runtime is
    most. After a summary the emulator held 78 MB (PSS) and the phone 231 MB.

    | Step | Python on the PC | Pyodide in Node, PC | Pixel 8 emulator | Pixel 8 phone |
    |---|---|---|---|---|
    | Start Pyodide | | 1.2 s | 4.5 to 12.9 s | 2.3 to 2.5 s |
    | Import `summary.py` | 0.07 s | 0.3 s | 0.9 to 2.9 s | 0.5 s |
    | First summary of a view | 0.57 s | 0.87 s | 4.5 to 9.2 s | 1.7 to 2.1 s |
    | Same view again (cached) | 0.007 s | 0.014 s | 0.09 to 0.26 s | 0.02 to 0.04 s |
    | Tap to summary | | | | 5.3 s |

    The emulator ran a plain JavaScript loop at about half the PC's speed but Python in
    WebAssembly at a fifth to a tenth, so its numbers say little about a phone. The phone
    ran the JavaScript loop at about the PC's speed and Python at about half.
  - [x] Robert accepted the Pixel 8 numbers (29 November 2026); the summary stays on the
    phone.
  - [ ] Measured on a low-end Android phone. The Pixel 8 is a flagship; a budget phone may
    take two to three times as long.
  - [x] News titles carry the client's `<|clickable>` link marker; `summary.py` strips it,
    with the rest of the client's text markup (tooltips, icons, colours, tab widths).
  - Whatever the phone shows, the app opens on the last summary it kept and only parses when
    `/state` shows a newer turn, so the wait is once per turn, not once per open.
- [x] **The project lives in `mobile/app`**, with `mobile/bundle_app.py` beside
  `mobile/build_art.py`. It copies in the cut art, the Pyodide runtime and the Python modules
  `summary.py` needs, and writes the app's `config.json` (relay, sign-in endpoints, version)
  and `words.json` (the launcher's sign-in wording from `fb_auth.SAID`). `--dev` points the
  app at `mobile/dev_relay.py`. The art is the original client's, which Erwin cleared for use
  (19 November 2026).
- [x] **Pyodide ships inside the app**, at a pinned version, never loaded from a CDN, so the
  app works on a poor connection and runs the code it was tested with. It starts once per
  app launch, in a Web Worker (`www/worker.js`), so the screens never wait on it.
- [x] **Network calls through Capacitor's native HTTP**, not the web view's `fetch`. The
  Storage bucket's CORS list (`server/beta_storage_cors.json`) names only the website, so the
  signed-URL download of a view would be refused from the app's own origin; native HTTP is
  not subject to CORS, and leaves the bucket's list as it is. The app stops at the relay's
  redirect, checks the host is Storage, and fetches it without the token, as the launcher
  does (`turn_store._drop_auth_on_redirect`).
- [x] **A relay on the PC for testing**, `mobile/dev_relay.py`: the relay against the
  Firebase emulators, with two galaxies from the turn-181 fixture and a test account seated
  in both, reached from a phone over `adb reverse`. Debug builds allow plain HTTP to the
  phone's own 127.0.0.1 only; release builds keep HTTPS only.
- [ ] **A bundled font close to Tahoma.** Tahoma itself cannot ship; pick an openly licensed
  face with close metrics and check the canvas styles with it.
- [x] **Sharper icons for phone screens**, from the Report's §14 item, for the page buttons
  and list rows (`app_*.png` in `mobile/build_art.py`). Ships is the client's shuttle
  (`SHIPSHUTTLE`), as on its Ships page button; Recon and the Overview's rows are smoothed
  with Scale2x; News and Planets keep the client's square pixels (Robert's choice).
- [x] **The app's launcher icon and splash from the original game's art**, before milestone 1
  ships: the exe's own icon, as the desktop launcher shows it, with its light bevel on the
  top and left shaded into the sky (`mobile/build_launcher_art.py`, written into the Android
  project). The splash sets it on the game's starfield, and Android 12 and later draw it on
  the icon's sky colour.
- [ ] **Sign in** with email and password (Identity Toolkit, as the launcher does) and with
  Google through Android's Credential Manager. The refresh token is kept in Android's
  encrypted storage.
  - [x] Email and password, with a password reset link. The refresh token is sealed by the
    app's own `TokenStore` plugin with an AES key held in the Android Keystore; the ID token
    stays in memory. Sign-out forgets the token and every kept summary.
  - [x] Google, through Android's Credential Manager (`GoogleSignIn.java`): it returns an ID
    token for the project's Web client, which `signInWithIdp` trades for the account, as the
    launcher's `log_in_google` does. A Google login whose email already has an account lands
    in it with its seats (checked on the Pixel 8, 28 November 2026). Log out forgets the
    chosen Google account. There is no guest to link, so a Google account new to the project
    gets an account with no seats.
- [x] **My galaxies**, from `GET /_me`. With one galaxy, it opens straight to its pages.
- [x] **The pages panel** with News, Planets, Ships, Recon and Overview, under the turn
  header, in the canvas's look. Recon shows disabled until step 6.
  The header and the galaxy list come from `/_me`, which carries the turn, the deadline and
  whether the orders are in, so the app makes no `/state` call.
- [x] **The five pages**, each a sortable list in the client's column order and wording.
  News and Overview came with the app shell, and Recon with step 6.
  - [x] Planets (Name, System, Population, Current Production) and Ships (Name, Condition,
    Crew, Location, Command, ETA), 29 November 2026. A tap on a header sorts by it and a
    second tap reverses. An unnamed planet shows its label, and an undermanned ship's crew
    is red, as in the client.
- [x] **Pull to refresh** on every screen, and a "Turn 41 is the latest" line when nothing
  is new. The relay may serve `/state` up to 60 s old, so a refresh right after a tick can
  lag by that much. On a galaxy's pages a pull does what Refresh does, and one made while a
  check runs waits on that check; on Your galaxies it asks `/_me` again.
- [ ] **Errors in the launcher's words**: unverified email, galaxy refuses guests, no seat,
  relay down, and a view the summary code cannot read (with the app's version, so the report
  names the build).

### Not decided by this plan

- App Check with Play Integrity. The relay has no App Check today (Operations Checklist,
  still open), and the companion does not need it to work. Worth deciding before a public
  release.
- Crash reports. Play Console's Android vitals cover the beta; Crashlytics can wait.

---

## 4. Releasing on Android to beta players

Google Play's rules below were checked against Google's help pages on 26 November 2026.
Play changes them often; check each one in Play Console before relying on it.

### The developer account

Robert has a personal Play developer account, and FPS LLC may own the app later.

- **Starting on the personal account works for the beta.** A personal account created after
  13 November 2023 must run a closed test with at least 12 testers opted in for 14 days in a
  row before it can apply for production. That gates a public release only; internal testing
  is open from day one.
- **Moving the app to FPS LLC later is possible.** Play Console has an app transfer: both
  accounts must be registered and active, Google reviews the request (its help page says
  within about two business days), and the app keeps its id, users, ratings, reviews and
  statistics. The LLC needs an organization account of its own, which asks for a D-U-N-S
  number, and that can take weeks to issue.
- **What to check before choosing when to move:** whether the app signing key moves with
  the app under Play App Signing (expected, not confirmed here), and whether an organization
  account is exempt from the 12-tester rule (reported by secondary sources, not Google's
  page). If it is, moving before the first public release would skip that test.
- The store listing shows the owning account's developer name, so testers see the personal
  name until a transfer.

### One-time setup

- [x] **The application id** is `com.cosmicresurgence.companion`, the package name in Play
  and Firebase. It can never change, and it moves unchanged in a transfer, so it does not
  name the person or the LLC.
- [x] **Play App Signing.** Google holds the app signing key; we keep an upload key. The
  upload keystore and `upload.properties` live in `%USERPROFILE%\.cs-companion\`, outside
  the repo; `build.gradle` reads them (`CS_UPLOAD_PROPERTIES` names another place), and
  `npm run aab` builds the signed bundle.
- [x] **Firebase registration.** The Android app is in project `cs-resurgence` with four
  SHA-1s: the debug key, the upload key, and both of Play's app signing keys, the current
  quantum-ready one and the previous one. Play signs each build with both, and Google's
  sign-in check matched the previous key on a Pixel 8 on Android 17, so a Play build fails
  Google sign-in ("Logging in was cancelled", `UNREGISTERED_ON_API_CONSOLE` in logcat)
  unless that key is registered. A key Play adds later goes in too. Each SHA-1 has its
  Android OAuth client. The app asks Google for a token for the project's Web client
  (`GOOGLE_WEB_CLIENT` in `bundle_app.py`).
- [ ] **The Operations Checklist's mobile Firebase items** (**FB-A-6** and its neighbours)
  are N/A today; they become live, edited in `build_ops_checklist.py`.
- [x] **Target API level 36** (Android 16). Google requires it for new apps and updates
  from 31 August 2026.

### The internal testing track

Internal testing fits a private beta: up to 100 testers, added by email or through a Google
Group, and builds reach testers quickly. Google's help pages say an app that is only on the
internal track is exempt from the Data safety form. Play Console still lists the other
declarations it wants before the first rollout (privacy policy, app access with a sign-in
testers and reviewers can use, ads, content rating, target audience); fill in what it asks.

- [ ] **Privacy policy URL**: the Privacy section of the site's terms page
  (`support_terms.php.html#privacy`). Milestone 1 collects nothing the launcher does not; the
  FCM device token arrives with the turn alert.
- [ ] **Target audience 13 and up**, as decided under **PRIV-1**.
- [x] **The beta testers** are Play Console email lists on the internal track: "Internal"
  (2) and "CSResurgence Testers" (1), 29 November 2026. "Alpha Testers" belongs to another
  game and stays off. Each tester opens the track's opt-in link once, then installs from
  Play as usual and gets updates the same way.
  - [ ] A Google Group in place of the lists, when the beta grows: players ask to join, the
    operator adds them, and the group sits outside the developer account, so it carries over
    a transfer.
  - [ ] The closed test that unlocks production (12 testers opted in for 14 days in a row on
    a personal account) waits for that bigger group. It needs Google's review, the store
    listing and the declarations, which internal testing does not.
- [x] **Version numbers**: `versionCode` rises with every upload; `versionName` is the
  companion's own, separate from the launcher's, and matches `package.json`. Milestone 1
  ships as 0.6.0, versionCode 6, with its notes in `mobile/RELEASE_NOTES_0.6.0.txt`.

### The other way: Firebase App Distribution

Builds go to testers by email without Play, and testers sideload them through the App Tester
app. Quicker for the first two or three builds while the Play listing is set up. Testers
must allow installs from an unknown source, and updates do not arrive on their own.

### Each release

1. Bump `versionCode` and `versionName`.
2. Build the signed app bundle (`.aab`) with the upload key.
3. Upload it to the internal track, with notes in the launcher's release-note style.
4. Install it from Play on one phone and sign in with a beta account on the sandbox galaxy.
5. Roll out to the group.

---

## 5. Order of work

1. The archive route fix, alone, since it stands on its own.
2. The Pyodide spike, and Robert's call on its numbers.
3. `GET /_me`, and `summary.py` with Overview and News only. Done 27 November 2026.
4. The app shell: sign in, My galaxies, the pages panel, Overview and News. Installed from
   the internal track on one phone; this proves the account, signing, Firebase, relay and
   Pyodide path end to end, which is the point of the milestone.
   - [x] Built, and run on a Pixel 8 against `dev_relay.py` (27 November 2026): sign-in, the
     galaxy list, the turn header, News with a battle report, the Overview, a new turn
     picked up by Refresh, back walking the screens, and the sign-in kept across a restart.
     A first summary takes about 3.4 s there, in the worker.
   - [x] The relay with `/_me` deployed from `v0.9` (28 November 2026), then the app built
     without `--dev` and signed in on the Pixel 8 with a launcher account: The Sandbox at
     turn 245 and Galaxy One at turn 0 list, and both show News and the Overview from the
     live views. An ended login now goes to the login screen instead of leaving the kept
     galaxies up, and a new sign-in clears what was kept for an earlier account.
   - [x] The Sandbox's highscore row for the player reads `tmog66-` where the seat says
     `tmog66`. A highscore row holds the civ name chosen in dialog 225, not the player name,
     and the client's Highscores page shows `tmog66-` too (Robert, 1 December 2026).
   - [x] Play Console: the app created under the final application id, an upload key, and
     a signed `.aab` (versionCode 1, 0.1.0) on the internal track (28 November 2026).
     Installed from Play on the Pixel 8, it signs in and loads both galaxies.
   - [x] Google sign-in, after the app is registered in Firebase with three SHA-1s (§4).
     Checked on a debug build, then on 0.2.0 (versionCode 2) installed from the internal track.
   - [x] Pull to refresh, beside the Refresh button and the check when the app returns to
     the screen. Checked on the Pixel 8 against the live galaxies (29 November 2026): Your
     galaxies, Galaxy One at turn 13 and The Sandbox at turn 254, including a pull during
     the page's first read.
5. Planets and Ships.
   - [x] `summary.py` and its tests, and both pages in the app (29 November 2026).
   - [x] Checked on the Pixel 8 against the live galaxies with a 0.3.0 debug build (29
     November 2026): The Sandbox at turn 251 lists its planets and five scouts with their
     commands and ETAs, Galaxy One at turn 7 shows the homeworld's Farm at 220 / 400 with 3
     turns left, and a tap on ETA sorts the ships.
   - [x] Compared with the client's own Planets and Ships pages (1 December 2026). The
     summary of the file the client loaded for The Sandbox's turn 263 matches its screens on
     all 34 planets (population, maximum, build, turns left) and 36 ships (speed, ETA). A
     fully paid build reads "Complete in 1 turn", as the app's 1 turn. On turn 264 the Pixel
     shows the summary of the launcher's served file on every row. Fixed from the client:
     - A new order's id is where the ship sets out from, so the command named the origin
       (a colony ship at the HQ read "Colonizing tmog66's HQ"). The order's point now
       names the target.
     - Crew reads crew over the chassis's seats (1 / 2, 2 / 3), as the client's column does.
     - Production reads "Wealth", as the client's Planets list writes it.
     - The soldiers' count shows in brackets on every planet, "(0)" too.
     - The Ships page's first Command item is where a ship set out from; the app's Location
       says where it is now, which the client has no column for. Left as it is.
   - [x] On turn 263 the Pixel showed The Sandbox as it stood three turns earlier (scouts
     three turns farther out, 416 credits and 35 ships where the turn held 202 and 36),
     under the heading "Turn 263". The relay served the right copy; the app never read it.
     The galaxy list marks every galaxy checked, and a galaxy opened within the next
     minute skipped its read whenever any page was kept, even one from an earlier turn.
     0.6.1 on the Pixel showed it again on turn 268, titled "News: tmog66 (turn 264)".
     A recent check now skips the read only when the kept page is the seat row's turn;
     on the emulator, a galaxy reopened after the list showed turn 183 fetched 183.
   - [x] 0.6.1 (versionCode 7) checked on the Pixel 8 emulator (1 December 2026), with
     `dev_relay.py` serving the client's turn-263 file of The Sandbox as tmog66 and Beta:
     all 34 planets and 36 ships read as the summary does, the colony ship at the HQ reads
     "Colonizing Planet (1/1/1-3)", and a published file of turn 263 under turn 266 shows
     "The game server sent turn 263 for turn 266" with the kept page titled "(turn 265)".
     The signed bundle is built; `mobile/RELEASE_NOTES_0.6.1.txt` holds its notes.
   - [x] 0.6.1 (versionCode 7) published to internal testers (1 December 2026). Play's
     one warning is the missing deobfuscation file; the app has no R8.
   - [x] 0.6.1 installed from Play on the Pixel (1 December 2026). The Sandbox turn 268
     reads after Refresh: 812 credits, 34 planets, 41 ships, 648 citizens.
   - [x] 0.6.2 (versionCode 8) published to internal testers with the skipped-read fix
     (1 December 2026); `mobile/RELEASE_NOTES_0.6.2.txt` holds its notes.
   - [x] 0.6.2 installed from Play on the Pixel, and a galaxy opened from the list after a
     new turn reads that turn without Refresh (1 December 2026). With turn 268 kept, The
     Sandbox opened from a list showing 269 read "News: tmog66 (turn 268)" and "Reading
     turn 269", then turn 269 in 8 s: 778 credits, 35 planets, 40 ships, 653 citizens.
6. Recon: Scouted Planets, then Ships In Vicinity once the sight rule passes its capture
   test.
   - [x] Scouted Planets (Planet, Owner, System, Population, with the turn last seen under
     the population, since a phone has no tooltip), checked on the Pixel 8 with a 0.4.0
     debug build on The Sandbox's turn 251 (29 November 2026). The client's Space, Food,
     Production, Science and Resource columns are left out for width.
   - [x] Ships In Vicinity (Ship/Fleet, Owner, Location) and Ships Posing A Threat (the
     ships at war or neutral: where each is, with the distance to the nearest of the civ's
     planets and ships under it). The capture comparison passes. Checked on the Pixel 8
     emulator with a 0.5.0 dev build on `dev_relay.py --fixture unruled\tw1.b64`, a galaxy
     at war, as both civs (29 November 2026). There a threat first showed only the nearest
     planet or ship of the civ's, which read as the rival's own place; it now shows the
     rival's location. The fixed build on the Pixel 8 shows both live galaxies' Recon,
     but neither has a rival ship in range, so the ship rows are seen only on the emulator.
7. Icons, in milestone 1 (Robert, 29 November 2026): the launcher icon and splash from the
   original game's art, and sharper icons for the page buttons and list rows (§3, App work).
   - [x] Checked on the Pixel 8 with a 0.5.0 debug build (29 November 2026): the page
     buttons and the Overview's rows, the launcher icon in the app drawer, and the splash.
8. Upload the finished milestone to the internal track and invite the beta group. Builds
   between 0.2.0 and then are checked as debug builds on the Pixel 8; step 4 proved the
   track (Robert, 29 November 2026).
   - [x] 0.6.0 (versionCode 6) on the internal track, to the "Internal" and "CSResurgence
     Testers" lists (29 November 2026). Play's one warning is the missing deobfuscation
     file, which does not apply while the build is not minified.
   - [x] Installed from Play on the Pixel 8 and signed in on The Sandbox (release step 4),
     29 November 2026. The debug build had to be uninstalled first, since Play signs with its
     own key, and Play served 0.2.0 for about four minutes before it offered 0.6.0. News,
     Planets, Ships and Recon load at turn 254; Recon lists an Elder Race ship in vicinity
     and as a threat, "Orbiting (1/1/1-5)" with "22 from (1/1/1-2)" under it.
     The ship is a newly built one (Robert); the 0.5.0 build showed none earlier that day.
   - [ ] The CSResurgence tester has the opt-in link and has installed it.

Milestone 1 is done when a beta player installs the companion from Play's internal track,
signs in with their launcher account, sees the sandbox galaxy's turn and whether their orders
are in, and reads their news, planets, ships, recon and overview.

---

## 6. Checklists that change

- Operations Checklist: the mobile Firebase items (**FB-A-6** and its neighbours) move from
  N/A to open (edit `build_ops_checklist.py`).
- Multiplayer Checklist: **GAG-Vis-I5** (screen reader support on mobile) stops being N/A.
- Privacy Checklist: with the turn alert, the FCM device token is new personal data, and the
  privacy page says so.
