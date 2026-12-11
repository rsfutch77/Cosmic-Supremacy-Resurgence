Cosmic Supremacy: Resurgence v1.0.2

If you have v1.0.0 or earlier, the launcher offers this update and installs it
for you. Multiplayer galaxies still accept v1.0.0, so you can update when it
suits you.

## Fixed in v1.0.2

**Single Player no longer leaves files in your temp folder.** Each Single
Player game left a copy of the computer opponent, about 21 MB, in your
Windows temp folder. The launcher now lets the opponent close itself, so it
cleans up after itself. Copies left by earlier versions stay until Windows
clears old temporary files, or until you run Disk Cleanup with **Temporary
files** ticked.

v1.0.1 fixed this too, but no launcher could install it as an update. If you
downloaded v1.0.1 yourself, v1.0.2 replaces it.

## Updating from v1.0.0 or earlier

When you start the launcher, it downloads v1.0.2 and shows **Update to
v1.0.2**. Close the game, click it, and the launcher restarts into v1.0.2,
keeping your `data` folder where it is.

## Install

1. Download `CosmicSupremacy-Resurgence-v1.0.2.zip` below.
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

    SHA-256  6c29e34060dd0f7bbc4f042fb36fa65db81f32bbd48f14c5f7f87a351cd0966d

    Get-FileHash CosmicSupremacy-Resurgence-v1.0.2.zip -Algorithm SHA256
