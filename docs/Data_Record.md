# Record of personal data

What the project holds about players and site visitors: what, where, why, for how long, and who can see it (Privacy_Checklist PRIV-2, ICO-C-1 and ICO-C-2). The privacy page (`site/overrides/support_terms.php.html`, Privacy) is written from this record. When the code changes what is kept, change this record and the page together.

Read from the code and the live project on 8 December 2026. `data_request.py find` reads every row marked *per player* for one sign-in (PRIV-4).

"The operator" is whoever runs the project with its Firebase administrator credentials. Google Cloud and Firebase store everything held online, as processors (ICO-S-4).

## Held online, in project `cs-resurgence`

| What | Where | Why | How long | Who sees it |
|---|---|---|---|---|
| Sign-in id (uid), email, sign-in providers, account dates; for a Google login, the Google account id and email. Google logins made before v1.0 also hold the Google name and photo link, which the launcher asked for and never used (*per player*) | Firebase Authentication | To log in, to send account emails, and to tie seats to a player | Until the player asks for deletion; no expiry | The player; the operator |
| Password | Firebase Authentication, hashed | To log in | As the account | Nobody; the project never reads it |
| Seat: uid to civ, sign-in provider, seat moves, join record (*per player*) | Firestore, each galaxy's document | To serve each player their own civ | As the galaxy; no expiry | The operator; the player through the launcher |
| Player and civ names, the names a player gives things in the game | Firestore and Storage: the galaxy document, every turn, view and archive record | The game itself | As the galaxy; no expiry | Other players in the galaxy, as the game shows them; the operator |
| In-game messages | Storage: turn blobs and views of the sender and recipients; the archive | The game itself | As the galaxy; no expiry | Sender, recipients, the operator |
| Orders a player sends for a turn (*per player*) | Firestore `submissions` | To close the turn and check it afterwards | The last 18 turns, pruned at each publish (`SUBMISSION_TURNS_KEPT`); a closed galaxy keeps its last 18 | The operator |
| Turns set aside by a restore (`rewind_galaxy.py`) | Storage, the galaxy's `rewound/` | To undo a restore | No expiry | The operator |
| The referee's notes to a player (*per player*) | Firestore `notes` | To tell a player which orders were refused | As the submissions | The player; the operator |
| Join requests and their answers (*per player*) | Firestore `joins`, `joins_done` | To seat a player | No expiry | The operator |
| Warnings, mutes, blocks, removed content | Firestore, the galaxy's state fields | Moderation (`docs/Runbook.md`) | As the galaxy; no expiry | The operator |
| Penalty history: each penalty's galaxy, civ, kind and reason (*per player*) | Firestore `beta_penalties`, keyed by uid (`penalty_tool.py`) | So a player's history follows them across galaxies | Until the player asks for deletion; no expiry | The operator; never served |
| Coats of arms: the uploaded picture, the owner record (*per player*) | Firestore `beta_arms`, `beta_arms_owners` | The player's emblem in a galaxy | No expiry | Approved ones, the players in that galaxy; all, the operator |
| Fame: totals per account (*per player*) | Firestore `beta_fame` | Ranking across galaxies | No expiry | Players, as the game shows it; the operator |
| Launcher logs a player sends (*per player*) | Firestore `beta_logs` | To fix problems | 14 days (`LOG_KEEP_DAYS`, TTL policy active) | The operator |
| How many logs each uid, and all guests together, sent today | Firestore `beta_log_quota` | To limit uploads | 2 days (`LOG_QUOTA_KEEP_DAYS`, TTL policy active) | The operator |
| IP address, time and path of each request | Cloud Logging, `_Default` bucket (the relay's request logs) | Google records it; the operator reads it when something fails | 30 days | The operator; Google |
| A line for each write the relay accepts and each request it refuses: route, status and player code (*per player*) | Cloud Logging, `_Default` bucket | To find abuse and trace what changed a galaxy | 30 days | The operator; Google |
| A `turn_submitted` event: the turn number and a keyed hash of the uid (the key is in the relay's environment) | Google Analytics, sent by the relay | To count active players | Event data 2 months; the hashed id 14 months after the player's last turn (Analytics data retention, read 8 December 2026) | The operator; Google |

## Held by the website

| What | Where | Why | How long | Who sees it |
|---|---|---|---|---|
| Pages viewed, scrolling, clicks and downloads, referrer, browser and device, rough location; outside the EEA, UK and Switzerland a `_ga` cookie | Google Analytics, stream `G-K0M04EEN4W` | To count visits | Event data 2 months; the visitor's cookie id 14 months after the last visit (as above) | The operator; Google |
| IP address of each request | Firebase Hosting and Storage (the galaxy listing) | Google records it | Unverified: Hosting and Storage request logs are not routed to Cloud Logging by default | Google |

## Copies

| What | Where | How long |
|---|---|---|
| Firestore, everything above that is in Firestore, logs included | Point-in-time recovery | 7 days |
| The same | Firestore scheduled backups | Daily ones 14 days, weekly ones 98 days |
| Storage objects deleted or overwritten | Storage soft delete | 7 days |
| Firestore and Storage, without the logs and the standby bundle | The operator's PC, `D:\Backups\CSBackup` (`offsite_backup.py`) | 14 days |

So a deleted log, seat or account record in Firestore can still be restored from a weekly backup for up to 98 days. Firebase Authentication is not in these backups.

## Held on a player's PC

In the launcher's `data\` folder, or `%LOCALAPPDATA%` when that folder cannot be written. Nothing here leaves the PC unless the player sends a log.

| What | File |
|---|---|
| Player name | `identity.json` |
| The guest sign-in and its refresh token | `fb_identity.json` |
| The account login, sealed to the Windows user | `fb_account.json` |
| Galaxies joined | `joined.json` |
| The launcher's log, and the redacted copy shown before sending | `launcher.log`, `launcher-redacted.log` |
| References of the last 5 logs sent | `log_refs.json` |
| Saved games and captured turns (the last 50 captures) | the save and capture folders |

The game client writes its settings to `HKCU\Software\CosmicSupremacy`.

## Held on the referee's PC

| What | Where | How long |
|---|---|---|
| The referee's log: player and civ names, turn numbers, refusals | `C:\CSReferee\out`, `referee_worker.log` | The current file and 5 older ones, 4 MB each, rotated |
| Working copies of turns while a tick runs | the worker's work directory | Overwritten each tick |
| The nightly backup | `D:\Backups\CSBackup` | 14 days |

## Protection

How each class of data is kept: whether it may be written to a log, how it is encrypted, and what keeps it from being changed. Everything online travels over TLS and Google encrypts it at rest. The referee's PC has no disk encryption until the referee moves to a cloud VM.

| Class | Logged | Encrypted | Integrity |
|---|---|---|---|
| Secrets: ID and refresh tokens, the referee's service account key, the analytics secret and key | Never. The launcher replaces tokens and signed-URL signatures with `<token>`; the relay logs no headers or bodies | An account's refresh token is sealed to the Windows user with DPAPI; the guest's is not. The key file sits on the referee's PC, read-only in the sandbox. The relay's secrets are environment variables on Cloud Run | Firebase signs every ID token and the relay checks the signature, and revocation on every write |
| Account identity: uid, email, sign-in provider | The relay logs the 8-character player code, never the uid or email; the launcher's log replaces emails with `<email>` | Google at rest | Only Firebase Authentication changes it; the relay records the provider from a verified token |
| What players make: names, orders, messages, notes, coats of arms | Civ and player names in the referee's log; never order or message contents | Google at rest; the nightly copy on D: is not encrypted | A submission is stored only through the relay's seat check; the referee rebuilds every turn from parsed orders, and the galaxy document keeps the current turn's hash |
| Sent launcher logs | Not logged again; the operator reads them with `log_tool.py` | Google at rest | Written once by the relay, never served back, deleted after 14 days |
| Request metadata: IP address, time, path | Only in Google's request logs | Google at rest | Written by Google |
| Analytics | A keyed hash of the uid, never the uid | Google at rest | Written by the relay alone |

## Lawful bases

The basis the project relies on for each use (ICO-C-3), under UK GDPR Article 6(1). Consent is not relied on (ICO-C-4). Checked against the ICO's guidance on contract, legitimate interests and children's information (10 December 2026): for a player under 18 contract needs the competence to enter one, and where that is in doubt the ICO points to legitimate interests, so that is the fallback below. The privacy page states each basis and the right to object. Counsel's review is PRIV-8.

| Use | Basis |
|---|---|
| Sign-in, seats, names, messages, orders, notes, join requests, coats of arms, Fame: running the galaxy the player asked to join | Contract, (b); legitimate interests, (f), for a player not competent to enter a contract |
| Account email: logging in and account emails, for a player who chose an account | Contract, (b) |
| Moderation records and penalty history | Legitimate interests, (f): keeping galaxies fair and safe |
| Launcher logs the player sends | Legitimate interests, (f): fixing faults the player reports |
| Request logs with IP addresses, backups | Legitimate interests, (f): security and recovery |
| Site analytics and the relay's turn events | Legitimate interests, (f): knowing how many people visit and play |

The legitimate interests test for each is in `docs/DPIA.md`, section 5 (ICO-C-8).

## Outside the project

Requests for data or deletion arrive as private messages to an admin of the Cosmic Supremacy Facebook group, which Meta holds under its own terms. The daily coat-of-arms reminder is an email to the operator naming upload ids, not players.

## Open

- [x] The privacy page says a sent log is deleted after 14 days and that backups hold a copy of anything deleted for up to 98 (Robert, 8 December 2026).
- [x] The privacy page names coats of arms and Fame.
- [x] Accounts, seats, join requests, coats of arms and Fame are kept until the player asks for deletion; a galaxy's turns, `rewound/` included, as long as the galaxy. No inactivity expiry (Robert, 8 December 2026).
- [x] Which profile fields Firebase keeps for a Google login: the Google account id, email, name and photo link (read from the 10 Google accounts, 8 December 2026). The launcher no longer asks Google for the name and photo (v1.0); the old ones stay on those accounts.
- [x] Google Analytics' data retention: event data 2 months, user data 14 months, reset on new activity (read 8 December 2026). The privacy page says both (Robert, 8 December 2026).
