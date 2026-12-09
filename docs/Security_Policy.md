# Security policy

How the project protects the data in `docs/Data_Record.md` (Privacy_Checklist ICO-S-1 to ICO-S-4). The detailed assessment is the Security checklist, kept private because it maps the attack surface. The threat model and the inventories of keys, network flows and logs are in the private security model, for the same reason.

Reviewed at each release, with the checklists (REL-5), and when the data held changes. Approved by the operator: Robert, 8 December 2026.

## Who is responsible

The operator: one person, who holds the project's administrator credentials, runs the referee and decides each incident (ICO-S-3). There is no one else with access. If that changes, each person's access and duties are written here first.

## What is protected, and how

- **Players' data online.** Firestore and Storage deny players any direct read or write; only the public galaxy listing is readable (`server/beta_firestore.rules`, `server/beta_storage.rules`). Players reach their data only through the relay, which checks each request's sign-in and serves a player only their own seat, orders, notes and views.
- **Credentials and secrets.** Administrator credentials stay on the operator's machines. Secrets never go in the repository: the Google sign-in client file, the analytics API secret and key, and the code-signing settings are kept outside it. The Google sign-in client is a desktop client, so its file ships inside every launcher; Google treats a desktop client's secret as not confidential, and sign-in relies on PKCE instead. No service-account key ships, and a packaging test checks it.
- **The launcher.** Every release is signed with one identity (Release_Checklist SS-5); the updater installs an update only when the programs in it carry that signature (`updater.signature_problem`), and caps what it downloads.
- **Recovery.** Backups as `docs/Data_Record.md`, Copies; restoring as `docs/Runbook.md`.
- **Spending.** Budget alerts and an automatic stop on the project's billing (Operations_Checklist FB-KYPP).

## Incidents

Handled as `docs/Runbook.md`, Incidents: severity, who is told and when, and a written review afterwards. A breach of personal data is a severity 1 incident. Whether a regulator or the players affected must be told, and how fast, depends on the law that applies (PRIV-6): unverified, for counsel.

## Processors (ICO-S-4)

Google, through Firebase and Google Cloud, stores and processes everything held online. Its data processing terms for Google Cloud cover them; that they are accepted for project `cs-resurgence` is unverified: check the project's privacy and security settings in the console.

Google Analytics receives the site's visit data and the relay's turn events, under Google's terms for Analytics.

## Input limits

Every input a player sends reaches the project through the relay, which checks it before anything is stored. A body is size-checked before it is decoded, and a compressed one is checked again while it inflates. Every write needs a signed-in caller; an email and password account must have verified its address before it joins, submits or scans.

| Input | Size | What it must be | Count, per player |
|---|---|---|---|
| Turn submission | 1 MiB as sent; 8 MiB once inflated; 900 KiB as stored | A save of this galaxy's current turn, for the civ seated to the caller | One stands per civ per turn; a later one replaces it |
| Join request | 4 KiB | A name of 1 to 15 printable ASCII characters, with no leading or trailing space, none of `\ / : * ? " < > \|`, not ending in a full stop, and not already on the roster; a build string of up to 64 characters | One waiting request per sign-in per galaxy; a second replaces the first |
| Launcher log | 512 KiB as sent; 257 KiB once inflated; 128 characters in any other field | zlib-compressed text in base64 | 5 per sign-in per day (UTC); 100 per day for the whole project |
| Coat of arms | 256 KiB PNG; at most 256 pixels each way | A PNG, rewritten from its image chunks with every checksum and the inflated size checked; from an account seated in the galaxy | 20 per sign-in, in total |
| Scan request | 1,032 bytes (up to 256 targets) | One of the client's 8 scan types, for the caller's own civ on the current turn | 3 waiting per civ |
| Moving a guest's seats to an account | 8 KiB | The guest's ID token, beside the account's | |
| In-game message | Inside a submission | 18 rows of 64 characters and an 80-character subject, cut to that by the referee | As the submission |

The referee writes the turn notes, archives and scan answers; players read their own and write none. Across all players, the relay runs at most 10 instances and gives each request 60 seconds.

## Expensive operations

| Operation | Cost | What bounds it |
|---|---|---|
| Inflating a submission | Memory and time in the relay, and again at the referee | The sent size is checked first; the size the save claims is checked before inflating; inflation stops at 8 MiB; the store refuses more than 900 KiB compressed. |
| A turn tick | Minutes of game-client time on the referee for each galaxy turn | One client runs at a time on the referee's machine. A tick that fails is retried after 30 seconds, doubling to at most every 5 minutes, and three identical failures alert the operator. The engine loads only a save the referee rebuilt, never a player's bytes. |
| A scan | A client load on the referee for each answer | Asked only by a seated civ for the current turn; at most 3 waiting per civ; at most 256 targets; an answer is at most 1 MiB. |
| The launcher's polling | Relay requests and Firestore reads from every running launcher | The gap between turn checks is the distance to the deadline divided by 20, from 2 seconds near it to 5 minutes far from it. The galaxy list refreshes every 2 minutes, the news hourly and the update check every 6 hours. The relay serves a galaxy's public state and the galaxy list from a copy held for up to 60 seconds. The launcher reads at most 16 MiB of any answer. |

## Sessions

Sign-in is Firebase Authentication: email and password, Google, or a guest (anonymous) sign-in.

- **ID tokens** last one hour. The launcher renews each one 5 minutes before it expires, for as long as it runs.
- **Refresh tokens**, guest or account, do not expire. An account's refresh token is sealed to the Windows user with DPAPI, so a copied data folder does not log anyone in. A guest's is kept unsealed, so copying the data folder to a new install carries the guest and its seats.
- **Seats** are bound to the sign-in's uid, never to a name or a machine.
- **Many installs per account.** An account may be logged in on any number of installs, each with its own refresh token. Any of them may submit for the seat, and the latest submission before the deadline stands.
- **Revocation.** Every write checks that the sign-in is still open, so a closed account or revoked tokens are refused at once. Reads do not check, so a closed account can read its own view for up to an hour.
- **Logging out** deletes the install's tokens and does not revoke them on the server, so logging out on one PC does not log out the others. This is a recorded deviation from the Security checklist (ASVS V7.4.1).
- **Google login.** The launcher uses Google's ID token once, to sign in to Firebase, and keeps none of Google's tokens. A Firebase sign-in outlives the Google session: logging out of Google ends nothing in the game.

## Remediation time frames

Proposed by the developer; the operator confirms or changes each.

- **Known vulnerabilities in dependencies.** `release/supply_chain.py` runs `pip-audit` on every pinned dependency file at each release, and a known vulnerability stops the release until the pin is raised. One that reaches the relay is not left for the next release: fixed and the relay redeployed within 7 days of it being known (proposed), or within 2 days when it can be exploited by a request to the relay (proposed). Any other is fixed before the next release, and within 90 days at most (proposed).
- **The relay's Python runtime.** The relay runs on `python312`, whose upstream support ends in October 2028. It moves to a supported runtime by April 2028, six months before that (proposed), and the runtime's support dates are checked at each release.
- **A vulnerability reported to the project** is handled as an incident (`docs/Runbook.md`, Incidents), at the severity of what it puts at risk.
