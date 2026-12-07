# Runbook

What the operator does by hand, written so someone else can do it. Commands run from `server\dev_tools` with the server venv and the operator's Firebase credentials.

Still to write (Operations Checklist OPS-6): starting, closing and restoring a galaxy, and deploying the relay.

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
