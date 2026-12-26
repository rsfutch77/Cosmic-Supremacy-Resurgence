"""
build_ops_checklist.py: write the operations, release and privacy checklists
    python docs/verification/build_ops_checklist.py

Writes `4 - Operations_Checklist.md`, `5 - Release_Checklist.md` and
`6 - Privacy_Checklist.md`, whose items cite each other by ID. Source items
come from `ops_sources.py`, every item in order. Each gets one disposition:

    apply      a checkbox, with sub-items
    done       ticked, with what verified it
    cond       applies only if a pending decision goes that way (named)
    deviation  the design contradicts it on purpose, with the rationale
    na         not applicable, with the reason

A sub-item beginning "[x] " is ticked. OPS, REL and PRIV items are this
project's own, for what no source covers.

The privacy sources are regulators' guidance, quoted as published. Nothing here
is legal advice; a point not checked against the controlling text is marked
"unverified".
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ops_sources as src

OUT_OPS = os.path.join(HERE, '4 - Operations_Checklist.md')
OUT_REL = os.path.join(HERE, '5 - Release_Checklist.md')
OUT_PRIV = os.path.join(HERE, '6 - Privacy_Checklist.md')

AGE = ('the age-floor decision (PRIV-1)')
UNDER13 = ('the game is judged directed to children under 13, or the operator keeps an under-13 player '
           'after learning of them, which the 13+ floor and the COPPA-1 procedure are meant to prevent')


def NA(why):
    return ('na', why, [])


def COND(when, subs=()):
    return ('cond', f'Applies if {when}.', list(subs))


DAY_USAGE = ("7 to 8 December 2026, 8 seated accounts in three galaxies: 23,600 Firestore reads, 252 writes and 84 deletes; 11,800 relay requests from 43 addresses, 42 percent of them from the operator's own address (the referee and its launcher), using 1,700 instance-seconds; 109 MB downloaded from Storage, not counting the nightly backup; 20 MB from Hosting; 11 MB of logs. All of it is inside the no-cost allowances (the Firestore reads are about half the daily 50,000).")

NO_MOBILE = NA('No mobile or Apple app; the launcher is a Windows desktop program.')

# Firebase launch checklist
FB = {
    'FB-GBPF-1': ('apply', None, ['[x] The relay and the stores run against the Local Emulator Suite in their tests (`functions/emulators.py`).', '[x] Every relay deploy is preceded by the relay and store test suites: `functions/deploy.py` starts the emulators, runs the 19 suites in `functions/predeploy_tests.py`, and refuses to deploy when one fails; `--skip-tests` is for a relay already down (7 December 2026). Its first run caught two broken tests in `test_log_upload.py`, both fixed.']),
    'FB-GBPF-2': ('deviation', 'App Check is not enforced (Robert, 7 December 2026). A desktop launcher has no platform attestation provider, and the custom-provider route needs a secret in the launcher, which a player can extract. The relay\'s controls are instead: a signed-in, verified account for every galaxy, one seat per sign-in, per-sign-in and per-project caps, and the referee checking every submission.', ['[x] Evaluated and recorded: not enforced, for the reasons above.']),
    'FB-GBPF-3': ('done', 'Reviewed in `docs/verification/private/Security_Checklist.md` (ASVS and GSF, with the Firebase security checklist as a supplement).', []),
    'FB-GBPF-4': NA('No Remote Config. Feature rollout is per galaxy and per build (the `min_build` gate).'),
    'FB-GBPF-5': NA('Crashlytics has no desktop Python SDK. Crash reports are the launcher logs sent on request, and the client\'s minidumps.'),
    'FB-KYPP-1': ('done', 'The project is on the Blaze plan (relay deploy requires it).', []),
    'FB-KYPP-2': ('done', 'Robert confirms a budget with alerts is set up (14 November 2026).', []),
    'FB-KYPP-3': ('done', 'Noted: alerts are not caps. The auto-stop extension (FB-KYPP-4) is the cap.', []),
    'FB-KYPP-4': ('apply', None, ['[x] The auto-stop-billing extension is installed (its functions are listed in the project, 7 October 2026).',
                   '[x] Its threshold and what it does, checked 7 December 2026: the `cs-resurgence` budget ($100 a month, alerts at 50, 90 and 100 percent) posts to the extension\'s topic about every 20 minutes. At 100 percent the extension (functions-auto-stop-billing 2.0.0) unlinks the billing account from the project and does nothing else. Its permission test passed.',
                   '[x] Decide whether the stop stays at 100 percent of $100: it stays (Robert, 8 December 2026). The relay\'s $50 spend cap (FB-KYPP-5) trips first. Unlinking billing stops the relay and every paid service until billing is linked again, so the galaxies stop. Which services keep running is untested, because testing it takes the galaxies down. Google\'s cost-capping guide warns that resources may be deleted when billing is removed (unverified). The nightly PC copy (OPS-2) is the fallback.']),
    'FB-KYPP-5': ('apply', None, ['[x] The relay caps itself at 10 instances (`functions/main.py`).', '[x] A $50 monthly spend cap on Cloud Run Functions (Robert, 8 December 2026), set in the Firebase console and stored as the budget "Generated spend cap (Firebase Console)". At 100 percent the relay pauses for the rest of the month while Firestore, Storage and the website keep running, so it trips before the $100 billing stop (FB-KYPP-4). It also pauses the auto-stop extension\'s functions. Owners get emails at 50, 80 and 100 percent.']),
    'FB-KYPP-6': ('apply', None, ['[x] Record a measured day of usage against the estimates: ' + DAY_USAGE,
                                  '[x] Record what the month actually cost, from the Billing console: November 2026 cost $0.75, and December cost $0.65 by the 8th (Firebase console, Usage and billing).']),
    'FB-MSYF-1': ('deviation', 'One project, `cs-resurgence`, serves the live website and the galaxies, and tests run against emulators rather than a second project. A separate development project is the fix; until then deploys are scoped (`functions/deploy.py`, rules by hand).', []),
    'FB-MSYF-2': ('done', 'As FB-MSYF-3 to FB-MSYF-10.', []),
    'FB-MSYF-3': ('done', 'A lien blocks deleting `cs-resurgence` (resourcemanager.projects.delete, origin operator, created 8 October 2026). Remove it deliberately before any deletion.', []),
    'FB-MSYF-4': ('apply', None, ['[x] Tag `cs-resurgence` as Prod in the console. The console shows the Prod tag (8 December 2026).']),
    'FB-MSYF-5': NA('A personal project; a Google Cloud organization needs a domain the project does not have.'),
    'FB-MSYF-6': ('done', 'Robert confirms the project has a second Owner (14 November 2026).', []),
    'FB-MSYF-7': NA('One member.'),
    'FB-MSYF-8': ('apply', None, ['[x] Service accounts hold only what they use: `cs-relay` and `cs-referee` (Security_Checklist ASVS V13.2.2).', '[x] The default compute account, which relay builds run as, holds `roles/cloudbuild.builds.builder` only: Editor was removed before the v1.0.0 relay deploy, which built without it (10 December 2026).']),
    'FB-MSYF-9': ('apply', None, ['[x] Confirm the operator receives billing, quota and security alerts at an address they read (Robert, 8 December 2026). The referee alert policy emails the operator; budget and spend-cap emails go to the billing admins and project owners; every Firebase project alert (rules, plan limits) is on, by email and in the console.']),
    'FB-MSYF-10': ('apply', None, ['[x] Restrict the web API key (`server/fb_auth.py`) to Identity Toolkit and Secure Token, the only APIs the launcher calls with it (8 December 2026). The mobile app uses the same key for the same two. Over the 30 days before, the key was used for nothing else except four Geocoding calls, which were already refused. Both APIs answered normally after the change.', '[x] The Android key the console made for the mobile app still allows its default 25 APIs; restricting it moved to the release of the mobile app (`docs/Mobile_Companion_Plan.md`, One-time setup; Robert, 8 December 2026).']),
    'FB-FAL-1': NA('No Firebase AI Logic.'),
    'FB-GA-1': NA('No analytics.'), 'FB-GA-2': NA('No analytics.'), 'FB-GA-3': NA('No analytics.'),
    'FB-GA-4': NA('No analytics.'), 'FB-GA-5': NO_MOBILE,
    'FB-AC-1': NO_MOBILE, 'FB-AC-2': ('deviation', 'As FB-GBPF-2.', []),
    'FB-A-1': ('deviation', 'Anonymous authentication stays on as each install\'s identity until the player logs in, so a guest\'s galaxies move to the account. Every galaxy is played by account (Robert, 8 December 2026), so playing needs an email. Its risks are recorded in the security checklist (ASVS V7.3.1, V2.4.1).', ['Disable every other provider that is enabled and unused.']),
    'FB-A-2': COND('Google sign-in is added (plan H4)'),
    'FB-A-3': NA('Authentication sends no email: anonymous sign-in only.'),
    'FB-A-4': NA('No SMS.'), 'FB-A-5': NO_MOBILE, 'FB-A-6': NO_MOBILE,
    'FB-A-7': ('apply', None, ['[x] Prune the Authentication authorized domains to the ones in use (8 December 2026): `localhost`, for the launcher\'s Google sign-in, and `cs-resurgence.firebaseapp.com`, which hosts the email verification and password reset links. `cs-resurgence.web.app` was removed; nothing uses it.']),
    'FB-CF-1': ('done', 'Deny-all rules, deployed and read back on 7 October 2026 (Security_Checklist ASVS V8.3.1).', []),
    'FB-CF-2': NO_MOBILE,
    'FB-CM-1': NA('No Cloud Messaging.'), 'FB-CM-2': NA('No Cloud Messaging.'),
    'FB-CS-1': ('done', 'Deny-all rules, deployed and read back on 7 October 2026.', []),
}
for k in ('FB-C-1', 'FB-C-2', 'FB-C-3', 'FB-C-4', 'FB-C-5', 'FB-C-6', 'FB-C-7'):
    FB[k] = NA('No Crashlytics (FB-GBPF-5).')
FB.update({
    'FB-DL-1': NA('No Dynamic Links.'),
    'FB-FM-1': NA('No Firebase ML.'), 'FB-FM-2': NA('No Firebase ML.'),
    'FB-PM-1': NA('No Performance Monitoring.'), 'FB-PM-2': NA('No Performance Monitoring.'),
    'FB-RD-1': NA('No Realtime Database.'), 'FB-RD-2': NA('No Realtime Database.'), 'FB-RD-3': NA('No Realtime Database.'),
    'FB-RC-1': NA('No Remote Config.'),
    'FB-RC-2': ('done', 'The equivalent exists without Remote Config: a galaxy\'s `min_build` refuses an older launcher and says how to update.', []),
})

# The Update Framework: attacks on software update
UPDATER = 'The launcher updates itself (`release/updater.py`); a player can also download the zip from the release page.'
TUF = {
    'TUF-1': ('done', UPDATER, ['[x] The download page publishes the SHA-256 of each zip and explains how to check it (Website_Checklist R8).', '[x] Signed builds (M3) make a replaced file detectable by Windows itself.', "[x] The updater installs only a build signed by the project's identity (SS-5) whose SHA-256 matches the one the release publishes. It also needs the SHA-256 in the release notes to match the asset's digest, so the notes must carry it before `gh release create`."]),
    'TUF-2': ('apply', 'The launcher downloads turns and notes from the relay and Storage, and releases from the release page.', ['[x] The launcher caps the size of a turn, note or answer it will read, and stops reading past it (8 December 2026). The HTTP store reads at most `MAX_ANSWER_BYTES` (16 MB) of an answer and 64 KB of a refusal, and inflates a turn under the same 8 MB cap as a submission; the relay replies in `launcher.py` and the login answers in `fb_auth.py` are capped too (`test_answer_caps.py`).', '[x] The updater stops a download that runs past the size the release lists (`updater.download`, and no zip over `MAX_ZIP`).']),
    'TUF-3': ('done', UPDATER, ['[x] An update is one signed zip. The updater fetches no dependencies or plug-ins, at update time or at run time.']),
    'TUF-4': ('done', UPDATER, ["[x] The updater remembers only a version it read from a verified build, so an inflated number in the release listing cannot block later updates. It keeps no version at all: each check compares the listing with the running build, and installs only if the staged build's own stamp is newer."]),
    'TUF-5': ('apply', 'The analogue here is turns: a launcher served the same old turn must notice.', ['[x] Multiplayer_Checklist M8: a turn the launcher could not refresh is labelled with its age, as `turn 12 · cannot reach the galaxy, retrying; last reached 5m ago` (`unreachable_note`, `test_stalled_galaxy.py`).', '[x] An update check that could not reach the release page says so, rather than "up to date" (`test_updater`).']),
    'TUF-6': NA('No mirrors. One release page (GitHub) and one relay.'),
    'TUF-7': ('done', UPDATER, ["[x] The version, the zip and its SHA-256 all come from one release, never combined across releases. The zip must be offered under that release's tag."]),
    'TUF-8': ('done', None, ['[x] The update notice never points to a build older than the one running (`updater.is_newer`).', "[x] The updater never installs a build older than the one running. It checks the staged build's own stamp, not the listing.", "[x] A galaxy's `min_build` only rises. `galaxy_tool.set_min_build` refuses a lower one."]),
    'TUF-9': ('done', None, ['[x] The code-signing identity (M3) is the one key that vouches for every build. Keep it in a managed service (Azure Artifact Signing) behind an MFA-protected account, not as a file on the build PC. The key is in Azure Artifact Signing, with no file on the build PC, and the Azure sign-in that signed v0.8.0 used MFA (its token lists `mfa`, 26 November 2026).', '[x] The GitHub account that publishes releases has MFA. Two-factor is on (Robert, 26 November 2026).', '[x] The updater trusts the signing identity, not the download host, so a compromised GitHub account alone cannot ship a build the launcher installs.']),
    'TUF-10': ('done', None, ['[x] The update notice and the updater use one hard-coded release page, never a URL taken from the relay or a galaxy (`updater.FEED`, `launcher.UPDATE_URL`).']),
}

# Microsoft: minimising SmartScreen warnings
SS = {
    'SS-1': ('deviation', 'Not listing in the Microsoft Store (decided 8 October 2026). SmartScreen reputation comes from signing every release with one identity (SS-2, SS-5). Without a storefront there is no IARC rating, since IARC is reached only through a participating store; the age floor (PRIV-1) is stated by the project instead.', []),
    'SS-2': ('done', None, ['[x] Sign the launcher and the client on every release. Unsigned, Smart App Control can block the client outright (seen in Windows Sandbox, 5 October 2026). v0.8.0: all five exes read back Valid, signed by CN=Robert Futch and timestamped (25 November 2026).']),
    'SS-3': ('done', None, ["[x] Release order: build, sign, then zip, then compute the SHA-256. Nothing is patched after signing; the client's binary patches happen before. `build.ps1` patches the clients as it stages them, signs, then zips and hashes (v0.8.0 build log, 25 November 2026)."]),
    'SS-4': ('done', None, ["[x] The launcher behaves like an ordinary program: no bundled extras, no autostart, no elevation, nothing written outside its folder (REL-1). No autostart and no elevation (REL-2). Two exceptions stand: the zip carries Microsoft's WebView2 bootstrapper, run only when the runtime is missing, and the client writes `HKCU\\Software\\CosmicSupremacy` (REL-1). The code was read for anything else written outside the folder (8 December 2026): `data\\` falls back to `%LOCALAPPDATA%` only when the launcher's folder cannot be written (`find_data_dir`); the one-file launcher unpacks itself to `%TEMP%` while it runs and deletes that copy on exit, and the window keeps its WebView2 profile in a `%TEMP%` folder deleted on close (pywebview's private mode). Watched on the v1.0.0 zip, unzipped fresh (10 December 2026): Single Player, the Tutorial and the Demo added no registry key, Run entry, startup item, scheduled task, service or firewall rule, and the launcher's own temp folders were deleted on close. One thing is left behind: each Single Player game leaves the AI opponent's unpacked copy in `%TEMP%` (`_MEI…`, about 21 MB), because `stop_ai` terminates the one-file exe before it can delete it. v1.0.1 built the AI as a folder, which no launcher could update to: its DLLs are not signed like the launcher (release/updater.py verify). v1.0.2 keeps the one-file AI and lets it exit by itself, ending only its inner process if it does not (`end_ai`, `test_ai_stop`); watched on a v1.0.0 install updated to v1.0.2 (11 December 2026), Single Player left nothing in `%TEMP%` and changed nothing else. A signed build now fails if any .exe or .dll is not signed like the launcher.", "[x] The updater keeps to the same rules: no elevation, nothing written outside the launcher's folder. It stages under `update\\` beside the launcher and never touches `data\\` (`release/updater.py`, `test_updater`)."]),
    'SS-5': ('done', None, ['[x] One signing identity for every release; record it here once chosen. Azure Artifact Signing, subject `CN=Robert Futch, O=Robert Futch, L=Tucson, S=az, C=US`, pinned in `updater.SIGNER_SUBJECT` with its issuer and EKU.']),
    'SS-6': ('done', None, ['[x] The download page warns about the unrecognised publisher.', "[x] It also says to check that the publisher is Robert Futch before clicking Run anyway, and that Smart App Control need not be turned off (Website_Checklist R9)."]),
}

# ICO Age appropriate design code (Children's code)
UK_KIDS = 'UK children are likely to access the game, which the ICO judges by likelihood, not intent'
TEENS = ('Applies: the game is for ages 13 and up (decided 8 October 2026), and a player aged 13 to 17 '
         'is a child under the code.')


def KIDS(subs=()):
    return ('apply', TEENS, list(subs))
AADC = {
    'AADC-1': KIDS(['[x] Recorded as part of the DPIA: the risks to a child and the measures against them (`docs/DPIA.md`, section 6, 8 December 2026).', '[x] The operator approves the DPIA (Robert, 8 December 2026).']),
    'AADC-2': ('apply', TEENS, ['[x] Drafted: `docs/DPIA.md` (8 December 2026), in the steps of the ICO\'s DPIA template. The ICO\'s sample games DPIA was not read for it.', '[x] Its decisions taken, except the consultation (TIP-1.1), and approved by the operator (Robert, 8 December 2026).']),
    'AADC-3': ('apply', None, ['[x] Age floor decided: 13 and up (PRIV-1).', '[x] Assessed: the code\'s standards are applied to every player instead of establishing ages, which standard 3 allows (`docs/DPIA.md`, section 7).', '[x] No age or 13+ confirmation is asked at join; the floor is stated in the join notice and terms (Robert, 8 December 2026; DPIA decision 4).']),
    'AADC-4': ('apply', None, ['[x] The privacy page and the join notice are short and in plain language: the notice is eight lines with a link to each page, and the privacy page passed Website_Checklist Opquast 15 (3 December 2026).']),
    'AADC-5': KIDS(['[x] No streaks, rewards for daily return or time-pressure purchases: the game has no purchases, rewards or login bonuses, and a turn lasts four hours (checked in the launcher and server, 8 December 2026).']),
    'AADC-6': ('apply', None, ['[x] The community guidelines and terms are enforced as written (Multiplayer_Checklist M19 to M22, all done).']),
    'AADC-7': KIDS(['[x] Messages from other players in the galaxy stay on by default for everyone: diplomacy is the game, and text limits, blocking, reporting, removal and penalties apply (Robert, 8 December 2026; DPIA decision 2).']),
    'AADC-8': ('apply', None, ['[x] Collected: sign-in identifier, email address, player name, game state, messages, and launcher logs only when the player sends one. No age, location or payment. A Google login gives only the email from v1.0 (`fb_auth.GOOGLE_SCOPES`).', '[x] Every galaxy is played by account, so an email is required to play (Robert, 8 December 2026): it keeps a player\'s seats on a new PC and lets penalties and data requests follow them (`docs/DPIA.md`, section 5). New galaxies refuse guests (`galaxy_tool.py start`); the live ones at the v1.0 release.', '[x] Any new field is recorded in `docs/Data_Record.md` first.']),
    'AADC-9': ('apply', None, ['[x] Data is shared with no third party beyond Google: Firebase and Google Cloud as the hosting processor, and Google Analytics for visit counts and the relay\'s turn events, which carry no name, civ or email (`docs/Data_Record.md`).']),
    'AADC-10': NA('No geolocation is collected.'),
    'AADC-11': NA('No parental controls are offered.'),
    'AADC-12': NA('No profiling: no advertising and no recommendations. Analytics counts visits and active players and decides nothing about a player (TIP-4.1).'),
    'AADC-13': ('apply', None, ['[x] No prompt nudges a player to give more data or weaken a setting. An account is required to play, not nudged (AADC-8); the launcher\'s guest prompt says so.']),
    'AADC-14': NA('No connected toy or device.'),
    'AADC-15': ('apply', None, ['[x] A prominent way to ask for one\'s data or its deletion: the privacy page\'s Seeing, correcting or deleting your data, linked from the join notice, with the operator\'s steps in `docs/Runbook.md` (PRIV-4).', '[x] A way to report a concern: the guidelines page\'s report route, also linked from the join notice (Multiplayer_Checklist M20).']),
}

TIP = {
    'TIP-1.1': KIDS(['Ask beta players about who plays (age bands), as part of the DPIA: an anonymous survey in the Facebook group (DPIA decision 5). Deferred past v1.0 (Robert, 8 December 2026).']),
    'TIP-1.2': ('apply', None, ['[x] Documented: `docs/DPIA.md`, section 3 (8 December 2026). Not directed at children; teenagers who like strategy games will play it; under-13s possible but unlikely.']),
    'TIP-1.3': ('apply', None, ['Review the assessment once the beta survey shows who is playing. Deferred past v1.0 with the survey.']),
    'TIP-1.4': NA('No randomised rewards or loot boxes.'),
    'TIP-2.1': KIDS(['[x] As AADC-3: no age is established; the code\'s standards apply to every player (`docs/DPIA.md`, section 7).']),
    'TIP-2.2': KIDS(['[x] Investigated: ID checks and age estimation were considered and not adopted, since they would collect more than the game does, from every player (`docs/DPIA.md`, section 7).']),
    'TIP-2.3': NA('No age question is asked at join (AADC-3), so there is no declaration to retry.'),
    'TIP-3.1': KIDS(['Folded into the beta survey (TIP-1.1): what players want to know about their data, and whether the privacy page answers it (`docs/DPIA.md`, section 8). Deferred past v1.0 (Robert, 8 December 2026).']),
    'TIP-3.2': KIDS(['[x] Three layers, from a line to the full record: a note at each point of use, the privacy page, and `docs/Data_Record.md` (`docs/DPIA.md`, section 8, 8 December 2026).']),
    'TIP-3.3': KIDS(['[x] Bite-sized notes where data is asked for: the name, account and Send Log dialogs and the join notice. Videos and in-game screens are not possible in the original client (`docs/DPIA.md`, section 8, 8 December 2026).']),
    'TIP-4.1': ('apply', None, ['[x] No marketing or recommendations.', '[x] The site sets no analytics cookie in the UK, EEA and Switzerland.', '[x] The relay\'s turn events stay on for every player, as part of running the service, with no name, civ or email and the uid hashed with a secret key, under legitimate interests (Robert, 8 December 2026; DPIA decision 1).']),
    'TIP-4.2': ('done', 'Four-hour turns are natural breaks, and progress is saved by the referee every turn.', []),
    'TIP-4.3': NA('No product placement, advertising or sponsorship.'),
    'TIP-5.1': NA('No parental controls.'),
    'TIP-5.2': NA('No privacy settings to change.'),
    'TIP-5.3': KIDS(['[x] What other players see is the civ name the player chose, and nothing else (Multiplayer_Checklist M15). No account name is shown or searchable.']),
    'TIP-5.4': NA('No voice chat.'),
    'TIP-6.1': NA('No advertising.'),
    'TIP-6.2': NA('No profiling.'),
    'TIP-6.3': NA('No marketing, so creating an account asks for no consent beside it.'),
    'TIP-6.4': NA('No marketing.'),
    'TIP-7.1': NA('No offers or purchases.'),
    'TIP-7.2': KIDS(['[x] The guidelines page tells players to keep their own personal details out of messages, names and coats of arms (`support_guidelines.php.html`, 8 December 2026; live with the v1.0 site deploy).']),
    'TIP-7.3': NA('No social media competitions or partnerships.'),
    'TIP-7.4': NA('No click-through tracking.'),
    'TIP-7.5': NA('No purchases.'),
}

ICO = {
    'ICO-C-1': ('apply', 'As PRIV-2.', ['[x] `docs/Data_Record.md` (8 December 2026).']),
    'ICO-C-2': ('apply', 'As PRIV-2.', ['[x] `docs/Data_Record.md`: what, where, why, how long and who sees it, and that Google is the only processor (8 December 2026).']),
    'ICO-C-3': ('done', None, ['[x] Named for each use: contract for running the galaxy the player joined, legitimate interests for moderation, logs, security and analytics (`docs/Data_Record.md`, Lawful bases, 8 December 2026).', '[x] Checked against the ICO\'s guidance on contract, legitimate interests and children\'s information (10 December 2026): contract for a player under 18 needs the competence to enter one, so legitimate interests is the fallback for a player who lacks it (Robert, 10 December 2026). The privacy page states each basis, the legitimate interests and the right to object. Counsel\'s review is PRIV-8.']),
    'ICO-C-4': NA('Consent is not the basis relied on (ICO-C-3).'),
    'ICO-C-5': NA('As ICO-C-4.'),
    'ICO-C-6': COND('consent becomes a basis (ICO-C-3)'),
    'ICO-C-7': NA('No processing for vital interests.'),
    'ICO-C-8': COND('legitimate interests is the basis (ICO-C-3)', ['[x] Recorded: purpose, necessity and balance for each use (`docs/DPIA.md`, section 5).']),
    'ICO-C-9': ('deviation', 'Not registered, and no data protection fee is paid while the project has no revenue (Robert, 9 December 2026). Each release checks revenue, and above $100 the fee is reviewed again (Release_Checklist REL-8).', ['[x] Reviewed with PRIV-6 (Robert, 9 December 2026).']),
    'ICO-S-1': ('done', 'As the security checklist, which is that assessment; it is worked through in section 7 of the v1.0 plan (Robert, 9 December 2026).', []),
    'ICO-S-2': ('apply', None, ['[x] A short security policy: who is responsible, what is protected, how incidents are handled (`docs/Security_Policy.md`, 8 December 2026).', '[x] The operator approves it (Robert, 8 December 2026).']),
    'ICO-S-3': ('apply', 'One operator: responsibility is theirs; record it in the policy.', ['[x] Recorded: `docs/Security_Policy.md`, Who is responsible.']),
    'ICO-S-4': ('apply', None, ['[x] Google\'s terms for Firebase include its Data Processing and Security Terms, and services under the Google Cloud terms are covered by the Cloud Data Processing Addendum, with no separate acceptance (firebase.google.com/support/privacy, read 8 December 2026). The project\'s Data privacy settings show no terms to accept.', '[x] Google Analytics is under its own terms (`docs/Security_Policy.md`, Processors).']),
}

COPPA = {
    'COPPA-1': ('apply', None, [
        '[x] The game is for ages 13 and up (decided 8 October 2026), so it is not meant for children under 13. The reasoning is in `docs/DPIA.md`, section 3, against the factors in 16 CFR 312.2, directed to children (1) (read 8 December 2026).',
        '[x] Procedure when the operator learns a player is under 13 (actual knowledge): delete their data the same day, reset the civ name, and tell them their account is suspended, with the reason given if they ask (`docs/Runbook.md`, A player who is under 13; Robert, 8 December 2026). The empire stays in a Ranked galaxy, unplayed.',
        '[x] Read against 16 CFR 312.2 (8 December 2026): personal information includes an email address (online contact information), a first and last name, a persistent identifier that can recognise a user over time and across sites or services, and a screen name where it works like online contact information. The project holds the email and the sign-in id; civ names are seen by other players. The rule defines an operator as one running a site or service for commercial purposes; whether a free, non-commercial game is one is for counsel (PRIV-8).']),
    'COPPA-2': COND(UNDER13, ['The privacy page (PRIV-3) meets COPPA\'s content requirements.']),
    'COPPA-3': COND(UNDER13),
    'COPPA-4': COND(UNDER13),
    'COPPA-5': COND(UNDER13),
    'COPPA-6': ('apply', None, ['[x] A written retention and deletion schedule: PRIV-5, the privacy page and `docs/Data_Record.md`; deletion steps in `docs/Runbook.md`.']),
}

# Items no source covers.
OPS = [
    ('OPS-1', 'An incident process: what counts as an incident, how severe it is, who acts, how players are told, and that each serious one gets a written review.',
     'PagerDuty Incident Response documentation (severity levels, roles, external communication, postmortem template)',
     ['[x] Define three severities: a galaxy stalled or data at risk; a feature broken for everyone; a problem for one player. Each with who acts and how fast (`docs/Runbook.md`, Incidents; Robert approved, 7 December 2026).',
      '[x] Where players are told: the launcher\'s news panel and the Facebook group, and a paused galaxy\'s close reason on its row (`docs/Runbook.md`, Incidents).',
      '[x] Postmortems: the 29 September turn-23 stall, the 5 October Smart App Control block and the 26 November sandbox stall (a wipe left a governor that crashed the tick) each get a short written review. All three are in `docs/verification/private/Postmortems.md`, which is not tracked; the turn-23 one holds only what the record has, since its cause and fix were never written down.']),
    ('OPS-2', 'Every live galaxy can be restored from what Firebase holds, and the restore has been tried.',
     'Google Cloud Well-Architected Framework, Reliability pillar, principle 8 (test data-loss recovery)',
     ['[x] The referee survives a reboot with its local files deleted, because the galaxy is in Firebase.',
      '[x] Restore a galaxy to an earlier turn from its archive on a copy, and record the steps. `server/dev_tools/restore_galaxy.py` restored the sandbox at turn 170 into a folder on 14 November 2026; the copy\'s hash matches the archive\'s turn-169 `hash_out`, and the operator page reads it. The steps are in its docstring.',
      '[x] Decide whether Firestore and Storage need backups beyond the archive (Robert, 7 December 2026: tighten in the project and keep a copy outside it). Firestore has delete protection, seven days of point-in-time recovery, a daily backup kept 14 days and the weekly one kept 98; Storage keeps deleted files seven days. A nightly task copies Firestore and Storage to the operator\'s PC, keeping 14 days (`offsite_backup.py`, `test_offsite_backup.py`).',
      '[x] The PC copy restores: the first live snapshot (745 documents, 2,402 objects) was restored into the emulators, every count matched, and each of the three galaxies read its current turn (7 December 2026).']),
    ('OPS-3', 'Recovery is tested, not assumed: the referee is stopped, killed and restarted on purpose and the galaxy carries on.',
     'Google Cloud Well-Architected Framework, Reliability pillar, principle 7 (test recovery)',
     ['[x] Turn 23 stall (29 September 2026): the worker retried, and the turn published once the cause was fixed.',
      '[x] Kill the referee on purpose in the middle of a tick, on a copy of a galaxy, and watch the restarted worker close that turn once and only once (7 December 2026). The PC backup of mini-sandbox was restored into the emulators and its turn 122 made due. The worker was killed with its client and server seven seconds into the tick. The galaxy stayed on turn 122 with nothing written for 123. Restarted, the worker found the turn overdue, closed it at once and published turn 123: one publish, one archive record for 122, nothing for 124, and the next deadline set a turn ahead.',
      '[x] A failure that repeats identically three times in a row on a turn writes a WARNING to the project\'s `referee-repeat` log, once per error, and the worker keeps retrying (`referee_worker.alert_repeat`, `test_referee_worker.py`, 7 December 2026; Security_Checklist ASVS V16.5.3).',
      '[x] A log-based alert policy, "A referee failure repeats", emails the operator on any `referee-repeat` entry, on the channel the `arms` and `end-vote` alerts use; a probe entry was written to check it (7 December 2026). The live referee writes it once restaged from a release that carries this.']),
    ('OPS-4', 'The operator learns of a stalled galaxy without having to look.',
     'This project; no source covers a home PC acting as the referee',
     ['[x] The operator page marks itself stale.',
      '[x] The relay answers `/_health` with no token: 200 while every open galaxy is on time, 503 naming any galaxy whose turn is overdue by more than one turn length (`test_relay_health.py`). It runs off the referee\'s machine, so it still answers when that machine is off.',
      '[x] A Cloud Monitoring uptime check, "Relay health (/_health)", calls `https://relay-r5t6py5oxa-uw.a.run.app/_health` every 15 minutes from every checker region. The alert policy "A galaxy turn is overdue, or the relay is down" emails the operator when more than one region sees a failure, so a relay outage alerts as well. First results passed (26 November 2026).',
      '[x] Email is enough; no push to the Google Cloud app (Robert, 29 November 2026).']),
    ('OPS-5', 'The referee\'s machine is a known single point of failure, and its failure modes have a plan: power loss, ISP loss, Windows Update reboots, the operator travelling.',
     'This project; no source covers a home PC acting as the referee',
     ['[x] Move the referee to a cloud VM (the next phase) or to the Windows Sandbox once the client is signed: the sandbox, below.',
      '[x] The Windows Sandbox runs the live referee since the client is signed (14 November 2026).',
      '[x] Cloud VM spike (21 November 2026): an e2-medium Windows Server 2022 VM with no GPU and no service account ran the staged referee (f1bfc7c) on a folder copy of the sandbox at turn 213 and closed two turns, 240 and 236 seconds each. The client ticks on software rendering in 34 seconds against 22 at home; fog is about 19 seconds per civ against 4, on a shared core. List price is about $0.034 an hour for the machine plus $0.046 per vCPU-hour for the Windows licence, before the disk.',
      '[x] Decided 21 November 2026: the home sandbox stays the referee and a cloud VM is its cold standby. `server/standby/standby_vm.py` prepares the bundle after each restage, starts and stops the VM, and holds a marker in the bucket that keeps bootstrap.ps1 idle on whichever host does not hold the galaxies; its docstring has the switchover steps.',
      '[x] Restage so the bootstrap.ps1 in the live sandbox reads the standby marker, then run `standby_vm.py prepare` after every restage: the v0.9.1 restage (5 December 2026) carries the marker check, and `prepare` uploaded its stage (ed2dd98) on 7 December 2026.',
      '[x] Write down what happens to each live galaxy in each case, and what players are told (`docs/Runbook.md`, Incidents, 7 December 2026).']),
    ('OPS-6', 'The project does not depend on one person\'s memory: the runbook is written and someone else could follow it.',
     'Firebase launch checklist FB-MSYF-6 (more than one owner), extended to knowledge',
     ['[x] Write the runbook: starting, closing and restoring a galaxy, rebinding a seat, deploying the relay, moderation, and incidents (`docs/Runbook.md`, 7 December 2026).',
      '[x] Putting a restored turn back over a live galaxy is scripted: `server/dev_tools/rewind_galaxy.py`, in the runbook (8 December 2026). It refuses an open galaxy, a copy of another turn, a changed roster, and a civ seated or taken back after the turn, and sets the later turns aside rather than deleting them. Rehearsed on the PC backup of mini-sandbox in the emulators: rewound from turn 122 to 120 keeping the orders for 120, the referee closed 120 again and published a turn 121 with the same canonical hash as the original (fbe02ee2).',
      '[x] Rebinding a seat, with the evidence a player must show (`docs/Runbook.md`, 6 December 2026).']),
    ('OPS-7', 'Cost stays inside the budget at the target scale, with headroom.',
     'Firebase launch checklist FB-KYPP',
     ['[x] A measured day at beta scale, against the free-tier allowances and the budget (FB-KYPP-6).',
      '[x] At 300 players a month costs about $36 to $48, and at most about $74, inside the $100 budget (10 December 2026). From 3 to 9 December, 8 seated accounts: per day 11,060 relay requests, 1,636 billable relay seconds, 25,600 Firestore reads, 259 writes, and 42 MB downloaded from Storage (155 MB at most). At list prices read that day (Cloud Run $0.000024 a vCPU-second and $0.40 a million requests after the monthly allowance; Firestore nam5 $0.06 per 100,000 reads after 50,000 a day), the relay costs about $20 a month and at most about $46, inside its $50 spend cap, Firestore about $17, Storage $0 to $9 past 100 GB free, Hosting up to $2. The most scales every request, the operator\'s and the referee\'s among them, and lets none overlap; the likely figure scales players\' requests only and lets them share relay time. The Cloud Storage and Cloud Logging pricing pages were not read, nor the Cloud Run tier of us-west1; the Cloud Run allowance belongs to the billing account, which other projects share. Measuring again at 30 players is in Not in v1.0 of the v1.0 plan.']),
]

REL = [
    ('REL-1', 'The launcher installs and uninstalls cleanly: unzipping is installing, deleting the folder is uninstalling, and nothing is left behind.',
     'Windows Desktop App Certification Requirements v3.3 (Microsoft, 2014), requirement group 5 (clean, reversible install), paraphrased',
     ["[x] The download page says nothing is written outside the folder. Check it: where the identity file, logs, the client's files and any registry keys go. Checked 25 November 2026: the identity file and logs stay in `data\\`, but the client writes `HKCU\\Software\\CosmicSupremacy` (window positions and proxy settings), and `data\\` falls back to `%LOCALAPPDATA%\\CosmicSupremacyResurgence` when the folder is not writable. The page names both since the v0.8.0 deploy.",
      '[x] If anything is written to `%APPDATA%` or the registry, the page and the uninstall note say so. The uninstall note names the registry key and the `%LOCALAPPDATA%` folder (live 26 November 2026).']),
    ('REL-2', 'The launcher runs without administrator rights, does not start with Windows, and keeps user data where a standard user can write it.',
     'Windows Desktop App Certification Requirements v3.3, requirement groups 9 and 10, paraphrased',
     ['[x] The launcher and the client run as `asInvoker` (no elevation prompt). The release tests started every client unattended, and the click-through raised no prompt (25 November 2026).',
      '[x] Unzipping into `C:\\Program Files` fails for a standard user because the data folder is inside it: say so on the download page, or move user data to `%LOCALAPPDATA%`. The launcher moves `data\\` to `%LOCALAPPDATA%\\CosmicSupremacyResurgence` when its folder is not writable.',
      '[x] No autostart entry.']),
    ('REL-3', 'Every release is reproducible from the repository and documented: version, release notes, the zip, and its SHA-256 on the release page and the download page.',
     'Apache "Release Download Pages for Projects"; NIST SP 800-218 SSDF practice PS (protect the software)',
     ['[x] `release/build.ps1` builds from a clean checkout at a tagged commit. v0.8.0 from a worktree at the tag, stamped `9ef557b` with no `+` (25 November 2026).',
      '[x] The release notes name what changed for players (`release/RELEASE_NOTES_v0.8.0.md`).',
      "[x] The download page and the release page agree (Website_Checklist R8). v0.8.0: the same zip, size and SHA-256 on both, and the release asset's digest matches (26 November 2026)."]),
    ('REL-4', 'Each release is checked against the antivirus engines players use, and false positives are reported to the vendor before the release is announced.',
     'Microsoft Security Intelligence file submission (software developer, expected "clean")',
     ["[x] Submit a release to Microsoft Defender only when a player reports a detection or VirusTotal shows Microsoft flagging it (Robert, 1 December 2026); a regular release is checked on VirusTotal alone. v0.8.0: the whole zip submitted as a software developer, as clean, on 26 November 2026. Microsoft's analysts found no detection and no telemetry for it and closed the submission with no action (seen 28 November 2026).",
      '[x] Scan with a multi-engine scanner and record the result; report false positives to each vendor that flags it. v0.8.0 on VirusTotal, 26 November 2026: 0 of 44 engines flagged the zip, 22 timed out, and 7 could not read a zip. VirusTotal does not scan the files inside a zip this size, so the five exes were not scanned on their own. v0.9.0, 1 December 2026: the zip, the original client, Player and Resurgence are clean; APEX flags the launcher, and APEX and Zillya (Trojan.Stealer.Win64.2764) flag the AI opponent, the two PyInstaller builds, both signed. Published as false positives; the report to Zillya is drafted in `private/False_Positive_Reports_v0.9.0.md`, and APEX lists no contact on VirusTotal. v1.0.0, 10 December 2026: the same two engines on the same two exes, and Zillya on the zip as well (Trojan.Stealer.Win64.2764, for the AI exe inside it); the original client, Player and Resurgence are clean. The reports are drafted in `private/False_Positive_Reports_v1.0.0.md`, which replaces the unsent v0.9.0 draft. v1.0.1, 11 December 2026: APEX on the launcher, Zillya on the AI exe and the zip; the AI exe is no longer flagged by APEX now that it is built as a folder. v1.0.2, 11 December 2026: not scanned, a small patch to the launcher (Robert). v1.0.6, 24 December 2026, five days after it was published: Zillya reads the zip, the launcher and the AI exe and flags none of them; APEX flags the launcher and the AI exe again, and cannot read the zip; the original client, Player and Resurgence are clean. v1.0.7, 25 December 2026: not scanned, a patch to the merge rules (Robert).',
      "[x] Scan each exe on its own through VirusTotal's API, since the zip is too big for the site to scan the files inside it. `release/vt_scan.py <zip>` sends the zip and every exe in its staged folder, paced to the public API's 4 requests a minute (non-commercial use, 500 a day), and writes `<zip>.virustotal.json`. First run on v0.9.0, 1 December 2026: 16 requests.",
      "[x] Report the Zillya false positive. Sent to Zillya's support, who accepted the file and passed it to their antivirus laboratory (reply of 21 December 2026, no verdict from the laboratory yet). Zillya no longer flags the AI exe or the zip on v1.0.6 (24 December 2026).",
      "Report the APEX false positive on the launcher and the AI exe: find where APEX takes reports."]),
    ('REL-5', 'Each release passes the verification checklists that cover what changed before it is published.',
     'This project',
     ['Singleplayer_UI_Checklist for the client and the launcher\'s single-player path.',
      'Multiplayer_Checklist M items for joining and playing a turn against a live galaxy.',
      'Security_Checklist items that name the launcher.',
      '[x] When `wipe_civ.py`, `abandonment.py` or `referee.tick` changed: `server/dev_tools/wipe_acceptance.py prepare --case governed`, then `ticks --turns 3 --runs 1`, with the client leased and `cs_server` listening on 8888. It passes when the wiped galaxy reaches turn 3 with the referee\'s repair off; a wipe that leaves its planets\' governor links closes the client (26 November 2026 sandbox stall). v0.9.0 at the tag, 1 December 2026: the wiped galaxy reached turn 3 with the repair off.']),
    ('REL-6', 'A signing option is chosen that the operator can actually enrol in.',
     'Microsoft Learn, "Code signing options for Windows app developers" (29 August 2026)',
     ["[x] Azure Artifact Signing (about $9.99 a month) accepts individuals in the USA and Canada only; check the operator's eligibility. Robert is enrolled and has signed every release since v0.7.0.",
      '[x] Record the choice in `docs/DEVELOPMENT.md` under Building a release (Release checklist step 3).']),
    ('REL-7', 'The live referee runs the released code. The sandbox runs a staged copy, so a release that is not restaged leaves the referee on the old merge rules.',
     'This project',
     ['[x] The referee is restaged from the tag with `server\\sandbox\\stage.ps1` and restarted between turns (`docs/DEVELOPMENT.md`, Release checklist step 10). v0.8.0 staged as `9ef557b` and the sandbox restarted at 23:56 on 25 November 2026, between turns.',
      "[x] `C:\\CSReferee\\out\\bootstrap.log` names the tag's commit, with no `+`, and the next turn closes under it. It says `stage commit 9ef557b`, and the sandbox galaxy published turn 235 under it at 01:47 on 26 November 2026."]),
    ('REL-8', 'Each release checks whether the project has revenue, since revenue above $100 means the ICO data protection fee is reviewed again (Privacy_Checklist ICO-C-9).',
     'This project; the $100 trigger is the operator\'s, not a figure from the ICO',
     ['[x] At each release: the game is still free, with no revenue, or the ICO fee is reviewed. v1.0.0: still free, no revenue (Robert, 10 December 2026).']),
]

PRIV = [
    ('PRIV-1', 'The age floor is decided and stated: the age the game is for, and what is done about younger players.',
     'ICO Children\'s code standard 3; FTC COPPA step 1; PEGI Online Safety Code provision 2',
     ['[x] Decided 8 October 2026: teens and up, 13+. Players aged 13 to 17 make the ICO Children\'s code apply; under-13s are excluded, which keeps COPPA\'s consent steps out of scope (COPPA-1).',
      '[x] Stated in the join notice (`server/beta_notice.txt`, every release since v0.7.2) and in the terms, whose Privacy section is the privacy page. Live, checked 26 November 2026.']),
    ('PRIV-2', 'A record of the personal data the project holds: what, where, why, for how long, and who can see it.',
     'ICO controllers checklist (information audit; documentation)',
     ['[x] Written: `docs/Data_Record.md` (8 December 2026), read from the code and the live project. It covers the sign-in record and email, seats, names, messages, orders, notes, join requests, moderation, coats of arms, Fame, launcher logs, request logs with IP addresses, the relay\'s turn events and the site\'s analytics, the backups, and what stays on a player\'s PC and the referee\'s PC.',
      '[x] For a Google login, Firebase Auth keeps the Google account id, email, name and photo link (read from the 10 Google accounts, 8 December 2026). From v1.0 the launcher asks Google for the email only (Robert, 8 December 2026).']),
    ('PRIV-3', 'A privacy page, linked from the launcher, the join notice and every page of the site.',
     'ICO Children\'s code standard 4; FTC COPPA step 2; Opquast 15; PEGI provision 1',
     ['[x] Written from PRIV-2, in plain language: the Privacy section of `site/overrides/support_terms.php.html` (v0.3).',
      '[x] Linked from every page\'s footer, and named in the launcher\'s account dialogs as text.',
      '[x] Linked from the join notice (`server/beta_notice.txt`, every release since v0.7.2).',
      '[x] A way to ask for data or deletion that does not go through a public GitHub issue: a private message to an admin of the Facebook group, on the terms and contact pages (14 November 2026).',
      '[x] The page matches `docs/Data_Record.md` (8 December 2026): it names coats of arms and Fame, says what is kept until a player asks for deletion, and says backups hold a copy for up to 98 days, a sent log included.']),
    ('PRIV-4', 'A player can ask for their data and its deletion, and the operator has a procedure that works with anonymous identities.',
     'ICO Children\'s code standard 15; ICO controllers checklist; FTC COPPA step 5',
     ['[x] The player gives their player code and presses Send Log, which arrives under their own sign-in and so shows the request is theirs; `server/dev_tools/data_request.py find --code` lists what the project holds for it: the Auth record, every galaxy field naming the uid, join requests and answers, logs and coats of arms, and names the civs whose name and messages are in past turns (`test_data_request.py`).',
      '[x] Deletion, when the player\'s civ name and messages are inside every other player\'s copy of past turns: the operator renames the civ in future turns and deletes the Auth record, seat, join requests, logs and coat of arms; past turns already served stay as they are. A policy, carried out by hand when asked, with no tool (Robert, 29 November 2026).']),
    ('PRIV-5', 'A retention schedule, applied automatically where possible.',
     'FTC COPPA step 6 (written retention and deletion policy); ICO data minimisation',
     ['[x] Launcher logs and the daily log counts carry `expire_at` (`LOG_KEEP_DAYS`, `LOG_QUOTA_KEEP_DAYS`).',
      '[x] The TTL policies on `beta_logs` and `beta_log_quota` are enabled (`functions/deploy.py`); `gcloud firestore fields ttls list` shows both ACTIVE (8 December 2026).',
      '[x] Submissions are pruned at each publish to the last `SUBMISSION_TURNS_KEPT` turns. A closed galaxy keeps its last ones (see the next item).',
      '[x] Accounts, seats, join requests, coats of arms and Fame are kept until the player asks for deletion, and a galaxy\'s turns as long as the galaxy, after it ends too; the privacy page says so (Robert, 8 December 2026).',
      '[x] The referee\'s local log rotates through 5 files of 4 MB (`referee_worker.py`), and its working copies are overwritten each tick.',
      '[x] Backups: Firestore point-in-time recovery 7 days, daily backups 14 days, weekly 98; Storage soft delete 7 days; the PC copy 14 days (read 8 December 2026).',
      '[x] Cloud Logging retention for the relay: 30 days, the `_Default` bucket (read 8 December 2026).']),
    ('PRIV-6', 'Which data protection laws apply is established, not assumed.',
     'This project; regulators\' guidance',
     ['[x] Reviewed by Robert, 9 December 2026. UK GDPR and EU GDPR for players in the UK and EU, given a non-commercial operator outside both. Unverified: whether Article 27 (a representative in the UK or EU) applies, and the age of digital consent under GDPR Article 8, which varies by member state. Check against the regulation text or with counsel.',
      '[x] Reviewed by Robert, 9 December 2026. US COPPA (COPPA-1). US state laws such as CCPA are very likely out of scope for a non-commercial project below their thresholds; confirm the thresholds against the statute.']),
    ('PRIV-7', 'The UK Online Safety Act duties for user-to-user services are assessed, since players can message each other.',
     'Ofcom, "Gaming: know the online safety risks, the rules, and how to comply" and the Illegal Content Codes of Practice for user-to-user services',
     ['[x] Ofcom\'s Regulation Checker (ofcom.org.uk/os-toolkit/regulation-checker), submitted by Robert on 9 December 2026: the Act does not apply. Answers: the UK is not a target market (no UK marketing, revenue, content or domain) and the service has no significant number of UK users, so no links with the UK. Ofcom calls the result indicative, not legal advice.',
      '[x] The basis for no significant number of UK users: a small player base and no UK marketing. UK numbers cannot be measured: Analytics shows no UK or EU visitors in 90 days, most likely because the site sets no analytics cookie there, and the relay records no location (9 December 2026).',
      '[x] The checker did not ask the Act\'s third test, a service usable from the UK with a material risk of significant harm to UK users. Judged not met, given the measures in `docs/DPIA.md`, section 6; unverified, for counsel (PRIV-8).',
      '[x] Assess again when UK players become known or the player base grows (OPS-7). If in scope then: an illegal content risk assessment, and the reporting and complaints measures (overlapping Multiplayer_Checklist M19 to M22).']),
    ('PRIV-8', 'The privacy page and the terms are reviewed by counsel before the public release.',
     'Checklist_Sources section 6',
     ["Deferred past v1.0 (Robert, 10 December 2026): v1.0 is released on the operator\'s review and the check of the lawful bases against the ICO\'s guidance (ICO-C-3)."]),
    ('PRIV-9', 'The rights holder\'s permission for the revival is recorded, along with what it covers (the client, the art, the manual, the name).',
     'This project; no checklist covers reviving an abandoned game',
     ['[x] What it covers is recorded in the private marketing plan, under Permission, 19 November 2026: the rights are his alone, and it covers all original files, the client and galaxy files included, and the art. The name and a store listing are not covered yet.',
      '[x] His original message is kept as received, with its headers, and a copy is off the operator\'s PC (Robert, 9 December 2026).',
      '[x] The README says "Permission was granted to re-publish them", and nothing more (Robert, 9 December 2026). The site keeps its unofficial wording.']),
]

MARK = {'apply': '- [ ]', 'done': '- [x]', 'cond': '- COND', 'deviation': '- DEVIATION', 'na': '- N/A'}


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


def section(title, items, table, counts, label):
    out, current = ['', f'### {title}'], None
    c = counts.setdefault(label, {})
    for iid, sect, text in items:
        if sect != current and sect != title:
            current = sect
            out += ['', f'#### {sect}', '']
        elif current is None:
            current = sect
            out += ['']
        d = settled(table.get(iid))
        k = d[0] if d else 'untailored'
        c[k] = c.get(k, 0) + 1
        out += render(f'**{iid}** {" ".join(text.split())}', d)
    return out


def authored(items, counts, label):
    out = ['']
    c = counts.setdefault(label, {})
    for iid, req, source, subs in items:
        k = 'done' if subs and all(s.startswith('[x] ') for s in subs) else 'apply'
        c[k] = c.get(k, 0) + 1
        out += [f'{MARK[k]} **{iid}** {req}', f'  - Source: {source}.']
        out += [f'  - [x] {s[4:]}' if s.startswith('[x] ') else f'  - [ ] {s}' for s in subs]
    return out


def write_doc(path, title, intro, sources, body, counts):
    order = ['apply', 'done', 'cond', 'deviation', 'na', 'untailored']
    totals = ['| Source | apply | done | cond | deviation | N/A | to tailor | total |',
              '|---|---|---|---|---|---|---|---|']
    for name, c in counts.items():
        totals.append(f'| {name} | ' + ' | '.join(str(c.get(k, 0)) for k in order)
                      + f' | {sum(c.values())} |')
    head = [f'# {title}', ''] + intro + [
        '',
        'Written for the published game. Unchecked items are the gap to it.',
        '',
        '**Sources**, each reproduced or paraphrased as its licence allows:',
        '',
    ] + [f'- {s}' for s in sources] + [
        '',
        'Generated by `build_ops_checklist.py` from `ops_sources.py`, beside this '
        'file. The same script writes `4 - Operations_Checklist.md`, '
        '`5 - Release_Checklist.md` and `6 - Privacy_Checklist.md`, because their '
        'items cite each other by ID.',
        '',
        '## How to read an item',
        '',
        '- `- [ ]` applies and is not yet verified.',
        '- `- [x]` verified, with what verified it.',
        '- `- COND` applies only if a condition holds; the item names it.',
        '- `- DEVIATION` the design contradicts it on purpose; the rationale follows.',
        '- `- N/A` does not apply, with the reason.',
        '',
        '## Totals',
        '',
    ] + totals + body
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(head) + '\n')
    print(f'wrote {os.path.basename(path)}')
    for line in totals[2:]:
        print('  ' + line)


def main():
    c_ops, c_rel, c_priv = {}, {}, {}
    ops = (section('Firebase launch checklist', src.firebase_launch(), FB, c_ops, 'Firebase launch checklist')
           + ['', '### Operating the service (OPS)'] + authored(OPS, c_ops, 'OPS items'))
    rel = (section('Minimising SmartScreen warnings (Microsoft)', src.smartscreen(), SS, c_rel, 'Microsoft SmartScreen')
           + section('Attacks on software update (The Update Framework)', src.tuf_attacks(), TUF, c_rel, 'TUF attacks')
           + ['', '### Releasing the launcher (REL)'] + authored(REL, c_rel, 'REL items'))
    priv = (['', '### Decisions and records (PRIV)'] + authored(PRIV, c_priv, 'PRIV items')
            + section("ICO Age appropriate design code (Children's code), the 15 standards", src.ico_aadc(), AADC, c_priv, "ICO Children's code")
            + section('ICO top tips for games designers', src.ico_games_tips(), TIP, c_priv, 'ICO games tips')
            + section('ICO controllers checklist (lawful basis and transparency)',
                      src.ico_checklist('ico_controllers_checklist.md', 'ICO-C'), ICO, c_priv, 'ICO controllers')
            + section('ICO information security checklist (first section)',
                      src.ico_checklist('ico_information_security_checklist.md', 'ICO-S'), ICO, c_priv, 'ICO security')
            + section('FTC COPPA six-step compliance plan', src.ftc_coppa(), COPPA, c_priv, 'FTC COPPA'))

    write_doc(OUT_OPS, 'Operations checklist', [
        'Running the service: the Firebase project, cost, incidents, recovery, and '
        'the referee machine. Section 4 of `0 - Checklist_Sources.md`. Rerun the '
        'items a change to the project, the relay or the referee touches.'],
        ['Firebase launch checklist (Google, updated 24 September 2026), CC BY 4.0, items reproduced.',
         'Cited and paraphrased: PagerDuty Incident Response documentation; Google Cloud Well-Architected Framework, Reliability pillar.'],
        ['', '## Operations'] + ops, c_ops)

    write_doc(OUT_REL, 'Release checklist', [
        'Releasing the Windows launcher: signing, SmartScreen, update integrity, '
        'install and uninstall, and the release steps. Section 5 of '
        '`0 - Checklist_Sources.md`. Run before every release.'],
        ['Microsoft Learn, "SmartScreen reputation for Windows app developers" (2026), CC BY 4.0, items reproduced; "Code signing options for Windows app developers" (29 August 2026), cited.',
         'The Update Framework specification v1.0.36 (5 August 2026), Community Specification License 1.0, the attack list reproduced.',
         'Cited and paraphrased: Windows Desktop App Certification Requirements v3.3; Apache "Release Download Pages for Projects"; NIST SP 800-218.'],
        ['', '## Release'] + rel, c_rel)

    write_doc(OUT_PRIV, 'Privacy checklist', [
        "Handling players' data: the age floor, what is held and for how long, "
        "players' rights, children's privacy, and online safety duties. Section "
        '6 of `0 - Checklist_Sources.md`.',
        '',
        "**Not legal advice.** This checklist quotes regulators' guidance as "
        'published. Whether a law applies, and what it requires, is for the '
        'controlling text or counsel (PRIV-6, PRIV-8). Points not checked against '
        'the controlling text say "unverified".'],
        ['ICO, "Age appropriate design: a code of practice for online services", the 15 standards, and "Top tips for games designers", Open Government Licence v3.0, reproduced.',
         'ICO controllers checklist and information security checklist, OGL v3.0, the statements reproduced. The saved copies hold the first section of each; the rest is online and still to be gone through.',
         'FTC, "Children\'s Online Privacy Protection Rule: A Six-Step Compliance Plan for Your Business" (May 2026), a US Government work, the steps reproduced.',
         "Cited: Ofcom's online safety guidance for games; PEGI Online Safety Code."],
        ['', '## Privacy'] + priv, c_priv)


if __name__ == '__main__':
    main()
