Cosmic Supremacy: Resurgence v0.9.0: computer empires that answer treaties,
accessibility improvements to the launcher, and fixes to bugs from the
original game's own list.

If you have v0.8.x, the launcher offers this update and installs it for you.
Multiplayer galaxies still accept v0.8.x, so you can update when it suits you,
but the game fixes below need v0.9.0.

## New in v0.9.0

**Computer empires answer treaties.** BadGuy and the other computer empires
now accept an alliance, a cease-fire, a peace, or sharing that goes both ways,
as long as nothing is paid. They decline a treaty that pays credits or
resources.

**Accessibility improvements.** The launcher works from the keyboard and with
a screen reader. Its text meets a 4.5:1 contrast ratio, its messages are
shorter, and **your turn** is highlighted on the Galaxies list. The Play page
links the manual and an accessibility statement, which lists the original
game's limitations.

**The join notice says how long each turn lasts.**

**While a galaxy computes its next turn**, only that galaxy's **Play** is
greyed out, and its row reads **processing**.

**Blocking a player.** If another player's messages trouble you, ask an admin
to block them. Their messages are then left out of your News.

**The launcher's `data` folder stays small.** It keeps the newest 50 copies
of your multiplayer turns and deletes older ones.

## Fixed in v0.9.0

Fixes to bugs on the original developers' list:

- In a speed galaxy, a part's tooltip showed its full cost while the design
  cost half. The tooltip now shows the cost you pay.
- List columns were too narrow to read. Planets, Ships, Ship Design,
  Scanning, the Battle Calculator, Recon, Diplomacy and Radar Marks open with
  wider columns.
- In the governor editor, creating a group from a group and one of its own
  rules emptied the governor, and copying a group lost its rules. Both now
  work.
- Choosing an admiral or governor from the Radar Marks window's right-click
  menu did nothing. It now applies to every selected ship or planet you own.
  The window also opens wider, and **Sufficient Crew** is no longer cut off.
- After renaming a planet, the Ships tab showed its old name until the next
  turn. It now shows the new name at once.
- A governor rule pointed at a new governor kept showing the old one, with a
  "does not exist" warning. It now keeps the new governor.
- In the Battle Calculator, changing the number of defences after computing
  a battle changed the defence's condition. It now stays put.
- An ally's copy of a shared battle report showed the other side's ship
  designs by name. It now shows them by class, as your own enemy sees them.
- Battle reports could show each empire's name twice, once in black, at some
  display scaling settings. Each name now appears once.
- When an empire left a galaxy while its planets still had a governor, the
  game could close on the next turn. It no longer does.

## Updating from v0.8.x

When you start the launcher, it downloads v0.9.0 and shows **Update to
v0.9.0**. Close the game, click it, and the launcher restarts into v0.9.0,
keeping your `data` folder where it is.

## Install

1. Download `CosmicSupremacy-Resurgence-v0.9.0.zip` below.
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

    SHA-256  be0f0632abb29c4d65c0090144b7f96933bf128ebf3e3fe711c6de2a8f8b6f0b

    Get-FileHash CosmicSupremacy-Resurgence-v0.9.0.zip -Algorithm SHA256

## Reporting a problem

On the Log tab, press **Send Log** and copy the log reference it shows. Open an
[issue](https://github.com/rsfutch77/Cosmic-Supremacy-Resurgence/issues) with
the reference and what you were doing. To report a player, or to ask for a
block, send a private message to an admin of the
[Cosmic Supremacy Facebook group](https://www.facebook.com/groups/145339627564).
