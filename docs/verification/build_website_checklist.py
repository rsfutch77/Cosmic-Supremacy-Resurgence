"""
build_website_checklist.py: write Website_Checklist.md from the standards
    python docs/verification/build_website_checklist.py

Every WCAG 2.2 success criterion and every Opquast v5 rule, each with one
disposition:

    apply      a checkbox, with sub-items for cosmicresurgence.com
    done       a ticked checkbox, with what verified it
    na         not applicable, with the reason
    deviation  the site contradicts it on purpose, with the rationale
    out        WCAG Level AAA, beyond the Level AA target

A rule with no decision is written as TO TAILOR. A sub-item beginning "[x] " is
ticked. Decisions are looked up by exact id, then by WCAG guideline or Opquast
theme.

R items come from guidance without numbered rules (Core Web Vitals,
Lighthouse, MDN HTTP Observatory, Google Search Central, Apache release
download pages, Microsoft SmartScreen guidance), paraphrased with a citation.

Sources are read from tools/checklists/website/ (gitignored):
  wcag22.json               W3C, Web Content Accessibility Guidelines 2.2,
                            W3C Recommendation 12 December 2024, W3C Document
                            License; criterion text reproduced unchanged.
  opquast_v5_rules.csv      Opquast Digital Quality Framework, Rules 2025,
                            version 5.0, CC BY-SA 4.0; rule text reproduced.
                            Parsed from the published PDF by parse_opquast.py.
"""
import csv
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(REPO, 'tools', 'checklists', 'website')
OUT = os.path.join(HERE, '3 - Website_Checklist.md')

OUT_OF_TARGET = ('out', 'Level AAA, beyond the Level AA target.', [])
ARCHIVE = ('The archive is 2000s HTML. Fix it in `site/stage.py` as a '
           'transform over every page where the fix is mechanical; otherwise '
           'judge it on the WCAG-EM sample (R6).')

# Fixed on the staged site and checked on the live site after the deploy.
LIVE = '[x] Live since the site deploy of 2 December 2026, checked on cosmicresurgence.com.'
# Fixed on the staged site, waiting for the v1.0 deploy.
LIVE_V1 = 'Live with the v1.0 site deploy, checked on cosmicresurgence.com.'

# WCAG 2.2
W = {
    '1.1.1': ('apply', None, [
        '[x] Every image has `alt` (`patches.describe_images`), live since 25 November 2026 (R6).',
        '[x] A link whose only content is a picture takes its name from it: the wiki\'s 148 screenshot links read "Full size: " and the picture\'s name, the news buttons their label (`patches.name_image_links`). No link on the staged site is left without a name (1 December 2026).',
        LIVE]),
    '1.2.1': ('apply', None, [
        '[x] The only video, the sidebar trailer on 339 pages, is silent. A description of what it shows is read with it (`patches.describe_preview`, by `aria-describedby`) and hidden on screen (1 December 2026). No page plays audio.',
        LIVE]),
    '1.2.2': ('na', 'The trailer is silent, and no page has other video.', []),
    '1.2.3': ('na', 'The trailer is silent, so it is not synchronised media; its text alternative is under 1.2.1.', []),
    '1.2.4': ('na', 'No live audio or video.', []),
    '1.2.5': ('na', 'As 1.2.3.', []),
    '1.3.1': ('apply', None, ['[x] Every page marks its main column as the main landmark, the score tables have column headings and the galaxy grid is marked as layout (R6). axe-core finds no WCAG failure on the 24 sampled pages; live since 25 November 2026.']),
    '1.3.2': ('apply', None, ['[x] Below 990 px the columns stack in source order, and Tab follows the same order (R6, 25 November 2026).']),
    '1.3.3': ('apply', None, ['[x] Instructions that name a position also name what they point at ("the Radar Marks list", "a list of galaxies"); none relies on colour or shape alone (1 December 2026).']),
    '1.3.4': ('apply', None, ['[x] No style sheet or page locks the orientation (1 December 2026).']),
    '1.3.5': ('na', 'No live form collects personal data (the archived forms are made inert, R4).', []),
    '1.4.1': ('apply', None, ['[x] Links in text, breadcrumbs and the sidebar are underlined (R6, live since 25 November 2026).']),
    '1.4.2': ('apply', None, ['[x] The only video is silent and can be paused, and the Flash embeds are gone (R5, R6). No page plays audio.']),
    '1.4.3': ('apply', None, ['[x] Link colours fixed and measured (R6), and axe-core finds no contrast failure on the 24 sampled pages; live since 25 November 2026.']),
    '1.4.4': ('apply', None, ['[x] Every sampled page reflows at 320 CSS px (1.4.10), the width of 400% zoom in a 1,280 px window, so text zoomed to 200% loses nothing (1 December 2026).']),
    '1.4.5': ('apply', None, ['[x] The menu, tabs and headings are text. The images of text left are the logo and the banners, which are logotypes (1 December 2026).']),
    '1.4.10': ('apply', None, ['[x] Columns stack below 990 px, and every sampled page is 320 px wide at 320 CSS px (R6); live since 25 November 2026.']),
    '1.4.11': ('apply', None, [
        '[x] Keyboard focus is a 2 px #ffd24d ring 2 px clear of the link (`overrides/css/access.css`): about 6.6:1 on the blue menu and 12:1 on the dark pages (1 December 2026).',
        LIVE]),
    '1.4.12': ('apply', None, ['[x] With WCAG\'s text spacing applied, the home, download and a wiki data-table page lose no text: boxes grow, and the tabs\' labels stay whole (1 December 2026).']),
    '1.4.13': ('apply', None, ['[x] Nothing appears on hover or focus but the browser\'s own tooltips from `title`, which 1.4.13 leaves to the browser (1 December 2026).']),
    '2.1.1': ('apply', None, ['[x] Tab reaches every link on the sampled pages, the menu included (R6, 25 November 2026).']),
    '2.1.2': ('apply', None, ['[x] No keyboard trap on any sampled page, and the Flash embeds are gone (R5, R6).']),
    '2.1.4': ('na', 'No single-key shortcuts.', []),
    '2.2.1': ('na', 'No time limits.', []),
    '2.2.2': ('apply', None, [
        '[x] The trailer can be paused (R6, live since 25 November 2026).',
        '[x] The one animated image, the looping banner on the logos page, shows still and links the animation (`patches.still_banner`, 1 December 2026).',
        LIVE]),
    '2.3.1': ('apply', None, ['[x] The trailer\'s brightness changes sharply at most twice in any second, at its scene cuts, and the banner\'s barely moves (1 December 2026).']),
    '2.4.1': ('apply', None, ['[x] Every page marks its main column as the main landmark (`patches.mark_main`), so a screen reader can skip the menu; live since 25 November 2026 (R6).']),
    '2.4.2': ('apply', None, ['[x] Every page has a title of its own naming the page and the site (R7, live since 25 November 2026).']),
    '2.4.3': ('apply', None, ['[x] Tab follows the reading order on the sampled pages (R6).']),
    '2.4.4': ('apply', None, [
        '[x] Every link has a name (1.1.1). The archived news\'s "here" links sit in a sentence that says where they go, which 2.4.4 accepts (1 December 2026).',
        LIVE]),
    '2.4.5': ('apply', None, [
        '[x] A site map page, `/site_map.html`, lists every page by title, and the footer of every page links it (`stage.write_site_map`, 1 December 2026).',
        LIVE]),
    '2.4.6': ('apply', None, ['[x] Headings name their sections, and axe-core finds no empty heading on the sampled pages (R6).']),
    '2.4.7': ('apply', None, ['[x] Focus shows on every link (R6), as the ring under 1.4.11.']),
    '2.4.11': ('apply', None, ['[x] Nothing on the site is fixed or sticky, so nothing covers a focused item (1 December 2026).']),
    '2.5.1': ('na', 'No path-based or multipoint gestures.', []),
    '2.5.2': ('apply', None, ['[x] Standard links and buttons only; no script acts on pointer down (1 December 2026).']),
    '2.5.3': ('apply', None, ['[x] The menu\'s items are text, and each picture link\'s name is its picture\'s text (1 December 2026).']),
    '2.5.4': ('na', 'No motion-actuated functions.', []),
    '2.5.7': ('na', 'No dragging.', []),
    '2.5.8': ('apply', None, ['[x] Wiki list links, translation links and the footer links are 24 px (R6, live since 25 November 2026), the footer\'s Site map link too (1 December 2026).']),
    '3.1.1': ('apply', None, [
        '[x] Every page declares English (`patches.declare_language`, live since 25 November 2026). The wiki\'s three Italian pages declared Italian from 1 December 2026; since 4 December they declare English like the menu, notice and sidebar around them, and mark their wiki text Italian (3.1.2).',
        LIVE]),
    '3.1.2': ('apply', None, ['[x] On the three Italian wiki pages the wiki text is marked Italian, and inside it the English contents heading and English link texts are marked English (`patches.mark_italian`, 4 December 2026). No other page carries a passage in another language: a scan of every English page found no Italian or German passage (4 December 2026).', LIVE_V1]),
    '3.2.1': ('apply', None, ['[x] Tab moved through every link on the sampled pages without opening anything (R6), and no page script acts on focus.']),
    '3.2.2': ('apply', None, ['[x] No live form or control changes context on input; the archived forms are inert (R4).']),
    '3.2.3': ('apply', None, ['[x] The menu reads THE GAME, DOWNLOAD, SCREENSHOTS, COMMUNITY, SUPPORT, WIKI / MANUAL, FACEBOOK in the same place on the archive pages, the overrides and the wiki (nine pages sampled, 1 December 2026).']),
    '3.2.4': ('apply', None, ['[x] As 3.2.3, and the footer\'s Privacy and Site map links read the same on every page.']),
    '3.2.6': ('apply', None, ['[x] Help sits in the same places on every page: the SUPPORT menu item and the footer\'s Facebook group link (1 December 2026).']),
    '3.3.1': ('na', 'No live forms (R4).', []),
    '3.3.2': ('na', 'No live forms (R4).', []),
    '3.3.3': ('na', 'No live forms (R4).', []),
    '3.3.4': ('na', 'No live forms (R4).', []),
    '3.3.7': ('na', 'No multi-step forms.', []),
    '3.3.8': ('na', 'No sign-in on the site.', []),
    '4.1.1': ('na', 'Obsolete and removed from WCAG 2.2.', []),
    '4.1.2': ('apply', None, ['[x] The site\'s controls are links and the browser\'s own video controls, and every link has a name (1.1.1); there is no scripted widget (1 December 2026).']),
    '4.1.3': ('na', 'No status messages: the site is static.', []),
}

# Opquast v5
NO_SALES = ('na', 'Nothing is sold. The archived premium pages are history; their purchase forms are inert (R4).', [])
NO_ACCOUNTS = ('na', 'The site has no accounts. The archived register and password forms are inert (R4).', [])
NO_FORMS = ('na', 'No live forms (R4).', [])
NO_PUBLIC_SPACE = ('na', 'The site has no public spaces; the forum is withheld.', [])

O = {
    'Contents': ('apply', None, []),
    'E-Commerce': NO_SALES,
    'Personal data': NO_ACCOUNTS,
    'Forms': NO_FORMS,
    'Newsletter': ('na', 'No newsletter. The news page and its RSS feed are covered by rule 1.', []),
    1: ('apply', None, ['[x] The news page carries the revival\'s news, newest first, each dated, and `/rssfeed.php`, the feed the news page names, is written from the same items (`news.write_feed`) in place of the archived feed, which stopped in 2021 (3 December 2026). Firebase serves it as RSS (`site/firebase.json`).', LIVE_V1]),
    2: ('apply', None, ['[x] The notice on every page says the original text and art are their creator\'s, that the revival claims nothing, and that its own code is free to reuse under the MIT License, linked (`stage.NOTICE`; `inject` replaces an older notice rather than stacking one). The 404 page carries the same lines, and the site map the notice (3 December 2026).', LIVE_V1]),
    3: ('apply', None, ['[x] Every staged page has a description: generated by `heads.py`, and written for the 404 page and the site map, the two that had none (3 December 2026).', '[x] The 339 generated descriptions of pages with the archive\'s main column began with `role=\'main\'>`, the rest of that column\'s opening tag once `patches.mark_main` added the attribute, on the live site too; `heads._MAIN_RE` now starts after the tag (3 December 2026, `test_heads.py`).', LIVE_V1]),
    4: ('apply', None, ['[x] The download page date reads `18 September 2026`.', '[x] The revival\'s news items read "1 December 2026" (`news.spelled`) where they read "01.12.2026", the archive\'s form; the accessibility statement and the "Last updated" lines use the same form (3 December 2026). The archive\'s own pages keep their dates as written.', LIVE_V1]),
    5: ('apply', None, ['[x] On the revival\'s own pages an abbreviation is expanded at its first use with `<abbr title>`: MB, SHA-256 and GHz on the download page (CPU became "processor"), PHP on the team page, PC on the terms page, PD on the score page, UTC in the Galaxy One news (3 December 2026). Key names (Esc, Ctrl, Shift, F12) and the original team\'s [CS] tag are left as written, and the archive\'s pages as the archive wrote them.', LIVE_V1]),
    6: ('apply', None, ['[x] News items carry their date; the privacy section of the terms page and the Community Guidelines end or open with "Last updated" and the day of their file\'s last commit (`stage.stamp_updated`); the accessibility statement says when it was last reviewed; the download page says when the release was published. Every archive page\'s notice names the day the Internet Archive captured it, from the mirror\'s manifest (`stage.captured_on`) (3 December 2026).', LIVE_V1]),
    7: ('apply', None, ['[x] The manual has a glossary (`wiki/manual/glossary.html`, an override): 73 game terms and 6 abbreviations, each summarised from the original manual and linked to the page that explains it. The manual\'s contents page links it (`patches.link_glossary`), and the site map lists it (3 December 2026).', LIVE_V1]),
    8: ('apply', None, ['[x] No page carries an advert, an ad network or a sponsored link (3 December 2026). The galaxy pages\' "Galaxy Sponsors" are players who gave a galaxy in-game credits, not advertisers, and the terms page says there is no advertising on the site or in the game.']),
    9: NO_PUBLIC_SPACE, 10: NO_PUBLIC_SPACE, 11: NO_PUBLIC_SPACE,
    12: ('na', 'No graphs.', []),
    13: ('na', 'No search (rule 168).', []),
    14: ('apply', None, ['[x] One wiki page, a player\'s race page (`wiki/tfus.html`), showed DokuWiki heading markup as text, `====== Race: ======`; `patches.render_raw_headings` makes it the bold label its author meant. No other staged page has runs of symbols or spaced-out letters standing in for formatting (3 December 2026).', LIVE_V1]),
    15: ('apply', None, ['[x] The privacy section of the terms page covers the game, the launcher\'s account and log, and the website, and the notice on every staged page links it (`/support_terms.php.html#privacy`). The 404 page, which has its own notice, gained the link (3 December 2026).', LIVE_V1]),
    16: ('apply', None, ['[x] "Seeing, correcting or deleting your data" says to send the player code, which the launcher shows under its title, in a private message to a Facebook group admin, asking for a copy, a correction or deletion, and what cannot be taken back out of past turns (3 December 2026).', LIVE_V1]),
    25: ('done', '`Referrer-Policy: strict-origin-when-cross-origin`, live on 8 October 2026.', []),
    27: ('apply', None, ['[x] The staged site has no form and no password field (R4). The live site answers only over HTTPS: plain HTTP is redirected with a 301 and every response carries `Strict-Transport-Security` (checked 3 December 2026). The launcher\'s sign-in goes to Firebase Authentication over HTTPS, not through the site.']),
    28: ('apply', None, ['[x] Nothing sensitive can reach a URL: the staged site has no form (R4), and no page builds a link from anything a visitor typed (3 December 2026).']),
    29: ('apply', None, ['[x] The only cookies are Google Analytics\' `_ga` ones, outside the EU, EEA, UK and Switzerland. The privacy section says what they are for, that blocking or deleting them changes nothing on the site except that each visit counts as new, and that the site sets no other. Firebase sends no `Set-Cookie` (checked live), and the wiki script\'s only cookie belongs to the editor, which the archive does not have (3 December 2026).', LIVE_V1]),
    99: ('apply', None, ['[x] Under the game\'s one-line description, the home page says it is the original website rebuilt from web archives and the home of Cosmic Supremacy: Resurgence, a volunteer revival, and links the launcher\'s download (`overrides/game_news.php.html`, 3 December 2026).', LIVE_V1]),
    100: ('apply', None, ['[x] The same lines say the launcher is for Windows 10 or 11 and the game for players aged 13 and up, the floor the privacy section and the Community Guidelines set (3 December 2026).', LIVE_V1]),
    101: ('apply', None, ['[x] The team page and the contact page say the revival is run by rsfutch77 on GitHub, linked; the team page names the original developers (3 December 2026). A GitHub handle, not a real name, by Robert\'s choice.', LIVE_V1]),
    102: ('apply', None, ['[x] Every staged page\'s title names the site, "Cosmic Supremacy" (731 pages, 3 December 2026; WCAG 2.4.2).']),
    103: ('apply', None, ['[x] Every page\'s title names the page too (WCAG 2.4.2, R7).']),
    104: ('apply', None, ['[x] Every staged page links `/pageimages/favicon.ico`; the 404 page and the site map, the two that did not, now do (3 December 2026).', LIVE_V1]),
    105: ('na', 'A non-commercial fan project with no office. Contact is by the means in rule 107.', []),
    106: ('na', 'No registered organisation runs the site.', []),
    107: ('apply', None, ['[x] The contact page gives two: GitHub issues, and a private message to an admin of the Facebook group (3 December 2026).']),
    108: ('deviation', 'Skipped for this project (Robert, 3 December 2026): the revival is run by volunteers and promises no reply time.', []),
    109: ('na', 'No paid service.', []),
    110: ('na', 'No form submits requests; contact is by email or GitHub.', []),
    111: ('na', 'The site sends no email.', []),
    112: ('apply', None, ['[x] The contact page, under Support, says where to report a bug or ask a question (GitHub issues) and where to report a player (the Facebook group admins) (3 December 2026).']),
    113: NO_PUBLIC_SPACE,
    114: ('apply', None, ['[x] As 101: rsfutch77 on GitHub, named on the team and contact pages (3 December 2026).']),
    115: ('na', 'The site declares conformance to no standard (3 December 2026): the accessibility statement lists what the launcher does and the game cannot, without claiming WCAG or any other. If a later statement claims one, it links it.', []),
    116: ('apply', None, ['[x] Decoration has an empty alt, such as the home page art beside its own caption (WCAG 1.1.1). The wiki\'s pictures, all links to their full-size view, are named rather than left empty (3 December 2026).', LIVE_V1]),
    117: ('apply', None, ['[x] Every image link is named by what its picture shows: the wiki\'s pictures from `site/image_alts.json` (`patches.name_wiki_images`), and the logos page\'s twelve atmospheric images, which read "Full size: News 1" and so on, from `patches._LINK_TEXT_FOR`; where the same pictures illustrate the news, unlinked, they stay decoration (3 December 2026; WCAG 1.1.1, 2.4.4).', LIVE_V1]),
    118: ('apply', None, ['[x] 183 wiki pictures had their file name as alt text, DokuWiki\'s default ("shfv2.jpg"), and three more a link name made from it ("Full size: darkwall"). Each now says what it shows, written from the picture and its page: game screens, icons (the ship components table\'s resource columns read Metal, Deuterium, Radioactives, Crystal and Exotics), concept art, and the 34 pictures the old hosts lost, which end "(image not preserved)". No file-name alt is left on the staged site (3 December 2026).', LIVE_V1]),
    119: ('apply', None, ['[x] One picture was shrunk by the browser: the archived first news page loaded the 1448-pixel front art (397 KB) to show it at 640. It now gets the sized copies the home page uses (`patches.size_front_art`). The screenshot thumbnails were already their own small files (3 December 2026).', LIVE_V1]),
    120: ('apply', None, ['[x] No page has an `object`, `embed`, `iframe` or `applet`: the Flash embeds became the HTML5 trailer (R5), and the trailer has its description (WCAG 1.2.1) (3 December 2026).']),
    121: ('apply', None, ['[x] The only video, the silent trailer, has a text description of what it shows (WCAG 1.2.1). No page has audio.']),
    122: ('na', 'The trailer is silent, and no page has other video (WCAG 1.2.2).', []),
    123: ('apply', None, ['[x] The trailer shows "2:00, silent" under it (`patches.PREVIEW_DESCRIPTION`); its description says two minutes to a screen reader (3 December 2026).', LIVE_V1]),
    124: ('apply', None, ['[x] The trailer no longer plays by itself on 339 pages: it shows a still of its first scene (`overrides/images/preview_poster.jpg`) and loads nothing until the visitor presses play (`patches.video_on_request`, 3 December 2026).', LIVE_V1]),
    125: ('na', 'No page plays sound (WCAG 1.4.2).', []),
    126: ('apply', None, ['[x] The trailer has controls to pause it, and the logos page\'s animated banner shows still (WCAG 2.2.2).']),
    127: ('apply', None, ['[x] Nothing that moves covers or holds up the menu or the content: the trailer sits in the sidebar and waits to be started (3 December 2026).']),
    128: ('na', 'No phone numbers.', []), 129: ('na', 'No postal addresses.', []),
    130: ('apply', None, ['[x] All 731 staged pages declare their language on the `html` element (WCAG 3.1.1, 4 December 2026).']),
    131: ('apply', None, ['[x] The site links no German page. Every link into the Italian wiki carries `hreflang="it"` (`patches.mark_italian_links`), and the Italian wiki text\'s links to English pages carry `hreflang="en"`; the translation box already names each version by its language code, "en" or "it" (4 December 2026).', LIVE_V1]),
    132: ('apply', None, ['[x] As WCAG 3.1.2: the Italian wiki text is marked Italian within the English pages, and the English pieces inside it English (4 December 2026).', LIVE_V1]),
    133: ('na', 'One language.', []), 134: ('na', 'One language.', []), 135: ('na', 'One language.', []),
    136: ('apply', None, ['[x] No link on the staged site is without a name, in its text, its picture\'s alt or a label (WCAG 2.4.4, 4 December 2026).']),
    137: ('apply', None, ['[x] The glossary\'s 79 "more" links now name the manual page they open ("see Combat Overview"), and the getstarted page links "the manual" where it said "here" (4 December 2026). Six archived "here" and "Join Here" links stay as the archive wrote them, each in a sentence that names where it goes (WCAG 2.4.4).', LIVE_V1]),
    138: ('apply', None, ['[x] One stylesheet, `overrides/css/access.css`, sets the same link behaviour on the archive pages, the overrides and the wiki: links in text underlined, visited links lilac, links that leave the site marked with an arrow, and every link opening in the same window (4 December 2026).', LIVE_V1]),
    139: ('apply', None, ['[x] The wiki\'s underline markup (`em.u`, 306 uses on 23 pages) shows bold instead, so underline means a link; no page has a `<u>` or an underline style outside a link (4 December 2026).', LIVE_V1]),
    140: ('apply', None, ['[x] Links in text are underlined (WCAG 1.4.1).']),
    141: ('apply', None, ['[x] A visited link in text turns lilac, `#c9a8ff`, 6.8:1 or more on the site\'s dark backgrounds; seen in Chrome on the staged site (4 December 2026). Chrome counts a link visited only when it was followed from the same site.', LIVE_V1]),
    142: ('apply', None, ['[x] Every text link to another site ends in an arrow, read to screen readers as "(leaves the site)"; the wiki\'s globe icon, which had no text, gives way to it. The FACEBOOK menu tab carries it too and still fits its 142-pixel tab (4 December 2026).', LIVE_V1]),
    143: ('na', 'Nothing on the site is restricted: there are no accounts or members\' pages. Links into pages the archive did not keep are removed, the link text left as text (`stage.unlink_dead_links`, 152).', []),
    144: ('apply', None, ['[x] The download button reads "Download the launcher, a Windows program (zip, 38.7 MB)", and the page names Windows 10 and 11 as the supported systems (4 December 2026).', LIVE_V1]),
    145: ('na', 'No phone numbers.', []),
    146: ('apply', None, ['[x] No link opens a new window: `patches.same_window` drops `target="_blank"` from the 1,169 links that had it on 576 pages (4 December 2026).', LIVE_V1]),
    147: ('apply', None, ['[x] The download is named by its file, `CosmicSupremacy-Resurgence-v0.9.0.zip`, and the button says zip (4 December 2026).']),
    148: ('apply', None, ['[x] The page says 38.7 MB; the v0.9.0 release asset is 40,558,129 bytes, 38.7 MB (checked on GitHub, 4 December 2026). Each release updates the figure with the version.']),
    149: ('na', 'All downloads are in English.', []),
    150: ('apply', None, ['[x] `CosmicSupremacy-Resurgence-v0.9.0.zip` names the product and its version.']),
    151: ('apply', None, ['[x] The terms page says nothing about linking to the site, and no page forbids or restricts it (4 December 2026).']),
    152: ('apply', None, ['[x] Every internal link on the staged site resolves (a check over `site/public`, 4 December 2026). Staging removes links to pages the archive did not keep; two kinds had slipped past and now go too: links the mirror rewrote as climbs above the root to the old host, and links to pictures other sites held (`stage.unlink_dead_links`, `test_stage.py`).', LIVE_V1]),
    153: ('apply', None, ['[x] The home page opens on its content: no splash page, no age gate, no redirect (5 December 2026).']),
    154: ('apply', None, ['[x] No page opens a window or a dialog: none calls `window.open`, `alert` or `confirm`, and none acts on load (5 December 2026). The wiki\'s footnotes show in the page on hover.']),
    155: ('apply', None, ['[x] The footer of every page starts with Home, the wiki\'s picture pages, the 404 page, the site map and the search included, and the banner at the top of the 576 menu pages is a link home named "Cosmic Supremacy home page" (`patches.link_banner_home`, 5 December 2026).', LIVE_V1]),
    156: ('apply', None, ['[x] Wiki pages mark their menu section (WIKI / MANUAL or SUPPORT, 157), name the page in their heading and keep the wiki\'s trail; each of the 153 picture pages links back to the page that shows the picture (5 December 2026).']),
    157: ('apply', None, ['[x] The menu tab and page tab for the current section are lit, as the archive drew them, and now tell screen readers they are current (`patches.mark_current_tab`). The 282 archive pages the menu left unlit, the galaxies, their scores, premium and voting, sit under COMMUNITY and the tutorial galaxy under SUPPORT (`stage.mark_section`, 5 December 2026).', LIVE_V1]),
    158: ('apply', None, ['[x] The menu is the same on every page, as WCAG 3.2.3, and so is the footer.']),
    159: ('apply', None, ['[x] The menu\'s items are text, as WCAG 1.4.5 and 2.5.3.']),
    160: ('na', 'No windows or dialogs to close.', []), 161: ('na', 'As 160.', []),
    162: ('na', 'As 160.', []), 163: ('na', 'As 160.', []),
    164: ('apply', None, ['[x] As WCAG 2.4.1: every page marks its main landmark.']),
    165: ('apply', None, ['[x] As WCAG 2.4.7: focus shows on every link, the banner\'s home link and the search box included (5 December 2026).']),
    166: ('apply', None, ['[x] As WCAG 2.1.1: Tab reaches every link and the search form.']),
    167: ('apply', None, ['[x] As WCAG 2.4.3: Tab follows the reading order.']),
    168: ('apply', None, ['[x] A site search, `/search.html`, linked from the footer of every page and from the site map. `stage.write_search` writes a text index of every page, `search_index.json`, and `overrides/scripts/search.js` finds the pages with every word asked for, best first, in the browser; no outside service (5 December 2026).', LIVE_V1]),
    169: ('apply', None, ['[x] The words searched are in the address, `/search.html?q=...`, so a results list can be bookmarked or shared (5 December 2026).', LIVE_V1]),
    170: ('apply', None, ['[x] The results page keeps the box filled in with the words searched, ready to change and search again (5 December 2026).', LIVE_V1]),
    171: ('apply', None, ['[x] `/site_map.html` lists every page by section, and the footer of every page links it (`stage.write_site_map`, 2.4.5).', LIVE]),
    172: ('na', 'No time limits.', []),
    180: ('apply', None, ['[x] The override pages are archive pages edited in place and keep its stylesheets; the pages the stage writes, the 404 page, the site map and the search, share one frame in the site\'s banner and colours (5 December 2026).']),
    181: ('apply', None, ['[x] Nothing is told by colour alone: links are underlined (1.4.1), and the red and green galaxy states read YES, NO and Game Over in words (5 December 2026).']),
    182: ('apply', None, ['[x] As WCAG 1.4.3: no contrast failure on the sampled pages.']),
    183: ('apply', None, ['[x] Without styles a page reads banner link, menu, page tabs, the main column, the sidebar, then the footer: the source order of the layout tables, which Tab follows too (2.4.3, 5 December 2026).']),
    184: ('apply', None, ['[x] As WCAG 1.3.3.']),
    185: ('apply', None, ['[x] Text for screen readers, the trailer\'s description and the banner\'s name, is moved out of sight, not hidden. `display:none` hides only an empty spacer, the archive\'s spam-trap address for harvesters (327 pages) and the wiki\'s unused editing boxes (5 December 2026).']),
    186: ('apply', None, ['[x] As WCAG 2.5.8.']),
    187: ('apply', None, ['[x] As WCAG 1.4.5.']),
    188: ('apply', None, ['[x] The one thing CSS adds, the arrow on links that leave the site, is read as "(leaves the site)" (142). The wiki\'s file and interwiki icons stand beside the link text, and its print stylesheet adds the address after a link (5 December 2026).']),
    189: ('apply', None, ['[x] No link is only a symbol: the arrows stand beside words ("&larr; Back to tfus"), and the wiki trail\'s &raquo; follows the word Trace (5 December 2026).']),
    190: ('apply', None, ['[x] Every font stack ends in a generic family: the stage adds `sans-serif` to the seven in the archive\'s and the wiki\'s stylesheets that named only fonts (`stage.end_font_stacks`, 5 December 2026).', LIVE_V1]),
    191: ('apply', None, ['[x] The wiki justified its pages; they are now ragged right (`access.css`, 5 December 2026).', LIVE_V1]),
    192: ('apply', None, ['[x] The menu is typed in words ("The game", "Wiki / manual") and shown in capitals by the stylesheet, so it looks the same and screen readers read words (`patches.menu_case`, 5 December 2026). The capitals left are players\' names and guide authors\' own titles.', LIVE_V1]),
    193: ('apply', None, ['[x] Every page has `width=device-width, initial-scale=1`, nothing that stops zooming (5 December 2026).']),
    194: ('apply', None, ['[x] As WCAG 1.4.10.']),
    195: ('apply', None, ['[x] Printing a page drops the banner, menu, page tabs, sidebar and trailer, and prints the text and pictures black on white, with the attribution (`access.css`, 5 December 2026).', LIVE_V1]),
    196: ('apply', None, ['[x] As 195, on every page, the archive\'s as well as the wiki\'s.', LIVE_V1]),
    197: ('apply', None, ['[x] http redirects to https with a 301 on `cosmicresurgence.com`, `www.cosmicresurgence.com` and `cs-resurgence.web.app`, and `https://www.` redirects to the bare domain (curl, 5 December 2026).']),
    198: ('apply', None, ['[x] The certificate is Google-managed, from Google Trust Services (WR3), valid to 8 February 2027; Firebase Hosting renews it, so there is nothing to watch (5 December 2026).']),
    199: ('done', 'Firebase Hosting sends `Strict-Transport-Security: max-age=31556926` (checked 8 October 2026).', []),
    200: ('apply', None, ['[x] Nothing loads over `http://` on the staged site. Seven pages show pictures players had hosted elsewhere, mostly on Photobucket: the 21 still online load over https, and the 13 their hosts no longer serve read "picture no longer online" (`patches.secure_outside_images`). The feed link that had lost its host points at `/rssfeed.php` (5 December 2026).', LIVE_V1]),
    201: NO_ACCOUNTS, 202: NO_ACCOUNTS, 203: NO_ACCOUNTS, 204: NO_ACCOUNTS,
    205: ('apply', None, ['[x] As R4: the archived forms are disabled, and no page collects a password or personal data.']),
    206: ('done', '`X-Content-Type-Options: nosniff`, live on 8 October 2026.', []),
    207: ('apply', None, ['[x] The live site serves the pages as `text/html`, the wiki\'s `css.php` as `text/css`, its `js.php` as `application/javascript`, `rssfeed.php` as `application/rss+xml`, `launcher_news.json` as JSON and `sitemap.xml` as XML, each with `nosniff` (curl, 5 December 2026).']),
    208: ('na', 'No transactions.', []),
    209: ('apply', None, ['[x] Folders are not listed: `/images/`, `/downloads/` and `/css/` answer 404 on the live site (curl, 5 December 2026).']),
    210: ('na', 'The X-XSS-Protection header is obsolete and now discouraged; Content-Security-Policy (212) replaces it.', []),
    211: ('done', '`X-Frame-Options: SAMEORIGIN`, live on 8 October 2026.', []),
    212: ('apply', None, ['[x] The policy has been enforced since 25 November 2026, and the v1.0 site drops \'unsafe-inline\' from `script-src`, every inline script having moved to a file (R3, 3 December 2026).', LIVE_V1]),
    213: ('apply', None, ['[x] The live site sends no `Server` or `X-Powered-By` header (curl, 5 December 2026).']),
    214: ('deviation', 'The two outside scripts are Google loaders whose files change without notice: the analytics tag (`googletagmanager.com/gtag/js`) and the chart loader the 31 galaxy score pages use (`www.google.com/jsapi`). A hash would break them at Google\'s next update. The Content-Security-Policy limits scripts to this site and those Google hosts instead (R3).', []),
    215: ('na', 'No secure operations.', []),
    216: ('apply', None, ['[x] No page opens a window of any kind (154), so none hides the address bar (5 December 2026).']),
    217: ('apply', None, ['[x] The site gives no address on `cosmicresurgence.com`: support is the Facebook group and GitHub, and the domain has no mail server (no MX record, 5 December 2026), so there is nothing to sign.',
                          '[ ] Optional: publish `v=spf1 -all` and a `_dmarc` record with `p=reject`, so no one can send mail that claims to come from the domain. A DNS change at the registrar.']),
    218: ('apply', None, ['[x] `www.cosmicresurgence.com` redirects to `cosmicresurgence.com` with a 301, over http and https (curl, 6 December 2026).']),
    219: ('done', '`robots.txt` exists and allows all.', []),
    220: ('apply', None, ['[x] `stage.py` writes `sitemap.xml` and names it in `robots.txt`; both answer 200 on the live site (curl, 6 December 2026).']),
    221: ('na', 'No separate mobile site.', []),
    222: ('apply', None, ['[x] A missing page answers 404 with `404.html` on the live site (curl, 6 December 2026).']),
    223: ('done', '`site/404.html` is the "not restored yet" page.', []),
    224: ('na', 'Static hosting serves no 403 pages.', []),
    225: ('apply', None, ['[x] The 404 page, the site map and the search carry the archive\'s menu under the banner (`stage.SITE_MENU`, 6 December 2026).', LIVE_V1]),
    226: ('apply', None, ['[x] Pages, the archive\'s CSS and the wiki\'s `css.php` come compressed with Brotli on the live site (curl, 6 December 2026).']),
    227: ('apply', None, ['[x] Pictures, fonts and the trailer are cached for a week, pages, CSS and scripts for an hour, and the launcher news for five minutes (`site/firebase.json`, 6 December 2026). Live, everything is cached for an hour until the v1.0 site deploy.', LIVE_V1]),
    228: ('apply', None, ['[x] Pages come as `text/html; charset=utf-8` on the live site, the 404 page too (curl, 6 December 2026).']),
    229: ('na', 'Archived styles are kept as they were; minifying them gains little at this size.', []),
    230: ('na', 'As 229.', []),
    231: ('apply', None, ['[x] Dates carry `<time datetime>`: the current news items, the 175 archive news dates (day first, 05.04.2015), the capture day in each archive page\'s notice and the "Last updated" line on the policies (`news.time_tag`, `patches.machine_news_dates`, 6 December 2026).', LIVE_V1]),
    232: ('done', 'All 229 HTML pages declare a charset.', []),
    233: ('apply', None, ['[x] Every page declares UTF-8. The 339 archive pages that declared ISO-8859-15 were already stored as UTF-8 and served with a UTF-8 header, so only the declaration changes (`patches.declare_utf8`, 6 December 2026).', LIVE_V1]),
    234: ('apply', None, ['[x] As WCAG 1.3.1.']),
    235: ('apply', None, ['[x] As WCAG 1.3.1.']),
    236: ('apply', None, ['[x] No page repeats an id. The 293 pages that gave both the menu and the page tabs `id=\'active\'` now mark the current tab with a class, styled the same (`patches.unique_active_ids`, `access.css`, 6 December 2026).', LIVE_V1]),
    237: ('apply', None, ['[x] No page blocks copying: no `oncopy`, `onselectstart`, `ondragstart` or `user-select:none` (6 December 2026).']),
    238: ('apply', None, ['[x] No page blocks the context menu: no `oncontextmenu` (6 December 2026).']),
    239: ('apply', None, ['[x] No page refreshes or redirects itself: no meta refresh and no script that sets the location; moved pages redirect on the server (6 December 2026).']),
    240: ('na', 'No PDFs are hosted.', []), 241: ('na', 'No PDFs are hosted.', []),
    242: ('apply', None, ['[x] The 25 data tables in the wiki have header cells, and the score tables have them since R6. The 7 wiki tables of guide links are marked as layout (`patches.label_wiki_tables`, 6 December 2026).', LIVE_V1]),
    243: ('apply', None, ['[x] Each wiki data table has a caption naming it after the heading above it. The caption is read out but not shown, because the heading already stands over the table (`patches.label_wiki_tables`, 6 December 2026).', LIVE_V1]),
    244: ('apply', None, ['[x] As WCAG 1.3.2.']),
    245: ('apply', None, ['[x] Tabular data is in tables; the only preformatted blocks are governor scripts in the manual and an empty code box (6 December 2026).']),
}

# R items: guidance sources, paraphrased
R = [
    ('R1', 'Core Web Vitals, web.dev "Web Vitals" (Google, updated 31 Oct 2024)',
     'At the 75th percentile of page loads, Largest Contentful Paint is 2.5 s or less, Interaction to Next Paint 200 ms or less, and Cumulative Layout Shift 0.1 or less.',
     ["[x] Measured with Lighthouse 13.6.0 on the live site (25 November 2026, after the front page art fix), lab figures only: Google holds no field data for the site, and PageSpeed Insights refuses requests without a key. Largest Contentful Paint, mobile / desktop: home 2.1 s / 0.4 s (median of eight mobile runs, one outlier at 4.5 s on a slow image fetch), download 1.0 s / 0.4 s, the long manual page (`wiki/manual/ship-components`) 1.8 s / 0.4 s. Cumulative Layout Shift 0.016 or less and Total Blocking Time 90 ms or less on every run.",
      "[x] Layout shift is not a problem: it reads 0.016 or less, unsized images notwithstanding.",
      "[x] The home page on a throttled phone painted its largest element, the header's background, in 3.8 s. The cause was the front page art, 380 KB at 1448 px drawn at 640, taking the bandwidth the header needed; first paint was already 1.0 s, so the head's scripts were not it. The art now comes in 640, 960 and 1280 px copies chosen by screen width (`patches.size_front_art`), and the home page paints in 2.1 s. Preloading the header image made no difference.",
      "The 75th percentile needs field data, which Google gathers only once enough Chrome users visit; read Search Console's Core Web Vitals report when it has some. Read 3 December 2026: not enough usage data in the last 90 days, mobile or desktop. Read again at the v1.0 release (Robert, 3 December 2026); with no data then, it moves to a later milestone. Read 10 December 2026, at the v1.0.0 release: still not enough usage data, mobile or desktop, so it is in Not in v1.0 of the v1.0 plan."]),
    ('R2', 'Lighthouse v13 (Google), default configuration',
     'The automated audits for performance, accessibility, best practices and SEO run against the site and their failures are triaged.',
     ["[x] Run Lighthouse on the same three pages before each site deploy; record the scores here. Live site, 25 November 2026, mobile / desktop: home performance 89 / 99, accessibility 80 / 72, best practices 69 / 73, SEO 100 / 100; download 99 / 83, 69 / 60, 69 / 73, 92 / 92; manual 100 / 100, 85 / 85, 88 / 92, 92 / 92.",
      "[x] Lighthouse catches only part of WCAG; it does not replace the manual items above.",
      "[x] Triaged (25 November 2026). Fixed on the staged site: no `lang` on 338 pages (`patches.declare_language`), the download button and the home page's three image buttons without text (their `alt` in the overrides), missing or shared descriptions (R7) and the Flash object (R5). Left as the archive's: no doctype (one would switch the old table layout into standards mode), no `main` landmark, low-contrast wiki links, small tap targets, Prototype's unload handler (no back-forward cache, and a deprecation warning), unminified and unused script, and four wiki skin images the archive never captured. Left for a deploy: an hour's cache lifetime on images, scripts and style sheets, Firebase's default."]),
    ('R3', 'MDN HTTP Observatory, "Tests & Scoring" (Mozilla), with the OWASP Secure Headers Project list',
     'The site\'s response headers pass the Observatory tests: Content-Security-Policy, Strict-Transport-Security, X-Content-Type-Options, frame-ancestors, Referrer-Policy, and the rest.',
     ["[x] `site/firebase.json` sends `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin` and `X-Frame-Options: SAMEORIGIN` on every path; Firebase Hosting already sends HSTS (live on 8 October 2026).",
      "[x] Content-Security-Policy, report-only first (Opquast 212). `site/firebase.json` sends a report-only policy since v0.7, allowing inline script for the archive; after a deploy, read the console on a few pages, then enforce it. The console on five live pages (25 November 2026) showed two violations: `premium.js` starting a timer from a string, and the archive's Flash object. `site/overrides/scripts/premium.js` passes a function instead, the Flash object is gone (R5), and ten staged pages loaded with the policy enforced and no violation. `site/firebase.json` sends `Content-Security-Policy`, live since 25 November 2026.",
      "[x] Scan `https://cosmicresurgence.com` and record the grade here. B, 70 of 100, 10 of 12 tests passed (25 November 2026). Lost: the report-only policy (-25) and no Subresource Integrity on external scripts (-5; Google's tag changes and cannot carry a hash).",
      "[x] Add the headers in `site/firebase.json`. Do not take `Cache-Control: no-store` or `Clear-Site-Data` from the OWASP list: both are wrong for a cached public site.",
      "[x] Scan again after the deploy that enforces the policy, and record the grade. B, 75 of 100 after the deploy of 25 November 2026, with the console on five live pages clean under the enforced policy, Google's tag included. Lost: 'unsafe-inline' in script-src (-20) and Subresource Integrity (-5).",
      "[x] 'unsafe-inline' is dropped from script-src (3 December 2026). `stage.py` (`externalize_scripts`) moves every inline script block to a file under `scripts/inline/` named by its text, the galaxy-score pages' body `onload` to a load listener in such a file, and the galaxy pages' `javascript:showHide()` links to `data-call` links run by `scripts/calls.js`; the analytics tag loads from `scripts/analytics.js`, and an archived form keeps only its disabled fieldset, which already stops it. The staged site has no inline script, handler or `javascript:` link on any of its 730 pages. `serve.py` sends firebase.json's headers, so the preview enforces the policy: the home, galaxy, galaxy-score, manual, download and 404 pages load with no violation and Show/Hide works. The galaxy-score pages log three blocked handlers from jQuery 1.9.1's feature test, which sets `onsubmit`-style attributes to probe event support and never runs them; nothing on the page changes.",
      "[x] Deploy with v1.0, read the console on a few live pages, and scan again; record the grade. Deployed with v1.0.0 on 10 December 2026; the home and download pages load with no console errors. A+, 110 of 100, 12 of 12 tests passed (11 December 2026, UTC)."]),
    ('R4', 'Opquast 27, 28, 205; OWASP ASVS V14.2.1',
     'No page on the site collects a password or personal data it cannot use.',
     ['[x] Every archived form is wrapped in a disabled fieldset with a note saying it no longer works (`stage.py`, `disable_forms`); live on 8 October 2026 on `register.php` and `forgotpw.php`.',
      '[x] The archived premium and upgrade pages carry no working purchase controls: neither has a form, an input, a button or a payment link (the staged site, 24 November 2026).']),
    ('R5', 'WCAG 2.2 SC 2.1.2 and 1.1.1; Opquast 120',
     'No page depends on a browser plug-in.',
     ['[x] The Flash player (`/images/preloadFLV.swf`) is the sidebar\'s Game Preview box on 217 archive pages, not only `galaxysettings`, `premiumoverview`, `premiumupgrade` and `voting`. `patches.replace_flash_preview` gives each the HTML5 video the override pages already play (`/images/preview.mp4`); the staged site holds no embed (`site/tests/test_patches.py`, 24 November 2026).',
      '[x] Live since the site deploy of 25 November 2026.']),
    ('R6', 'W3C WCAG-EM 2.0 (Group Note, 23 July 2026)',
     'Conformance of the archive is judged on a structured sample, not on every page.',
     ["[x] Sample: the home page, every override page, the download page, the 404 page, five wiki/manual pages chosen by type (index, long text, data tables, media, concept art), and five randomly chosen archive pages. Drawn 25 November 2026: the home page; the overrides `download_client` (the download page), `download_stability`, `game_news`, `game_team`, `support_contact`, `support_guidelines`, `support_terms`, `support_turns`, `wiki/conceptart` (also the concept art type), `wiki/faq`, `wiki/getstarted`, `wiki/manual/score-reputation-and-rank` and `wiki/warstories`; the 404 page; `wiki/manual` (index), `wiki/manual/admiral-rules` (long text), `wiki/manual/planetary-modules` (data tables) and `wiki/quickstrike` (media); and at random from the sitemap's other 409 pages with seed 20261125, `community_galhistory@action=0&page=2`, `galaxy@galid=712`, `galaxyscores@galid=374`, `galaxyscores@galid=8` and `galaxy@galid=407`.",
      "[x] Record the sample and its results in this file. Each page had Lighthouse's accessibility audits (axe-core; the 404 page axe-core alone, since Lighthouse will not audit a 404 answer) and scripted checks for what they miss: reflow at 320 CSS px, media playing by itself, and the keyboard. Scores 78 to 90. Keyboard: no trap on any page, Tab reached the links and focus showed on every one. Failed on every page: no `main` landmark (1.3.1) and small targets (2.5.8); on the 15 archive-template pages the Game Preview video looped for two minutes with no way to pause it (2.2.2; it has no sound, so 1.4.2 does not apply); and on all but the 404 page the 990 px layout needs sideways scrolling at 320 px (1.4.10). On the wiki pages and the 404 page, low-contrast links (1.4.3) and links told from text only by colour (1.4.1). Data cells without headers in the galaxy history and score tables (1.3.1), and one image without `alt` on a scores page (1.1.1).",
      "[x] Scope: every page the live site serves is held to this checklist, archived or not (on 8 October 2026 `register.php`, `forgotpw.php`, `voting.php` and `premiumupgrade.php` all answered 200). Archive content that is not published, such as the forum, is out of scope until it is migrated and published.",
      "[x] Fixed, live since the site deploy of 25 November 2026: every autoplaying video gets controls and is muted (then `patches.pausable_video`, now `patches.video_on_request`), and every page marks its main column as the main landmark (`patches.mark_main`, and `site/404.html`).",
      "[x] Reflow (1.4.10): below 990 px the columns stack and fixed widths give way (`overrides/css/access.css`, with a viewport tag from `patches.fit_the_screen`); a wiki data table wider than the screen scrolls on its own, as 1.4.10 allows. Every sampled page is 320 px wide at 320 CSS px.",
      "[x] Target size (2.5.8): links in the wiki's lists sit a 24 px line apart, the translation links and the footer's Privacy link are 24 px, and the wiki's back-to-top button inside a link is now one link (`patches.plain_back_to_top`).",
      "[x] Link colour (1.4.3, 1.4.1): the page-name link on the wiki's bar is #2b4a56 (5.8:1), plain wiki links on the dark page are #8cc0d6 (5.5:1 or more), and links in text, breadcrumbs and the sidebar are underlined. The 404 page's notice is #8a9fb8 (6.3:1) with underlined links. axe-core cannot judge text over the archive's background images, so those colours were sampled from screenshots.",
      "[x] Tables and images (1.3.1, 1.1.1): the score tables' first row is column headings (`patches.label_score_tables`), the galaxy history grid is marked as layout (`patches.mark_galaxy_grid`), and the concept art table's corner cell is a heading. All 162 images without `alt` have it (`patches.describe_images`): score graphs, logos, screenshots (from their captions) and installer dialogs say what they show; news and feature illustrations are decoration.",
      "[x] Re-checked on the staged site, 25 November 2026: axe-core with every rule finds no WCAG failure on the 24 sampled pages, leaving only its best-practice rules (no h1 on the archive pages, content outside landmarks). Lighthouse accessibility scores 100 on the 23 pages Lighthouse audits (78 to 90 before). Reflow, keyboard and focus checks pass on every page. Live since the site deploy of 25 November 2026."]),
    ('R7', 'Google Search Central, "SEO Starter Guide" (updated 10 Dec 2025) and Search Essentials',
     'Search engines can find, understand and correctly attribute the site.',
     ['[x] A canonical URL on every page, so `.php` and `.php.html` addresses do not compete. `stage.py` adds one to each page; the home page\'s is `/` (v0.7).',
      '[x] Unique titles and descriptions (Opquast 3, 103). `site/heads.py` gives every page the archive titled "Cosmic Supremacy" or with the shared tagline a title of its own (its tab, else its heading, plus the page number on a list), and every page without a description, or with the shared one, the opening of its own text. Seven wiki pages held at a second address name the first as canonical (`stage.WIKI_ALIASES`). On the staged site (24 November 2026) the 427 indexed pages carry 427 titles and 427 descriptions, all distinct; before, 316 pages shared three titles and 745 had no description (`site/tests/test_heads.py`). Live since the site deploy of 25 November 2026.',
      '[x] Register the site in Google Search Console and submit `https://cosmicresurgence.com/sitemap.xml`, which `stage.py` writes and robots.txt names (Opquast 220). A Domain property, verified by Robert on 14 November 2026; the sitemap is submitted by its full address, which a Domain property needs.']),
    ('R8', 'Apache Software Foundation, "Release Download Pages for Projects"',
     'The download page links the file, its checksum, and how to verify it, all over HTTPS.',
     ['[x] The download page offered v0.1.0. It now offers the latest published release, v0.7.2 on 25 November 2026, with its size, date and SHA-256 (matching GitHub\'s digest); first live on 8 October 2026.',
      '[x] Make updating the download page part of the release steps (`5 - Release_Checklist.md` REL-3), including when v0.1.8 or later is published. Release step 9 in `docs/DEVELOPMENT.md` updates it with the file name, size, date and SHA-256, then stages and deploys the site.',
      '[x] The page explains how to check the SHA-256 (`certutil -hashfile <zip> SHA256`).',
      "[x] When the launcher is code-signed (M3), say so and name the publisher. The page says the launcher is code-signed by its publisher, Robert Futch, the certificate's subject (CN=Robert Futch, Tucson, AZ, US), read off the installed launcher on 25 November 2026."]),
    ('R9', 'Microsoft Learn, "SmartScreen reputation for Windows app developers" (2026)',
     'Players are told in advance what Windows will show on first run of an unsigned or newly signed build, and what to do.',
     ["[x] The download page and the zip's `PLAYER_README.txt` say Windows may still show \"Windows protected your PC\" on first run of the signed launcher, to click More info, check that the publisher is Robert Futch, then click Run anyway, and not to run it if any other publisher or none is named; live on 25 November 2026.",
      "[x] Smart App Control: the page says there is no need to turn it off, since it lets signed apps run. Microsoft's Smart App Control overview says a validly signed app runs when the service has no prediction for it. All five executables in v0.7.2 carry a valid signature from CN=Robert Futch (read 25 November 2026), so the unsigned-build warning of 8 October no longer applies."]),
]


def load_wcag():
    d = json.load(open(os.path.join(SRC, 'wcag22.json'), encoding='utf-8'))
    for p in d['principles']:
        for g in p['guidelines']:
            for sc in g['successcriteria']:
                yield p['handle'], f"{g['num']} {g['handle']}", sc


JUNK = ('Interested in Digital Quality', 'Mobilize a digital quality',
        'Who drives the Opquast', 'Credits and thanks')


def clean(text):
    for j in JUNK:
        if j in text:
            text = text[:text.index(j)]
    return ' '.join(text.split()).rstrip(' �')


MARK = {'apply': '- [ ]', 'done': '- [x]', 'na': '- N/A', 'deviation': '- DEVIATION', 'out': '- AAA'}


def settled(d):
    """An item that applies is done once it has sub-items and every one is ticked."""
    if d and d[0] == 'apply' and d[2] and all(x.startswith('[x] ') for x in d[2]):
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
    counts = {'WCAG 2.2': {}, 'Opquast v5': {}, 'R items': {}}
    out = []
    principle = guideline = None
    for prin, guide, sc in load_wcag():
        if prin != principle:
            principle = prin
            out += ['', f'### {prin}']
        if guide != guideline:
            guideline = guide
            out += ['', f'#### {guide}', '']
        num, level = sc['num'], sc['level']
        d = settled(OUT_OF_TARGET if level == 'AAA' else W.get(num))
        if num == '4.1.1':
            d = W['4.1.1']
        key = d[0] if d else 'untailored'
        counts['WCAG 2.2'][key] = counts['WCAG 2.2'].get(key, 0) + 1
        title = ' '.join((sc.get('title') or '').split())
        out += render(f'**{num} {sc["handle"]}** ({level or "obsolete"}) {title}', d)
    wcag = out

    out, theme = [], None
    for r in csv.DictReader(open(os.path.join(SRC, 'opquast_v5_rules.csv'), encoding='utf-8')):
        rid = int(r['id'])
        if r['theme'] != theme:
            theme = r['theme']
            out += ['', f'### {theme}', '']
        d = O.get(rid, O.get(theme))
        key = d[0] if d else 'untailored'
        counts['Opquast v5'][key] = counts['Opquast v5'].get(key, 0) + 1
        out += render(f'**Opquast {rid}** {clean(r["rule"])}', d)
    opq = out

    out = []
    for rid, source, req, subs in R:
        status = 'done' if all(s.startswith('[x] ') for s in subs) else 'apply'
        counts['R items'][status] = counts['R items'].get(status, 0) + 1
        out += [f'{MARK[status]} **{rid}** {req}', f'  - Source: {source}.']
        out += [f'  - [x] {s[4:]}' if s.startswith('[x] ') else f'  - [ ] {s}'
                for s in subs]
    ritems = out

    order = ['apply', 'done', 'deviation', 'na', 'out', 'untailored']
    totals = ['| Source | apply | done | deviation | N/A | AAA | to tailor | total |',
              '|---|---|---|---|---|---|---|---|']
    for name, c in counts.items():
        totals.append(f'| {name} | ' + ' | '.join(str(c.get(k, 0)) for k in order)
                      + f' | {sum(c.values())} |')

    head = [
        '# Website verification checklist',
        '',
        'For cosmicresurgence.com: the static archive of the original Cosmic '
        'Supremacy site, the override pages written for the revival, and the '
        'launcher download. Rerun the items a change touches before each '
        '`firebase deploy --only hosting`.',
        '',
        'Written for the published site. Unchecked items are the gap to it. '
        'Scope is what the live site serves; archive content not yet migrated '
        'and published (the forum, unstaged pages) is outside it until it is '
        '(R6).',
        '',
        '**Sources.** W3C Web Content Accessibility Guidelines 2.2 (W3C '
        'Recommendation, 12 December 2024; criterion text reproduced under the W3C '
        'Document License, https://www.w3.org/TR/WCAG22/) and the Opquast Digital '
        'Quality Framework, Rules 2025, version 5.0 (CC BY-SA 4.0, '
        'https://checklists.opquast.com/en/digital-quality/; rule text reproduced, '
        'and this checklist is shared under the same licence). The R items '
        'paraphrase guidance documents and cite each. Target: WCAG 2.2 Level AA. '
        'See `Checklist_Sources.md` for why these sources were chosen.',
        '',
        'Generated by `build_website_checklist.py` beside this file.',
        '',
        '## How to read an item',
        '',
        '- `- [ ]` applies and is not yet verified; the sub-items are this site\'s '
        'checks.',
        '- `- [x]` verified, with what verified it.',
        '- `- N/A` does not apply, with the reason.',
        '- `- AAA` WCAG Level AAA, beyond the target.',
        '',
        '## The site, as measured on 7 October 2026',
        '',
        '| Fact | Value |',
        '|---|---|',
        '| HTML pages in `site/public` | 229 (set `full`) |',
        '| Pages with no `lang` on `<html>` | 21 |',
        '| Pages with a viewport meta tag | 1 |',
        '| Pages with a canonical link | 0 |',
        '| Pages embedding Flash | 4 |',
        '| Pages with audio or video elements | 17 |',
        '| Pages loading resources over `http://` | 3 |',
        '| Live forms | 2, both archived and both asking for a password (R4) |',
        '| Security headers in `site/firebase.json` | none |',
        '| `sitemap.xml` | absent |',
        '| Privacy page | absent |',
        '| Download page | offers v0.1.0; current build v0.1.8 (R8) |',
        '',
        '## Totals',
        '',
    ] + totals + ['', '## Resurgence items (R)', ''] + ritems + \
        ['', '## WCAG 2.2'] + wcag + ['', '## Opquast Digital Quality Framework v5'] + opq
    text = '\n'.join(head) + '\n'
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    print(f'wrote {OUT}')
    for line in totals[2:]:
        print(line)


if __name__ == '__main__':
    main()
