# Data protection impact assessment

The assessment the ICO Children's code asks for (Privacy_Checklist AADC-1, AADC-2, TIP-1.1 to TIP-1.3), with the age assurance (AADC-3, TIP-2.1, TIP-2.2) and the legitimate interests test (ICO-C-8). Its steps follow the ICO's DPIA template: the need, the processing, consultation, necessity, risks, measures and sign-off. Checked against the template's own text: unverified.

**Not legal advice.** This records what the project does and what it decided. Whether that meets the law is for counsel (PRIV-6, PRIV-8).

Drafted 8 December 2026 from `docs/Data_Record.md`. Review it when a release changes what is collected or who can contact whom, and once the beta shows who is playing (TIP-1.3).

## 1. Why an assessment

The game is for players aged 13 and up (PRIV-1). Under the Children's code a player aged 13 to 17 is a child, and players can message each other, so the code's standards apply and a DPIA is expected (AADC-2).

## 2. The processing

What is held, where, why, for how long and who sees it: `docs/Data_Record.md`. In short:

- **Nature.** A sign-in id and an email for every player, since every galaxy is played by account; the player's chosen name and civ name; the game state, including messages between players; orders for the last 18 turns; coats of arms; Fame; join requests; moderation records; launcher logs only when the player sends one; request logs with IP addresses, kept by Google for 30 days.
- **Scope.** Galaxies hold a few to a few dozen players each; the target is hundreds of players in all (OPS-7). No age, location, payment or contact list is collected.
- **Context.** A volunteer, non-commercial revival of a 2000s game, run by one operator, reached through the original game's Facebook group. No advertising, no purchases, no profiling for marketing.
- **Purposes.** Running the galaxies the player joined; keeping them fair and safe (moderation, penalties); fixing problems (logs); counting visits and active players (analytics).

## 3. The game's appeal to children (TIP-1.2)

A 4X space strategy game from the early 2000s: empire management, research and fleets, text diplomacy, four-hour turns that run for months. Its art is sci-fi interface and 3D galaxy views, without cartoon characters, and its manual is long and technical. No age data exists for the original players or for the beta.

Assessed: the game is not directed at children, but teenagers who like strategy games will play it. Children under 13 are possible but unlikely, given the subject and pace. The COPPA-1 reasoning (directed to children under 13 or not) rests on this section. 16 CFR 312.2 ("Web site or online service directed to children", paragraph (1), read 8 December 2026) lists what the FTC weighs: subject matter, visual content, animated characters or child-oriented activities, music, the age of models, child celebrities, language, advertising, and evidence of the audience's age. Against those: a technical strategy subject, no animated characters, child-oriented activities, music aimed at children or advertising, and no audience evidence either way. The same section defines an operator as one running a service "for commercial purposes"; whether a free, non-commercial game is one is for counsel (PRIV-8).

## 4. Consultation (TIP-1.1)

Deferred to a later milestone (Robert, 8 December 2026). Planned: an anonymous survey posted in the Facebook group, asking which age band a player is in, what they would want to know about their data, and whether the privacy page answers it (TIP-1.1, TIP-3.1). Open, below.

## 5. Necessity and proportionality

Each item in the record is needed for the purpose beside it, and nothing is collected that the game does not use (AADC-8):

- Every galaxy is played by account, so every player gives an email (Robert, 8 December 2026). An account lets a player keep their seats on a new PC, and lets a penalty or a data request follow them; a guest's seat was lost with its install. A Google login gives only the email: the launcher stopped asking Google for the name and photo in v1.0.
- Names shown to other players are civ names the player chose; no sign-in id, email or IP address is shown to another player (Multiplayer M15).
- Logs leave the PC only when the player presses Send, after the launcher shows what they hold, with the Windows user name and email taken out.
- Orders are kept 18 turns; logs 14 days; request logs 30 days. The rest is kept until the player asks for deletion, which the privacy page says (PRIV-5).
- Data is shared only with Google, as the hosting provider and processor (AADC-9); the operator's own analytics go to Google Analytics.

### Lawful bases and the legitimate interests test (ICO-C-3, ICO-C-8)

The bases are listed in `docs/Data_Record.md`. Legitimate interests is relied on for security, moderation, logs, backups and analytics:

- **Purpose.** Keeping the galaxies running, fair and safe, fixing faults, and knowing how many people play.
- **Necessity.** Each uses the least data that does the job: logs on request and redacted; request logs kept by Google's default; analytics with no name, civ or email, and the uid hashed with a secret key.
- **Balance.** A player would expect a game server to keep moderation records and fault logs. Analytics is the item a child would least expect; it carries nothing that names them. See the open decision on it below.

For a player under 18, the ICO's guidance asks whether they are competent to enter a contract and, where that is in doubt, points to legitimate interests. No age is asked, so running a galaxy for a player who cannot enter a contract relies on legitimate interests: the purpose is running the game they chose to join, it needs only what the game uses, and the balance holds because the same protections apply to every player (section 7). Counsel's review is PRIV-8.

## 6. Risks and measures

Likelihood and severity are the operator's judgment, low, medium or high.

| Risk to a child | Likelihood | Severity | Measures in place | Left |
|---|---|---|---|---|
| An adult contacts a child through in-game messages | Medium | High | Text only, limited in length and characters (M18); no images, voice, friend lists or profiles; only civ names are shown (M15); blocking on request (M17); reporting with an answer to every report (M20); messages and names can be removed (M22); penalties up to closing the account (M21) | Any player in a galaxy can message any other by default (decision 2) |
| A child is shown harmful content in messages, civ names or coats of arms | Medium | Medium | Community guidelines (M19); coats of arms are checked by the operator before anyone sees them; removal and penalties after a report | Messages and names are not checked before delivery |
| A child gives away their own personal details in messages | Medium | Medium | Guidelines forbid sharing or asking for another player's details | No prompt tells a player to keep their own details private (decision 3) |
| Play that harms wellbeing: compulsion, missing out | Low | Medium | Four-hour turns, no streaks, daily rewards, offers or purchases (AADC-5, TIP-4.2) | |
| Data a child would not expect is collected | Low | Low | Analytics carries no name, civ, email or address; the site sets no analytics cookie in the UK, EEA and Switzerland | The relay's turn events are on for every player (decision 1) |
| A breach exposes email addresses or messages | Low | Medium | Firebase security rules deny players any direct read or write, except the public galaxy listing (`server/beta_firestore.rules`, `server/beta_storage.rules`), so the relay is the only way in; administrator credentials held by the operator alone; the security checklist (ICO-S-1) | |
| A child under 13 joins | Low | Medium | The age floor is stated in the join notice and the terms | No age is asked (decision 4); a procedure for an under-13 player found later (COPPA-1, open) |

## 7. Age assurance (AADC-3, TIP-2.1, TIP-2.2)

The standards of the code are applied to every player, whatever their age, instead of establishing ages: high-privacy defaults for everyone, the same contact protections for everyone. Standard 3 offers this in place of age assurance ("or apply the standards in this code to all your users instead", as the Privacy checklist reproduces it). No age is collected, so the processing of an age question is avoided as well.

Stronger age assurance (ID checks, age estimation) was considered and not adopted: it would collect more data than the game itself does, from every player, for a risk this assessment rates medium at most.

## 8. Transparency for children (TIP-3)

Privacy information comes in three layers, from a line to the full record, so a player reads as much as they want (TIP-3.2):

- **At the moment of use**, a sentence or two where the data is asked for (TIP-3.3): the name dialog says the name is what other players see; the log in and create account dialogs say what the email is used for and that other players never see it; Send Log says what the log holds, what is taken out, and that nothing is sent until the player presses Send; the join notice links to the privacy page before every join.
- **The privacy page**, in short paragraphs with plain headings: what is kept, why, for how long, who sees it, and how to ask for a copy or deletion.
- **The full record**, `docs/Data_Record.md`, for a reader who wants every field, store and period. It is in the public repository.

Not done, and why:

- **Videos, graphics or in-game pop-ups** (TIP-3.3). The game client is the original 2000s program, so no new screens can be added. The referee can put a note in a player's in-game news, which is kept for game events; the launcher's dialogs already carry a note at each point of use.
- **A coat of arms upload** has no note at the moment of upload: the upload happens in the original client, which cannot show one. The guidelines page and the privacy page say each one is checked by hand before other players see it.
- **Trials with different age groups** (TIP-3.1). Folded into the consultation (section 4): the survey asks players what they would want to know and whether the privacy page answers it. Its answers decide whether a simpler version of the page is needed. Deferred with the survey.

## 9. Decisions and open items

1. [x] **Turn analytics.** The relay sends a `turn_submitted` event for every player, on by default, with no choice (TIP-4.1, AADC-12). Kept (Robert, 8 December 2026): counting active players is part of running the service, the event carries no name, civ, email or address, and the uid in it is hashed with a secret key; the privacy page describes it. Legitimate interests, section 5.
2. [x] **Messages from other players.** Every player in a galaxy can message every other, the default for children too (AADC-7). Kept (Robert, 8 December 2026): diplomacy is the game, messages are text only and limited, and blocking, reporting, removal and penalties apply (section 6).
3. [x] **A line telling players to keep their own details private** (TIP-7.2): on the community guidelines page, "Keep your own personal details, such as your real name, address, school or phone number, out of messages, names and coats of arms." (Robert, 8 December 2026; live with the v1.0 site deploy).
4. [x] **Age at join.** The age floor is stated in the join notice and terms, and no age or confirmation is asked (Robert, 8 December 2026); the code's standards apply to everyone (section 7).
5. [ ] **Consultation.** Ask beta players their age band, anonymously (TIP-1.1). Deferred to a later milestone (Robert, 8 December 2026).
6. [x] **An under-13 player found later.** In the runbook, A player who is under 13: their data is deleted the same day and the civ name reset, and they are told their account is suspended, with the reason given if they ask (Robert, 8 December 2026). No command removes one empire on demand, so in a Ranked galaxy it stays, unplayed (COPPA-1).
7. [x] **No guests.** Every galaxy refuses guests: new ones from the start, galaxy-one and mini-sandbox at the v1.0 release (Robert, 8 December 2026). See section 5.

## 10. Sign-off

Approved by the operator: Robert, 8 December 2026. Counsel's review: PRIV-8.
