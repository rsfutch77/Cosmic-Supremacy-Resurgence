Cosmic Supremacy: Resurgence v0.8.2

If you have v0.8.0 or v0.8.1, the launcher offers this update and installs it
for you. Multiplayer galaxies still accept v0.8.0 and v0.8.1, so you can update
when it suits you.

## Fixed in v0.8.2

**A turn whose game did not open can be opened again.** When a new turn
arrived and the game did not open on it, the launcher waited for the next
turn, and **Play** did nothing. Press **Play** and the launcher now opens that
turn again.

**The launcher no longer says it is sending a turn it is not.** After a turn's
game did not open, the launcher showed "sending your turn, keep this window
open" with nothing to send. It now says the game did not open and to press
**Play**. Closing the game after your turn has already been sent no longer
shows it as sending either.

**A multiplayer turn no longer closes a Single Player game.** If you started
Single Player or the Tutorial while following a galaxy, that galaxy's next turn
closed your game without saving. The turn now waits until you close your game,
and the launcher says it is waiting.

**The log says why the game did not open.** The launcher's log now records the
game starting and the last thing it checked before giving up, so a log you
send says what happened.

## Known issues

- A coat of arms cannot be changed after your empire is named.

## Updating from v0.8.0 or v0.8.1

When you start the launcher, it downloads v0.8.2 and shows **Update to
v0.8.2**. Close the game, click it, and the launcher restarts into v0.8.2,
keeping your `data` folder where it is.

## Install

1. Download `CosmicSupremacy-Resurgence-v0.8.2.zip` below.
2. Unzip the whole folder somewhere you can write to. Desktop or Downloads is
   fine. Not Program Files, and not from inside the zip.
3. Run `CosmicSupremacyLauncher.exe` and pick a mode.

Leave the launcher open while you play. It runs the local game server, and
for Multiplayer it is what sends your turn.

The first time you run the launcher, Windows may still show "Windows protected
your PC", because a new signature takes time to earn Windows' trust. Click
**More info** and check that the publisher is Robert Futch, then click **Run
anyway**. On Windows 11 there is no need to turn off Smart App Control.

## Verifying the download

    SHA-256  376456b991bd516fe4df3977ea682e3ac28b89e9e767cb24d4db975c28200e92

    Get-FileHash CosmicSupremacy-Resurgence-v0.8.2.zip -Algorithm SHA256
