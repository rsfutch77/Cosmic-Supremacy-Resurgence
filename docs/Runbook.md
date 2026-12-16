# Runbook

What the operator does by hand, written so someone else can do it. Commands run from `server\dev_tools` with the server venv and the operator's Firebase credentials.

Every tool below takes `--help`, and its docstring says more than this page does. A tool that writes reads the value back and prints it; check that it says what you meant.

## Incidents

An incident is anything that stops players playing or puts a galaxy's data at risk. The operator acts on it; there is no one else on call.

| Severity | What | Act |
|----------|------|-----|
| 1 | A galaxy stalled, a turn lost or wrong, or data at risk | At once. Players told within the hour. |
| 2 | A feature broken for everyone, with turns still closing | The same day. Players told if it lasts past a turn. |
| 3 | A problem for one player | Answered through the report channel. |

Players are told in the launcher's news panel (`site/overrides/launcher_news.json`, live once the site is deployed, `site/README.md`) and in the Facebook group: what is wrong, which galaxies, and when the next update comes. A galaxy that must stop for a while is closed with a reason, which the launcher shows on its row; `reopen` resumes it.

Every severity 1, and any severity 2 that lasted past a turn, gets a short written review in `docs/verification/private/Postmortems.md`: what happened, when, why, what fixed it, and what changes so it does not happen again.

### How the operator hears of one

- An email when a galaxy's turn is overdue by more than a turn length, or the relay is down (the `/_health` uptime check).
- An email when the referee fails the same way three times in a row on a turn (the `referee-repeat` log alert).
- The operator page marks itself stale.

### When the referee's PC is down

The relay and the galaxies are in Firebase, so players keep sending turns while the referee is off; nothing is lost. A turn whose deadline passes is closed when the referee comes back, at once and only that one turn, and the clock restarts from then.

| Case | What happens | Do |
|------|--------------|----|
| Windows Update or another reboot | The sandbox starts again when the operator logs on (its logon task) and closes any overdue turn. A PC left at the sign-in screen runs no referee. | Check `C:\CSReferee\out\bootstrap.log` after the reboot. |
| Power or internet lost for less than a turn | Turns close late, when it is back. | Nothing; tell players if a turn closes more than an hour late. |
| Down longer, or the operator away | Every galaxy waits. | Start the standby VM (`server/standby/standby_vm.py up --home-is-down`, from any computer or Cloud Shell), and tell players. `down` when home is back, between turns. |

The standby runs the bundle that `standby_vm.py prepare` uploaded last, so run `prepare` after every restage, and before travelling.

### A turn that will not process

The `referee-repeat` email names the galaxy and the failure. The referee keeps retrying, up to every 5 minutes, and the galaxy waits.

1. Read the failure on the operator page and in `C:\CSReferee\out`. A failure in Firebase or the sandbox is not a player's turn; fix that instead.
2. `python submission_tool.py firebase://cs-resurgence/<id> list` names who submitted. If the failure names a civ, start with that civ.
3. Keep its submission for the developer: `save <civ> <civ>.b64`.
4. `hold <civ>`. The referee leaves that submission out on its next try; the player's empire stands still for the turn, and their note says an admin dropped it. Nothing is deleted.
5. If the next try still fails, `release <civ>` and hold the next one. More than two holds means the cause is not a submission; close the galaxy with a reason (Closing a galaxy) and ask the developer.
6. Tell the held player in the Facebook group, and send the saved file to the developer.

### Stopping every player at once

When the relay or players' sign-ins may be compromised, close the relay to everyone:

    gcloud run services remove-iam-policy-binding relay --region us-west1 --project cs-resurgence --member=allUsers --role=roles/run.invoker

Cloud Run then refuses every request, `/_health` too, so the uptime email fires. The referee reads Firestore and Storage directly and would keep closing turns, so close each galaxy as well (Closing a galaxy). `add-iam-policy-binding` with the same arguments opens it again. One player is stopped with `penalty_tool.py close` (Moderation and penalties).

## Starting a galaxy

1. Start a new Single Player game on the Resurgence client and save it at once. The save is a `.b64` file in the data directory's `saves\` folder (`docs/DEVELOPMENT.md`, What it keeps); copy the newest one as `fresh.b64`.
2. Check the start without writing it:
   `python galaxy_tool.py firebase://cs-resurgence start <id> --name "<Name>" --generate fresh.b64 --type sandbox --dry-run`.
   Add `--player <name>` for each player seated from the start, or `--seat-claim first-use` for a galaxy that players join from the launcher. `--replaces <old id>` closes the old galaxy once the new one is published.
3. Run it without `--dry-run`. The galaxy gets the default notice players read before joining (`server/beta_notice.txt`); `--notice <file>` gives it its own, and `python galaxy_tool.py firebase://cs-resurgence notice <id> <file>` changes it later, with no release. A launcher shows the notice's first line as the window heading.
4. The live referee watches `firebase://cs-resurgence/*`, so it picks the galaxy up at its next listing. Check the operator page shows it, and the launcher's Galaxies list.

## Closing a galaxy

1. `python galaxy_tool.py firebase://cs-resurgence close <id> --reason "<what players are told>"`. The reason is shown to players in the launcher, so write it as a sentence to them.
2. Nothing is deleted: turns, the archive and the replay still read, and submissions are refused. `reopen <id>` undoes it.

## Restoring a galaxy to an earlier turn

1. Pick the turn from the archive (the operator page lists each turn's hash).
2. Close the galaxy with a reason (Closing a galaxy, below), so the referee and the relay leave it alone, and tell players.
3. Restore into an empty folder: `python restore_galaxy.py firebase://cs-resurgence/<id> ..\..\restore\<id> --turn <N>`. It reads the live galaxy and writes nothing to it.
4. Check the copy: the operator page against the folder, and a launcher pointed at it.
5. Decide what happens to the orders players sent for turn N. With `--keep-orders` the referee closes N again on them, which is the choice when the turn after N came out wrong. Without it, players play N again.
6. Put the copy back over the live galaxy: `python rewind_galaxy.py firebase://cs-resurgence/<id> ..\..\restore\<id> --dry-run`, then without `--dry-run`. The turns after N, and the orders, notes and archive records it drops, move to the galaxy's `rewound/<date-time>/` in Storage; nothing is deleted. It refuses an open galaxy, a copy of another turn, a roster that changed since the copy, or a civ that joined or was taken back after N; restore again, or ask the developer.
7. `python galaxy_tool.py firebase://cs-resurgence reopen <id>` at once: the deadline counts from step 6. A player whose launcher holds a later turn is served N at its next check.

## Backups

What protects the galaxies:

- A lien stops `cs-resurgence` being deleted, and Firestore has delete protection on.
- Firestore keeps any minute of the last seven days (point-in-time recovery), a daily backup for 14 days and a weekly one for 98.
- Storage keeps a deleted or overwritten file for seven days.
- Every night at 04:30 the PC copies Firestore and Storage to `D:\Backups\CSBackup\<date>` (task "CS Offsite Backup", `server/dev_tools/offsite_backup.py`), keeping 14 days; a night missed while the PC was off or signed out runs as soon as it is back. It is kept on the D: drive (Elements) with the operator's other backups. This is the copy that survives losing the project. With D: missing the night's run fails and leaves no log line, since the log is on D: too; check the log after the drive has been unplugged. It leaves out the relay's diagnostic logs and the standby bundle.

Check it now and then: `D:\Backups\CSBackup\backup.log` ends each night with `exit 0`, and `python offsite_backup.py list D:\Backups\CSBackup` shows a snapshot per day. After changing `offsite_backup.py`, run `python offsite_backup.py stage D:\Backups\CSBackup` so the task runs the new copy.

To restore from the PC copy, into a new project or the emulators: `python offsite_backup.py restore D:\Backups\CSBackup\<date> --project <project> --bucket <bucket>`. Restoring over `cs-resurgence` itself needs `--into-live`; stop the referee first, and tell players.

## Deploying the relay

From a clean checkout of the release tag, with the server venv:

1. `python functions\deploy.py --check` shows the command and refuses a config that could replace the website.
2. `python functions\deploy.py` starts the emulators, runs every relay and store suite against them (`functions/predeploy_tests.py`, a few minutes), and deploys only if all pass.
3. Done when `gcloud run revisions list --service relay --region us-west1 --project cs-resurgence` shows a new revision serving all traffic and the relay log shows signed-in requests answered 200.

The relay's turn analytics needs three environment variables on the `relay` service: `CS_GA_MEASUREMENT_ID`, `CS_GA_API_SECRET` and `CS_GA_ID_KEY`, the key the player id is hashed with. With any one missing the relay sends no analytics and players are not affected. Changing the key makes Analytics count every player as new.

`--skip-tests` deploys without the suites. Use it only when the relay is already down and the fix cannot wait, and say so in the incident review. The release steps in `docs/DEVELOPMENT.md` (step 11) cover building `functions\venv` when Firebase reports "An unexpected error".

## Moderation and penalties

A report goes to an admin of the Facebook group (the community guidelines page). An admin decides the penalty and tells the player which and why.

- Remove a message: `python moderation_tool.py firebase://cs-resurgence/<id> messages <civ>` lists the civ's messages with a key each; `drop <key>` removes it from every copy at the next turn.
- Reset a civilization name: `rename <civ>`. At the next turn it becomes `Empire <number>`, and the player is told in their turn note.
- Mute a player for a number of turns: `python block_tool.py firebase://cs-resurgence/<id> mute <civ> <turns>`. It ends by itself; `unmute <civ>` ends it early. The game does not tell the muted player, so the admin does.
- Close an account: `python penalty_tool.py firebase://cs-resurgence/<id> close <civ> "<reason>"`; `reopen` undoes it. Its writes are refused at once; a token already issued can still read its own view for up to an hour.
- Record every penalty: `penalty_tool.py ... add <civ> <kind> "<reason>"`. `history <civ>` shows the player's record in every galaxy.

## Moving a seat to another sign-in

A player who logs in to their account on a new PC has their seats already, so this is only for a player who cannot: one who lost a guest install from before galaxies were account only, or lost the email address their account used.

### What the player must show

A seat moves only to a verified account. The player creates or logs in to an account on their new install, verifies its email, and sends the player code shown under the launcher title. That code names the new sign-in; it proves nothing about the old seat.

They must also show two of these, which together tie them to the seat:

- The old player code, from a screenshot or an earlier message to an admin.
- A Send Log from the old install. Its upload is filed under the old sign-in.
- Something only the seat's player knows: the homeworld's name and planet number, or an order given in the last turn they played.

Ask for these without saying which seat or civ the evidence should match. If the evidence names a different civ, or only one item holds up, the seat stays where it is.

### Moving it

1. Find the new sign-in: `python seat_tool.py firebase://cs-resurgence/<galaxy> candidates --code <new player code>`.
2. Check the move without writing it: `python seat_tool.py firebase://cs-resurgence/<galaxy> rebind <civ> <uid> --dry-run`.
3. Move it: the same command without `--dry-run`. The tool refuses a guest or an account whose email is not verified; do not pass `--any-sign-in` for a player's seat.
4. Tell the player to press Play. The old sign-in can no longer submit for that civ.

The tool keeps the last move of each seat on the galaxy document under `seats_rebound`, which no player is served. Keep the player's evidence with the request, outside the repository.

## Deleting a player's data

When a player asks, after `data_request.py find` has shown what is held (Privacy_Checklist PRIV-4). The civ's name and messages are inside every other player's copy of past turns, so those stay as they are; the rest goes.

1. Reset each seated civ's name: `python moderation_tool.py firebase://cs-resurgence/<id> rename <civ>`, in every galaxy `find` listed.
2. Delete the sign-in in the Firebase console (Authentication, Users, the uid). The launcher can no longer renew its token; one already issued works for up to an hour.
3. In the Firestore console, delete the uid's entry under `seats` on each galaxy document, its join request and answer, the civ's submissions, notes and scans that `find` listed, its launcher logs (`beta_logs`), its coat of arms owner record and uploads, its Fame and its penalty history (`beta_penalties`).
4. Run `find` again and check it shows nothing but the past turns.

Backups keep the deleted data until they expire, up to 98 days. Do not restore a galaxy or account from one to bring a deleted player back.

## A player who is under 13

The game is for ages 13 and up. When the operator learns that a player is under 13, from the player, a parent, another player or something the player wrote, act on it at once, without asking the child for more details:

1. Find the player's uid and galaxies: `data_request.py find --code <player code>`, or from the civ with `seat_tool.py ... list`.
2. Delete their data as in Deleting a player's data, above, the same day.
3. Tell them, in the channel they used, or in the Facebook group by private message: "This account is suspended. Please contact the admin for more information." If they get in touch, explain that the game is for ages 13 and up and their data has been deleted.
4. Keep only a line in the operator's private notes: the date, the galaxy and that the data was deleted. No name, uid or age.

The empire stays in the galaxy, unplayed, under its reset name. A Sandbox galaxy takes it back once its abandonment count is reached; a Ranked galaxy keeps it.
