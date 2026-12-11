Cosmic Supremacy: Resurgence v1.0.0: coats of arms, moderation, and security
and privacy of the whole service.

If you have v0.9.x, the launcher offers this update and installs it for you.
Multiplayer galaxies still accept v0.9.x, so you can update when it suits you,
but the launcher changes below need v1.0.0.

## New in v1.0.0

**Coats of arms.** Upload a picture to represent your civilization.

**Moderation.** Galaxy admins can now remove a message or reset a
civilization's name, and mute a player for a set number of turns.

**Security.** The launcher, the game server and the website had several
security improvements to bring the old game up to modern security standards.

## Fixed in v1.0.0

- The Galaxies list could show an older turn than the game was playing. It now
  follows the game, and a listing that lags behind never moves it back.
- Pressing **Play** on another galaxy while a game was open could leave the
  old galaxy's turn loop running. **Play** now switches once the game is
  closed, without asking.
- A game that never finished loading left the launcher waiting. It is now
  closed and started again once.
- One dropped request while loading the launcher's art could leave its look
  broken. It now tries again.
- An expired sign-in could stop a turn from being sent. It is now renewed
  once, without asking.

## Updating from v0.9.x

When you start the launcher, it downloads v1.0.0 and shows **Update to
v1.0.0**. Close the game, click it, and the launcher restarts into v1.0.0,
keeping your `data` folder where it is.

## Install

1. Download `CosmicSupremacy-Resurgence-v1.0.0.zip` below.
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

    SHA-256  5be78daa099bb7bf48e3f6d0f2d1499d51aa495e05d17298ab3ef394f7d8e3e3

    Get-FileHash CosmicSupremacy-Resurgence-v1.0.0.zip -Algorithm SHA256

## Reporting a problem

On the Log tab, press **Send Log** and copy the log reference it shows. Open an
[issue](https://github.com/rsfutch77/Cosmic-Supremacy-Resurgence/issues) with
the reference and what you were doing. To report a player, or to ask for a
block, send a private message to an admin of the
[Cosmic Supremacy Facebook group](https://www.facebook.com/groups/145339627564).
