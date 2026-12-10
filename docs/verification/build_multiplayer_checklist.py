"""
build_multiplayer_checklist.py: write Multiplayer_Checklist.md
    python docs/verification/build_multiplayer_checklist.py

**M items**, the multiplayer experience. Their sources may not be reproduced
(Xbox Requirements, Epic Games Store testing guide, Pinelle et al. 2009, Fair
Play Alliance, PEGI Online Safety Code), so each is written in this project's
words and cites the original by ID.

**GAG items**, accessibility: every Game Accessibility Guidelines entry,
reproduced (gameaccessibilityguidelines.com, "no restriction on use beyond
republishing under a different name"), each with one disposition:

    apply   a checkbox, with sub-items
    done    ticked, with what verified it
    limit   the original client cannot do it without patching the binary;
            listed so it is stated to players, not hidden
    na      not applicable, with the reason

GAG IDs are assigned by category, level and position: GAG-Mot-B1 is Motor,
Basic, first row. A guideline under several categories carries the same
decision in each.

Sources are read from tools/checklists/multiplayer/ (gitignored).
"""
import csv
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
GAG = os.path.join(REPO, 'tools', 'checklists', 'multiplayer', 'GAG-checklist.csv')
OUT = os.path.join(HERE, '2 - Multiplayer_Checklist.md')

CLIENT = 'The client is the original binary; its interface cannot change without patching it.'

# M items: (id, requirement in our words, sources, sub-items)
M = [
    ('Joining a galaxy', [
        ('M1', 'A player can find a galaxy, see what it is (turn length, turn number, how many players, whether it is open) and ask to join, from the launcher, without reading documentation first.',
         'Pinelle et al. 2009, heuristic 1 (simple session management) and 2 (flexible matchmaking); Xbox XR-064 (joinable sessions)',
         ['[x] The Games tab lists every galaxy with its turn, its players and its status, and the notice shown before joining says how long each turn lasts (`fmt_turn_length`, `test_join_gates.py`; ships with the v0.9 launcher, 1 December 2026).',
          '[x] A closed galaxy reads closed and offers no Join: Ended to a player who was in it, nothing to anyone else (`row_action`, `test_galaxy_endings.py`).']),
        ('M2', 'A player who joins a galaxy already in progress is told what happens next and when: their request is waiting, it is decided at the next turn boundary, and when that is.',
         'Xbox XR-045 privilege 254 (join-in-progress sessions); Pinelle heuristic 9 (reduce game-based delays)',
         ['[x] The notice before joining says the turn the empire appears at and the time this turn ends; after Join the hint line says the request is pending until the next turn, beside the row\'s deadline (`test_join_gates.py`, 6 December 2026). LIVE_V1',
          '[x] A player name the rules refuse is answered at Join, with an offer to change it, and a request the relay turns down (a name the galaxy already has, a sign-in already seated) shows the relay\'s own reason instead of a generic one (`on_join`, `relay_refusal`). LIVE_V1']),
        ('M3', 'A refused join says why, and what the player can do about it, and the launcher shows it without the player asking.',
         'Epic Games Store testing guide, Player Experience (inform the player how to resolve an issue)',
         ['[x] A refused request shows its reason on the hint line without a click, and says to press Review on its row to ask again or clear it (`refused_hint`, `test_join_answers.py`). LIVE_V1',
          '[x] The reasons name empires, never a sign-in, and a galaxy with no free planet gives a player sentence, not the placement tool\'s operator advice (`joins.NO_ROOM`, `test_joins.py`). GitHub #164: a full galaxy still closes its turn, is left untouched and consumes the request (6 December 2026). LIVE_V1']),
        ('M4', 'A newly seated player starts on a fair footing with the galaxy\'s other newcomers, and is told where their empire is.',
         'Pinelle heuristic 7 (protected training for beginners)',
         ['[x] The welcome note names the system and planet, and the launcher\'s hint line shows it through the new player\'s first turn (`welcome_hint`, `test_join_answers.py`). LIVE_V1',
          '[x] Newcomers are levelled to the same starting kit (`test_early_seating.py`).',
          '[x] Placement is the protection for now: a newcomer is placed as far from the other empires as the map allows (Robert, 6 December 2026). A 50-turn protection from declared war is a todo in the reconstruction report, section 14.']),
    ]),
    ('Playing turns', [
        ('M5', 'Turn timing is never precise: a player can act at any time during a long turn, and the deadline is shown in their local time.',
         'Game Accessibility Guidelines, "Do not make precise timing essential to gameplay"; Pinelle heuristic 9',
         ['[x] The launcher shows the next deadline as a local time and as time remaining.',
          '[x] Submitting early, and resubmitting before the deadline, both work; the last submission counts. Each submission replaces the one before it in every kind of store (`test_store_equivalence.py`), the referee reads the turn\'s submissions at the boundary and the merge carries the last one\'s orders and none of the first\'s (`test_resubmission.py`, 1 December 2026), and Play stays live until the deadline so a turn can be changed and sent again (`test_turn_busy.py`).']),
        ('M6', 'A player knows, without opening the game, whether they have submitted this turn and whether the galaxy has moved on.',
         'Pinelle heuristic 5 (meaningful awareness information); Xbox XR-067, XR-070 (recently-played and friends presence, by analogy)',
         ['[x] The galaxy row shows "submitted" or "not yet" for this turn.',
          '[x] A new turn is noticed by the launcher without a restart.']),
        ('M7', 'A player who stops playing is warned before their empire is reclaimed, and a reclaimed player can come back.',
         'Fair Play Alliance, "Building a Penalty and Reporting System" (warnings before penalties; a path back)',
         ['[x] Only a Sandbox galaxy reclaims, and its empires are still wiped at the end of the count (Robert, 6 December 2026). From 12 missed turns the referee notes a warning on each turn the player is next served, and the launcher shows it in a box when they press Play (`abandonment.warning_note`, `test_galaxy_endings.py`).',
          '[x] The number of missed turns before a reclaim is stated in the galaxy\'s rules or the join notice.',
          '[x] A reclaimed player comes back with a fresh empire and may keep the same name: Review on the row says so, the reclaim note says so, and joining again seats a new empire with the old shell set aside (`test_joins.py`, `test_galaxy_endings.py`). LIVE_V1',
          '[x] A player who takes a reclaimed name, theirs or not, reads nothing from before their seat: the relay refuses earlier notes, submissions and archive lines as the replay already did (`turn_store.before_seat`, `test_relay_function.py`), and a different sign-in on that name takes the seat from the old one (`test_join_seat.py`). LIVE_V1']),
        ('M8', 'Every player can tell which turn they are looking at, and a stale turn is never presented as current.',
         'Pinelle heuristic 5',
         ['[x] The launcher and the client agree on the turn number. The game plays the store\'s current turn, and the Galaxies row follows it: when the game moves to a new turn the row moves with it, as not yet played, and a listing that lags behind is brought up to the game\'s turn, never set back (`agree_with_played`, `test_turn_played.py`, 6 December 2026). A game left open across a boundary is closed and reopened on the new turn, and orders sent into a closed turn are refused (`player_turn.follow`, `test_log_send.py`). LIVE_V1',
          '[x] A turn the launcher could not refresh is labelled with how old it is.']),
    ]),
    ('Connection and service loss', [
        ('M9', 'When the relay, Storage or the network is unreachable, the launcher says which, in words a player can act on, keeps any unsent orders, and retries on its own.',
         'Xbox XR-074 and test cases 074-01 (WAN disconnection), 074-07 (dynamic connectivity loss); Epic Games Store testing guide, Offline Mode (no misleading or uninformative messages; tell the player how to resolve it)',
         ['[x] Unplug the network during a turn: the launcher says the network is down, not that the galaxy failed.',
          '[x] Restore it: the launcher recovers and sends the orders without the player starting again.',
          '[x] Stop the relay: the launcher says the galaxy server is not answering, not that the network is down. A refused connection and a 5xx answer are the service, a failed name lookup is the network (`outage_of`, `test_outages.py`), and the turn readout, the galaxy list and the Join box each say so (`join_unreachable`, `listing_problem`, `test_join_gates.py`, 6 December 2026). LIVE_V1']),
        ('M10', 'When the referee is down or late, players are told the turn is late rather than left guessing, and nothing they submitted is lost.',
         'Xbox XR-074 test case 074-08 (pre-launch downtime), by analogy; Xbox XR-003 (multiplayer stable regardless of the number of players)',
         ['[x] A turn overdue by a quarter of its turn length (at least 5 minutes, at most an hour) shows "stopped" on the galaxy row.',
          '[x] Submissions made while the referee is down are counted when it returns: the relay takes orders until the turn changes, not until the deadline, and the referee reads the turn\'s submissions when it closes it, so a turn handed in an hour late is merged (`test_resubmission.py`, 6 December 2026).']),
        ('M11', 'A sleeping or hibernating PC, or one that was off for days, comes back to the right turn with its seat intact.',
         'Xbox XR-074 test cases 074-03, 074-04 (suspend, sleep and hibernate)',
         ['[x] Sleep the PC through a turn boundary; on wake the launcher shows the new turn. The turn loop waits on the wall clock, so a PC asleep four hours across a boundary serves the new turn within seconds of waking (`test_turn_cadence.py`, 6 December 2026).',
          '[x] A sign-in older than an hour still works: the ID token is renewed before it expires on this machine\'s clock (`test_fb_auth.py`), and one the relay calls expired anyway (a clock set wrong, a token revoked) is renewed once and the request sent again (`HttpTurnStore._renewed`, `test_outages.py`). LIVE_V1']),
        ('M12', 'A launcher too old for the galaxy is told so, and how to update, and is not allowed to submit orders the referee would misread.',
         'Xbox XR-003',
         ['[x] Below the minimum build, the launcher refuses to join or play and offers the update once it is downloaded and checked; before then, the message links the site\'s download page (`version_problem`, `_below_minimum`, `test_updater.py`). A minimum raised mid-game, or one Play could not read, stops the turn loop as the next turn is served, before anything of it is sent (`_mp_check_build`, `test_turn_played.py`, 6 December 2026). LIVE_V1',
          '[x] The seat survives the update: the updater leaves the `data` folder alone.']),
    ]),
    ('Identity and seats', [
        ('M13', 'A player\'s seat survives a reinstall, a new PC, or a lost data folder, by a recovery route that cannot be used to take someone else\'s seat.',
         'Xbox XR-013 (account linking and unlinking); Security_Checklist ASVS V6.4.4',
         ['[x] The launcher tells a player what to back up to keep their seat: galaxies are played by account only, so logging in on any PC brings the empires back and nothing needs backing up, and Single Player saves live in the data folder, which is copied to keep them (`PLAYER_README.txt`, Moving to a new PC, 6 December 2026). LIVE_V1',
          '[x] The operator procedure for moving a seat asks for evidence beyond the support code: a seat moves only to a verified account, with two of the old player code, a Send Log from the old install, or details only the seat\'s player knows (Robert, 6 December 2026; `docs/Runbook.md`). `seat_tool.py rebind` refuses a guest or an unverified account (`account_problem`, `test_seat_rebind.py`).']),
        ('M14', 'A player\'s name works everywhere it is shown: the launcher, the client, the operator page and the news.',
         'Epic Games Store testing guide (non-Latin display names); Security_Checklist ASVS V2.2.1',
         ['[x] Names follow the rules in `turn_store.name_problem`, and the launcher explains them at the button: 26 names judged the same by the launcher and the server, and the rules under the name box say English letters (`test_identity.py`, 6 December 2026). LIVE_V1',
          '[x] The launcher runs from a folder whose path has non-ASCII characters (`C:\\Users\\Zo\u00eb\\...`) and from a path with spaces: the player name, joined galaxies and sign-in are kept and read back there (`test_identity.py`). The game client itself under a path outside the Windows Western character set is not tested.']),
        ('M15', 'No player can see another player\'s sign-in identifier, IP address, or any personal data beyond their chosen name.',
         'Xbox XR-014 (player data); PEGI Online Safety Code provision 1 (privacy)',
         ['[x] Roster, notes and the archive show civ names only: the state and listing leave out seats, sign-in providers, seat moves and the joined record, the archive gives a caller only its own lines, notes and join answers only its own, and nothing records an IP address (`test_relay_function.py`, `test_joins.py`, 6 December 2026).']),
    ]),
    ('Talking to other players', [
        ('M16', 'Players can send each other messages, and the game gives them the tools to coordinate diplomacy.',
         'Pinelle heuristic 3 (appropriate communication tools) and 4 (support coordination); heuristic 8 (support social interaction)',
         ['[x] Messages between players are delivered at the next turn boundary; test one each way: GoodGuy to BadGuy and BadGuy\'s reply, captured from the real client, both reach the other civ through the merge with its new-news flag set, and each civ is served only its own news (`test_messages_merge.py`).',
          '[x] The launcher or the site tells players how messages work in a turn-based galaxy: the site\'s turns page says messages to other players arrive with the next turn, linked from the join notice (`support_turns.php.html`). Live, checked 6 December 2026.']),
        ('M17', 'A player can stop receiving messages from another player.',
         'Xbox XR-015, test cases 015-02 (muting) and 015-03 (blocked users)',
         ['[x] The operator blocks on a player\'s request, since the client has no block control (Robert, 26 November 2026): `server/dev_tools/block_tool.py add <civ> <sender>` writes the galaxy\'s `blocks`, which no player is served, and the merge leaves the sender\'s messages out of that civ\'s news. The sender keeps its sent copy and is not told; a reclaim clears the civ from the list (`test_message_blocks.py`).',
          '[x] The guidelines page says a player can ask an admin to block another player\'s messages (`site/overrides/support_guidelines.php.html`, under Reporting a problem). Live, checked 1 December 2026.']),
        ('M18', 'Message text cannot harm the receiver: it is limited in length and characters, and a message that would crash a client is not delivered.',
         'Xbox XR-018 (text-string verification); Security_Checklist ASVS V1.3.10 and V2.2.1',
         ['[x] As the security checklist items: the referee holds a message to the send dialog\'s 18 rows of 64 characters and an 80-character subject, refuses control characters and gives markup characters stand-ins, so `%s%s%s%n%n` arrives as plain text and a 2,000-character body is not delivered (`test_messages_merge.py`, 6 December 2026).']),
    ]),
    ('Reporting and enforcement', [
        ('M19', 'Published community guidelines say what is not allowed (harassment, hate, cheating through modified clients, abuse of the operator) and what happens when it occurs.',
         'PEGI Online Safety Code provision 5 (community standards); Fair Play Alliance, "Creating and Maintaining Community Guidelines"',
         ['[x] A page on the site, `/support_guidelines.php.html`, linked from the site\'s support tabs and from the join notice the launcher shows before every join (`server/beta_notice.txt`, in every release since v0.7.2). Live, checked 26 November 2026.']),
        ('M20', 'A player can report another player, a message, or a suspected cheat, and receives an acknowledgement.',
         'Xbox XR-018 test case 018-01 (reporting); PEGI provision 3 (reporting); Fair Play Alliance (acknowledge every report)',
         ['[x] A report route: a private message to an admin of the Cosmic Supremacy Facebook group, named on the guidelines and contact pages (Robert, 14 November 2026: the existing channels, nothing new).',
          '[x] Every report is acknowledged, even when no action follows: the guidelines page says so beside the report route, and the admin answers each report through the same channel.']),
        ('M21', 'Reports are investigated against the archive, and penalties are proportionate, explained to the player, time-limited where possible, and repeat offences are tracked.',
         'Fair Play Alliance, "Building a Penalty and Reporting System" (investigation, penalty duration, path back to good standing, repeat offenders)',
         ['[x] Penalties: an admin decides each case and fits the penalty to it, and the player is told which and why (Robert, 6 December 2026: admin judgment, no published ladder). The guidelines page lists them: a warning; a message removed or a civilization name reset (`moderation_tool.py`); a mute for a set number of turns, which ends by itself (`block_tool.py mute`); the empire removed; the sign-in disabled (`penalty_tool.py close`, Security_Checklist ASVS V7.4.2). Tested in `test_message_blocks.py` and `test_penalty_tool.py`.',
          '[x] A record of penalties per sign-in, kept by the operator: `penalty_tool.py` writes each to a private Firestore collection keyed by sign-in, so one player\'s history follows them across galaxies; the relay never reads it (`test_penalty_tool.py`, on the emulator).']),
        ('M22', 'Content that breaks the guidelines can be removed.',
         'PEGI Online Safety Code provision 4 (removal of inappropriate content)',
         ['[x] The operator can drop a message, and reset a civilization name that breaks the guidelines: `moderation_tool.py` queues either, and at the next turn the referee replaces the message\'s subject and body in every copy with a removed notice, and resets the name to `Empire <id>` with a note telling the player (`moderation.py`, `test_moderation.py`, 6 December 2026). A player\'s own name is not renamed: it keys the roster and the seat, so a bad one is handled by removing the empire.']),
    ]),
    ('Age, ratings and stated policies', [
        ('M23', 'The privacy policy and the age the game is meant for are stated before a player joins.',
         'PEGI Online Safety Code provisions 1 (privacy policy) and 2 (age-rated content); see the privacy checklist',
         ['[x] The join notice links the privacy page (`server/beta_notice.txt`, in every release since v0.7.2).',
          '[x] Age floor decided: 13 and up (8 October 2026).',
          '[x] Stated in the join notice and on the terms and guidelines pages, live (checked 26 November 2026).']),
        ('M24', 'If the game ever carries advertising or sponsorship, it is identified as such.',
         'PEGI Online Safety Code provision 6 (advertising policy)',
         ['[x] None: the project is non-commercial, with no advertising, sponsorship or donation links on the site, in the launcher or in the game, and the terms page says there is no advertising or sponsorship (`support_terms.php.html`, 6 December 2026).']),
    ]),
    ('Scans', [
        ('M25', 'A scan is answered by the referee within seconds, shows what the original showed, and costs one scan only when its report reaches the player.',
         'Cosmic Supremacy manual, The Scanning Screen (scans give instant information); Pinelle heuristic 9 (reduce game-based delays); Epic Games Store testing guide, Player Experience (inform the player how to resolve an issue)',
         ['[x] Planetary scan of an enemy planet: the report opens the Planet View with its facilities, production and planetary defence (20 November 2026).',
          '[x] System scan of an enemy sun: the system\'s planets show their population and owner, and its ships in flight within reach show (20 November 2026).',
          '[x] Route scan of a moving enemy ship: the report shows where it started, where it is going and when it arrives (21 November 2026).',
          '[x] Fleet scan: the client greys it out on an enemy ship. No galaxy here holds a fleet, so the tests cannot make one (20 November 2026).',
          '[x] Military scan of an enemy ship: its speed, firepower, units, hitpoints, rank and condition (20 November 2026).',
          '[x] Technology scan of an enemy planet: the research done, in order, and the current research (20 November 2026).',
          '[x] Energy grid scan of an enemy planet: its hyperspace energy network, the same report by the button and through the referee (22 November 2026).',
          '[x] Leader name scan of a planet whose owner has chosen a civ name: a report appears (20 November 2026). On a civ with no name chosen it makes no report and keeps the scan.',
          '[x] Each scan used is one fewer in the Scanning screen\'s stock after the next turn (21 November 2026).',
          '[x] A scan the referee refuses shows the reason in the launcher\'s scan window, and the scan stays in stock (20 November 2026).',
          '[x] Retry, once its 30-second countdown ends, cancels a scan with no answer; the game carries on and the scan stays in stock (20 November 2026).',
          '[x] Through the live relay and referee: not run, since the sandbox seat holds no scans; the stand-in referee checks cover it (Robert, 29 November 2026).']),
    ]),
]

# GAG decisions, by guideline text
NA = lambda why: ('na', why, [])
LIMIT = ('limit', CLIENT, [])


def LIMIT_PLUS(*subs):
    return ('limit', CLIENT, list(subs))


G = {
    'Allow controls to be remapped / reconfigured': LIMIT,
    'Ensure controls are as simple as possible, or provide a simpler alternative': LIMIT_PLUS('The launcher\'s controls are a few buttons: keep it so.'),
    'Ensure that all areas of the user interface can be accessed using the same input method as the gameplay': ('done', None, ['[x] The launcher is fully usable with the mouse alone, and with the keyboard alone (Tab, Enter, Space). Checked on the page (28 November 2026): every control is a button Tab reaches, the galaxy table\'s headings sort from the keyboard, a prompt keeps Tab inside it and gives focus back when it closes, and a yellow ring shows the focus. Ships with the v0.9 launcher.']),
    'Include an option to adjust the sensitivity of controls': LIMIT,
    'Ensure interactive elements / virtual controls are large and well spaced, particularly on small or touch screens': ('apply', None, ['[x] Launcher buttons are at least 24 by 24 pixels at 100% scaling and well spaced: every button is 24 pixels tall, the title-bar buttons 24 by 23 and apart. Ships with the v0.9 launcher.', '[x] Client: LIMIT, named as a known limitation in the accessibility statement (GAG-Gen-B1).']),
    'Support more than one input device': LIMIT,
    'Make interactive elements that require accuracy (eg. cursor/touch controlled menu options) stationary': LIMIT,
    'Include an option to adjust the game speed': ('apply', 'The turn length is the game speed.', ['[x] Galaxies run at different turn lengths, which the operator sets per galaxy, and the notice shown before joining says how long each turn lasts (M1).']),
    'Avoid repeated inputs (button-mashing/quick time events)': LIMIT,
    'If producing a PC game, support windowed mode for compatibility with overlaid virtual keyboards': ('apply', None, ['[x] Check whether the client runs windowed; record the answer in the accessibility statement. It runs in a window, sized to the screen (Report, "The Tutorial\'s window is small"), and the statement says so.']),
    'Avoid / provide alternatives to requiring buttons to be held down': LIMIT,
    'Allow interfaces to be rearranged': LIMIT,
    'Allow interfaces to be resized': LIMIT_PLUS('The launcher scales with Windows display scaling and its window can be resized.'),
    'Provide a macro system': NA('Not for a four-hour turn game.'),
    'Allow for varied body types in VR': NA('No VR.'),
    'Allow play in both portrait and landscape': NA('Desktop only.'),
    'Include a cool-down period (post acceptance delay) of 0.5 seconds between inputs': LIMIT,
    'Provide very simple control schemes that are compatible with assistive technology devices, such as switch or eye tracking': LIMIT,
    'Allow the game to be started without the need to navigate through multiple levels of menus': ('apply', None, ['[x] A galaxy you hold a seat in offers Play on its row, which opens the game on it in one click (`row_action`, `test_games_tab.py`).']),
    'Use an easily readable default font size': ('apply', None, ['[x] Launcher text is at least 9 pt at 100% scaling: no launcher text is under 12 px. Ships with the v0.9 launcher.', '[x] Client: LIMIT, named as a known limitation in the accessibility statement (GAG-Gen-B1).']),
    'Use simple clear language': ('apply', None, ['[x] The join notice is nine short points in plain words. The launcher\'s messages were reviewed on 1 December 2026: words a player would not know ("turn machinery", "mid-capture", a store\'s "route") are gone, a missing part says to download the launcher again, a lost connection says to check it, and an error a player can only retry says to try again and then press Send Log. Ships with the v0.9 launcher.']),
    'Use simple clear text formatting': ('apply', None, ['[x] The launcher\'s messages are short paragraphs with a blank line between them, and the join notice is a list (1 December 2026).']),
    'Include tutorials': ('done', None, ['[x] The launcher offers the original Tutorial mode; check it starts and completes. Played to the end from a checkout launcher on the v0.7.2 game folder; the launcher recorded it and showed Completed (22 November 2026).', '[x] A short "how a multiplayer turn works" page, linked from the join notice (`server/beta_notice.txt`). Live at `/support_turns.php.html` (checked 25 November 2026).']),
    'Allow players to progress through text prompts at their own pace': ('apply', None, ['[x] Turns last hours, and no prompt in the launcher or the client times out.']),
    'Avoid flickering images and repetitive patterns': ('apply', None, ['[x] The site: neither the trailer nor the banner flashes (website checklist WCAG 2.3.1).', '[x] The client, recorded on screen and measured frame by frame (1 December 2026): 30 seconds of the galaxy map, its sun, orbits and starfield, change brightness sharply not once, and 60 seconds of the Planets list and the planet view, its planet turning, never flash across the window and at most once a second in any small part of it, at tab switches. WCAG 2.3.1 allows three. The client\'s battles are reports, not animations.']),
    'Include contextual in-game help/guidance/tips': ('apply', None, ['[x] The manual on the site is linked from the launcher: the Play page\'s Manual button. Ships with the v0.9 launcher.', '[x] Client: LIMIT, named as a known limitation in the accessibility statement (GAG-Gen-B1).']),
    'Indicate / allow reminder of current objectives during gameplay': NA('A sandbox 4X with no scripted objectives.'),
    'Indicate / allow reminder of controls during gameplay': LIMIT_PLUS('The manual\'s controls page is linked from the launcher.'),
    'Include a means of practicing without failure, such as a practice level or sandbox mode': ('done', 'The launcher offers Tutorial, Demo and Single Player alongside Multiplayer (Singleplayer_UI_Checklist A1).', []),
    'Employ a simple, clear narrative structure': NA('No narrative.'),
    'If using a long overarching narrative, provide summaries of progress': ('apply', 'No narrative, but a long galaxy is a long story.', ['[x] The game\'s news list keeps every event with the turn it happened in, from the galaxy\'s start, so a returning player reads what changed since they last played; a captured galaxy at turn 180 still holds items from turn 0 (Robert, 6 December 2026: the news list is enough).']),
    'Ensure no essential information (especially instructions) is conveyed by text alone, reinforce with visuals and/or speech': LIMIT,
    'Give a clear indication that interactive elements are interactive': ('done', None, ['[x] Launcher buttons look like buttons and change on hover (Singleplayer_UI_Checklist A3), and show a focus ring. Ships with the v0.9 launcher.']),
    'Provide an option to turn off / hide background movement': LIMIT,
    'Support voice chat as well as text for multiplayer games': NA('Text only, by decision: voice adds moderation and privacy load out of proportion to a four-hour turn game.'),
    'Provide gameplay thumbnails with game saves': NA('Multiplayer saves live on the server.'),
    'Provide separate volume controls or mutes for effects, speech and background/music': LIMIT_PLUS('Check what the client\'s options offer and state it.'),
    'Ensure sound / music choices for each key objects / events are distinct from each other': LIMIT,
    'Ensure sound / music choices for key objects / events are distinct from each other': LIMIT,
    'Provide a choice of text colour, low/high contrast choice as a minimum': LIMIT,
    'Highlight important words': ('apply', None, ['[x] The line above the join notice, naming the galaxy, the turn length and when the empire arrives, is bold and bright. On the Games tab "your turn" is in the accent colour, each row\'s next step is its button, and the deadline has its own column as a countdown and a local time (`test_games_tab.py`, seen on screen 1 December 2026). Ships with the v0.9 launcher.']),
    'Provide an option to disable blood and gore': NA('No blood or gore.'),
    'Provide pre-recorded voiceovers for all text, including menus and installers': LIMIT,
    'Avoid any sudden unexpected movement or events': LIMIT,
    'Allow all narrative and instructions to be replayed': ('done', 'The Tutorial started again from the launcher after it was completed (22 November 2026).', []),
    'Use symbol-based chat (smileys etc)': LIMIT,
    'Provide an option to turn off / hide all non interactive elements': LIMIT,
    'Ensure no essential information is conveyed by a colour alone': ('apply', None, ['[x] Launcher: status uses words as well as the coloured dot (Singleplayer_UI_Checklist A1), and every colour in the galaxy table sits on a word.', '[x] Client: LIMIT (civ colours on the map), named as a known limitation in the accessibility statement (GAG-Gen-B1).']),
    'If the game uses field of view (3D engine only), set an appropriate default for expected viewing environment': NA('2D map.'),
    'Avoid VR simulation sickness triggers': NA('No VR.'),
    'Provide high contrast between text/UI and background': ('apply', None, ['[x] Launcher text contrast at least 4.5:1: every text colour on its background, and each meaning colour on every row colour, hovered included (`test_web_view.py`). Ships with the v0.9 launcher.', '[x] Client: LIMIT, named as a known limitation in the accessibility statement (GAG-Gen-B1).']),
    'If the game uses field of view (3D engine only), allow a means for it to be adjusted': NA('2D map.'),
    'Avoid (or provide option to disable) any difference between controller movement and camera movement, such as weapon/walk bob': NA('No first-person camera.'),
    'Use surround sound': NA('Not relevant to a strategy map.'),
    'Provide an option to turn off / hide background animation': LIMIT,
    'Ensure screenreader support for mobile devices': NA('No mobile version.'),
    'Provide an option to adjust contrast': LIMIT,
    'Provide a choice of cursor / crosshair colours / designs': LIMIT,
    'Ensure manual / website are provided in a screenreader friendly format': ('apply', None, ['[x] Every WCAG 2.2 A and AA row of the website checklist passes, live since the site deploy of 2 December 2026; the manual is the site\'s wiki.']),
    'Avoid placing essential temporary information outside the player\'s eye-line': LIMIT,
    'Allow the font size to be adjusted': LIMIT_PLUS('Launcher follows Windows text scaling.'),
    'Provide a pingable sonar-style audio map': NA('Not relevant to a strategy map.'),
    'Provide a voiced GPS': NA('Not relevant.'),
    'Allow easy orientation to / movement along compass points': NA('Not relevant.'),
    'Ensure screenreader support, including menus & installers': ('apply', None, ['[x] Launcher: check what a screen reader (NVDA, Narrator) reads on the Games tab and the join flow, and record it. Prepared in v0.9: the galaxy list is a table with column headings, the status line, the list\'s status and the turn label are announced when they change, the log is a log, a prompt is a dialog named by its title, and every button has a name (read from the page\'s accessibility tree, 28 November 2026). Heard through Narrator on 1 December 2026: the Games tab, its buttons, the join notice and the Play page read well. The line naming the galaxy directory was read again at every refresh; it is now shown but not announced, and only a listing problem or an empty list is spoken (`test_galaxy_list_kept.py`). Ships with the v0.9 launcher.', '[x] There is no installer.', '[x] Client: LIMIT, named as a known limitation in the accessibility statement (GAG-Gen-B1).']),
    'Use distinct sound / music design for all objects and events': LIMIT,
    'Simulate binaural recording': NA('Not relevant.'),
    'Provide an audio description track': NA('No video or cutscenes in the game.'),
    'Provide subtitles for all important speech': NA('The game has no speech.'),
    'Ensure no essential information is conveyed by sounds alone': ('apply', None, ['[x] The launcher never signals a new turn or a refusal by sound alone: it plays no sound.', '[x] Client: LIMIT, named as a known limitation in the accessibility statement (GAG-Gen-B1).']),
    'If any subtitles / captions are used, present them in a clear, easy to read way': NA('No subtitles.'),
    'Keep background noise to minimum during speech': NA('No speech.'),
    'Provide subtitles for supplementary speech': NA('No speech.'),
    'Ensure subtitles/captions are or can be turned on before any sound is played': NA('No speech.'),
    'Provide captions or visuals for significant background sounds': LIMIT,
    'Provide a visual indication of who is currently speaking': NA('No voice chat.'),
    'Allow subtitle/caption presentation to be customised': NA('No subtitles.'),
    'Support text chat as well as voice for multiplayer': ('done', 'Communication is text only (in-game messages).', []),
    'Support text chat as well as voice for online multiplayer': ('done', 'Communication is text only (in-game messages).', []),
    'Provide visual means of communicating in multiplayer': ('done', 'In-game messages and diplomacy are visual.', []),
    'Ensure that all important supplementary information (eg. the direction you are being shot from) conveyed by audio is replicated visually': LIMIT,
    'Provide a stereo/mono toggle': LIMIT,
    'Ensure that subtitles/captions are cut down to and presented at an appropriate words-per-minute for the target age-group': NA('No subtitles.'),
    'Provide signing': NA('No video.'),
    'Ensure that speech input is not required, and included only as a supplementary / alternative input method': ('done', 'The game takes no speech input.', []),
    'Base speech recognition on individual words from a small vocabulary (eg. \u2018yes\u2019 \u2018no\u2019 \u2018open\u2019) instead of long phrases or multi-syllable words': NA('No speech input.'),
    'Base speech recognition on hitting a volume threshold (eg. 50%) instead of words': NA('No speech input.'),
    'Provide details of accessibility features on packaging and/or website': ('apply', None, ['[x] An accessibility statement on the site: what the launcher supports, and the LIMIT items in this list as known limitations of the original client. `site/overrides/support_accessibility.php.html`, with a tab on the support pages. Live since the site deploy of 2 December 2026.']),
    'Provide details of accessibility features in-game': ('apply', None, ['[x] The launcher links the accessibility statement: the Play page\'s Accessibility button. Ships with the v0.9 launcher.']),
    'Offer a wide choice of difficulty levels': NA('Multiplayer opponents are people. AI opponents (a planned feature) would bring difficulty levels.'),
    'Ensure that all settings are saved/remembered': ('apply', None, ['[x] The launcher keeps its settings and the player\'s identity in its `data` folder (`test_identity.py`), which a restart reads back and the updater leaves alone (M12).']),
    'Solicit accessibility feedback': ('apply', None, ['[x] The accessibility statement asks for feedback and gives a contact: GitHub issues or a private message to a Facebook group admin. Live since the site deploy of 2 December 2026.']),
    'Allow difficulty level to be altered during gameplay, either through settings or adaptive difficulty': NA('As difficulty levels.'),
    'Include some people with impairments amongst play-testing participants': ('apply', None, ['Ask in the beta for testers who use assistive technology or have colour vision deficiency. The statement asks, live since the site deploy of 2 December 2026; open until a tester who does joins. Deferred past v1.0 (Robert, 10 December 2026).']),
    'Offer a means to bypass gameplay elements that aren\u2019t part of the core mechanic, via settings or in-game skip option': LIMIT,
    'Include assist modes such as auto-aim and assisted steering': NA('No aiming or steering.'),
    'Provide a manual save feature': NA('Multiplayer state is saved by the referee every turn.'),
    'Provide an autosave feature': ('done', 'The referee saves every turn; the archive keeps each one.', []),
    'Allow a preference to be set for playing online multiplayer with/without others who are using accessibility features that could give a competitive advantage': NA('No such features.'),
    'Allow gameplay to be fine-tuned by exposing as many variables as possible': NA('Galaxy settings are the operator\'s.'),
    'Include every relevant category of impairment (motor, cognitive etc) amongst play-testing participants, in representative numbers based on age/demographic of target audience': ('apply', 'As the Intermediate play-testing guideline.', ['Deferred past v1.0 (Robert, 10 December 2026).']),
    'Allow settings to be saved to different profiles, at either game or platform level': NA('One profile per install.'),
    'Realtime text <-> speech transcription': NA('No voice chat.'),
    'Ensure that multiple simultaneous actions (eg. click/drag or swipe) are not required, and included only as a supplementary / alternative input method': LIMIT_PLUS('The launcher needs no drag or chorded input.'),
    'Ensure that all key actions can be carried out by digital controls (pad / keys / presses), with more complex input (eg. analogue, speech, gesture) not required, and included only as supplementary / alternative input methods': ('done', 'Mouse and keyboard only; no analogue, speech or gesture input anywhere.', []),
    'Ensure that all key actions can be carried out by digital controls (pads / keys / presses), with more complex input (eg. analogue, gesture) not required, and included only as supplementary / alternative input methods': ('done', 'Mouse and keyboard only; no analogue or gesture input anywhere.', []),
    'Do not make precise timing essential to gameplay: offer alternatives, actions that can be carried out while paused, or a skip mechanism': ('apply', 'Four-hour turns, and a turn is resolved by the referee, not in real time.', ['[x] As M5: the deadline is shown, and the last submission before it counts.']),
    'Avoid (or provide option to disable) any difference between controller movement and camera movement, such as weapon/walk bobbing or mouse smoothing': NA('No first-person camera.'),
    'Avoid placing essential temporary information outside the player’s eye-line': LIMIT,
    'Provide separate volume controls or mutes for effects, speech and background / music': LIMIT_PLUS('Check what the client\'s options offer and state it.'),
    'Allow a preference to be set for playing online multiplayer with players who will only play with / are willing to play without voice chat': NA('No voice chat.'),
    'Ensure that all important supplementary information (eg. the direction you are being shot from) conveyed by audio is replicated in text / visuals': LIMIT,
    'Include every relevant category of impairment (motor, cognitive etc) amongst play-testing participants, in representative numbers based on age / demographic of target audience': ('apply', 'As the Intermediate play-testing guideline (GAG-Gen-I2).', ['Deferred past v1.0 (Robert, 10 December 2026).']),
}

CATS = {'Motor': 'Mot', 'Cognitive': 'Cog', 'Vision': 'Vis', 'Hearing': 'Hea',
        'Speech': 'Spe', 'General': 'Gen'}
LEVELS = {'Basic': 'B', 'Intermediate': 'I', 'Advanced': 'A'}
MARK = {'apply': '- [ ]', 'done': '- [x]', 'limit': '- LIMIT', 'na': '- N/A'}


def gag_rows():
    cat = level = None
    n = 0
    for row in csv.reader(open(GAG, encoding='utf-8')):
        text = (row[1] if len(row) > 1 else '').strip().replace(' – ', ': ')
        if not text or text.startswith('(') or text == 'Guideline':
            continue
        if text in CATS:
            cat, level = text, None
            continue
        if text in LEVELS:
            level, n = text, 0
            continue
        if text.startswith('\u00a9') or text.startswith('Last updated') or text.startswith('Provided freely'):
            continue
        if cat and level:
            n += 1
            yield f'GAG-{CATS[cat]}-{LEVELS[level]}{n}', cat, level, text


def settled(d):
    """An item that applies is done once it has sub-items and every one is ticked."""
    if d and d[0] == 'apply' and d[2] and all(s.startswith('[x] ') for s in d[2]):
        return ('done',) + tuple(d[1:])
    return d


def render(head, d):
    d = settled(d)
    if d is None:
        return [f'- [ ] {head}', '  - TO TAILOR']
    status, note, subs = d
    lines = [f'{MARK[status]} {head}']
    if note:
        lines.append(f'  - N/A: {note}' if status == 'na' else f'  - {note}')
    for s in subs:
        lines.append(f'  - [x] {s[4:]}' if s.startswith('[x] ') else f'  - [ ] {s}')
    return lines


def main():
    counts = {}
    gag, cat, level = [], None, None
    for gid, c, lv, text in gag_rows():
        if c != cat:
            cat = c
            gag += ['', f'### {c}']
        if (c, lv) != (cat, level) or lv != level:
            level = lv
            gag += ['', f'#### {c}, {lv}', '']
        d = settled(G.get(text))
        k = d[0] if d else 'untailored'
        counts[k] = counts.get(k, 0) + 1
        gag += render(f'**{gid}** {text}', d)

    mitems, m_done = [], 0
    for section, items in M:
        mitems += ['', f'### {section}', '']
        for mid, req, source, subs in items:
            done = bool(subs) and all(s.startswith('[x] ') for s in subs)
            m_done += done
            mitems += [f'{MARK["done" if done else "apply"]} **{mid}** {req}', f'  - Source: {source}.']
            mitems += [f'  - [x] {s[4:]}' if s.startswith('[x] ') else f'  - [ ] {s}' for s in subs]
    n_m = sum(len(i) for _, i in M)

    order = ['apply', 'done', 'limit', 'na', 'untailored']
    totals = ['| Source | apply | done | limit | N/A | to tailor | total |',
              '|---|---|---|---|---|---|---|',
              f'| M items | {n_m - m_done} | {m_done} | 0 | 0 | 0 | {n_m} |',
              '| GAG | ' + ' | '.join(str(counts.get(k, 0)) for k in order)
              + f' | {sum(counts.values())} |']

    head = [
        '# Multiplayer experience checklist',
        '',
        'Joining, playing turns, losing the connection, keeping a seat, talking to '
        'other players, reporting them, and accessibility. Rerun the items a '
        'change touches: the launcher, the relay, the referee, the join notice, '
        'the site\'s player-facing pages.',
        '',
        'Written for the published game. Unchecked items are the gap to it.',
        '',
        '**Sources.** The M items are written in this project\'s words and cite '
        'their sources by ID, because those sources may not be reproduced: Xbox '
        'Requirements for Xbox Games v16.4 (Microsoft, September 2026), Epic Games '
        'Store testing guide, Pinelle, Wong, Stach, Gutwin, "Usability Heuristics '
        'for Networked Multiplayer Games" (ACM GROUP 2009), Fair Play Alliance and '
        'ADL, "Disruption and Harms in Online Gaming Framework" and its companion '
        'guides (December 2020), and the PEGI Online Safety Code. The GAG items '
        'reproduce the Game Accessibility Guidelines checklist '
        '(gameaccessibilityguidelines.com, spreadsheet last updated 20 September '
        '2017), which places no restriction on use beyond republishing it under '
        'another name. See `Checklist_Sources.md` for the comparison.',
        '',
        'Generated by `build_multiplayer_checklist.py` beside this file.',
        '',
        '## How to read an item',
        '',
        '- `- [ ]` applies and is not yet verified.',
        '- `- [x]` verified, with what verified it.',
        '- `- LIMIT` the original client cannot meet it without patching the '
        'binary. These are not failures to hide: they go into the accessibility '
        'statement (GAG-Gen-B1) so players know before they start.',
        '- `- N/A` does not apply, with the reason.',
        '',
        '**What no source covered.** No published checklist addresses a '
        'persistent galaxy that players join mid-game, abandoned empires, or '
        'recovering a seat after a reinstall. M2, M4, M7, M13 and M10 are written '
        'from this project\'s plan items for that reason.',
        '',
        '## Totals',
        '',
    ] + totals + ['', '## Multiplayer experience (M)'] + mitems + \
        ['', '## Accessibility (Game Accessibility Guidelines)'] + gag
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(head) + '\n')
    print(f'wrote {OUT}')
    for line in totals[2:]:
        print(line)


if __name__ == '__main__':
    main()
