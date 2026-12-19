"""Site-wide edits applied to every staged page.

Some changes cannot be expressed as a file in `overrides/`. The navigation bar
and the support email addresses appear in all 425 archived pages, so replacing
them page by page would mean 425 near-identical override files that all have to
be regenerated whenever the archive is re-staged.

Anything here runs against every page during staging, after the archived markup
has been link-rewritten and before the attribution footer is injected. Add
per-page changes to `overrides/` instead; only put a patch here when it genuinely
applies site-wide.

Each patch is `(description, function)` where the function takes the page HTML
and returns it changed or unchanged. `stage.py` reports how many pages each one
touched, which is the quickest way to notice a patch that has silently stopped
matching after the archive is re-staged.
"""

import html as _html
import json
import os
import re
import urllib.parse

GITHUB = "https://github.com/rsfutch77/Cosmic-Supremacy-Resurgence"
GITHUB_ISSUES = GITHUB + "/issues"
FACEBOOK_GROUP = "https://www.facebook.com/groups/145339627564"

# The menu is a fixed-width strip. The eight original tabs were sized to total
# exactly this; drop one and the remainder have to be resized or the bar ends
# short of its own background image.
MENU_TOTAL_PX = 990

_MENU_RE = re.compile(r"(<ul id='menu'>)(.*?)(</ul>)", re.S)
_ITEM_RE = re.compile(r"<li\b[^>]*>.*?</li>", re.S)


def _set_width(fragment, px):
    return re.sub(r"width:\s*\d+px;", "width:%dpx;" % px, fragment)


def remove_live_chat(html):
    """Drop the Live Chat tab and re-space the survivors across the bar.

    Live chat needs a server nobody is running, so the tab only ever leads to an
    archived snapshot of an empty room.
    """
    m = _MENU_RE.search(html)
    if not m:
        return html
    items = _ITEM_RE.findall(m.group(2))
    kept = [it for it in items
            if not re.search(r">\s*LIVE CHAT\s*<", it, re.I)]
    if len(kept) == len(items):
        return html

    # Distribute the freed pixels so the widths still sum to the bar width.
    base, extra = divmod(MENU_TOTAL_PX, len(kept))
    resized = []
    for i, it in enumerate(kept):
        px = base + (1 if i >= len(kept) - extra else 0)
        it = _set_width(it, px)
        # first/last carry rounded corners, so the classes must follow the move
        it = re.sub(r"class='(?:first|last)'", "class=''", it)
        if i == 0:
            it = it.replace("<li class=''", "<li class='first'", 1)
        elif i == len(kept) - 1:
            it = it.replace("<li class=''", "<li class='last'", 1)
        resized.append(it)

    return html[:m.start()] + m.group(1) + "".join(resized) + m.group(3) + html[m.end():]


# The tab keeps its width and its place at the end of the bar; only the label
# and the destination change.
_FORUM_TAB_RE = re.compile(
    r"(<a\s[^>]*href=)(['\"])[^'\"]*forum/[^'\"]*(['\"])([^>]*>)\s*FORUM\s*(</a>)",
    re.I)


def repoint_forum_tab(html):
    """Send the Forum tab to the Facebook group.

    The forum is not republished, so the tab led to the "not restored yet" 404
    on every page. The Facebook group is where the discussion actually happens,
    which makes it the honest destination for the bar's discussion tab.
    """
    m = _MENU_RE.search(html)
    if not m:
        return html
    menu = _FORUM_TAB_RE.sub(
        lambda t: (t.group(1) + t.group(2) + FACEBOOK_GROUP + t.group(3)
                   + " target='_blank'" + t.group(4) + "FACEBOOK" + t.group(5)),
        m.group(0))
    if menu == m.group(0):
        return html
    return html[:m.start()] + menu + html[m.end():]


_MAILTO_RE = re.compile(
    r"<a\s+href=['\"]mailto:[A-Za-z0-9._%+-]+@cosmicsupremacy\.com[^'\"]*['\"][^>]*>"
    r".*?</a>", re.S | re.I)


def redirect_support_email(html):
    """Point the old support addresses at GitHub issues.

    Nobody receives mail at cosmicsupremacy.com any more, so a mailto: is a dead
    end that looks like a working contact route.
    """
    html = _MAILTO_RE.sub(
        '<a href="%s" target="_blank">report it on GitHub</a>' % GITHUB_ISSUES,
        html)
    # One address appears as prose rather than as a link.
    html = re.sub(
        r"The e-mail will be sent from admin@cosmicsupremacy\.com\.",
        "Account e-mail is not running yet.", html)
    # Anything left over, so no dead address survives a future re-stage.
    html = re.sub(r"[A-Za-z0-9._%+-]+@cosmicsupremacy\.com",
                  "the project's GitHub issues", html)
    return html


def _drop_subtab(html, href_fragment):
    """Remove one tab from a sub-tab strip and re-mark first/last."""
    pat = re.compile(
        r"<li[^>]*>\s*<a\s+href=['\"][^'\"]*" + href_fragment
        + r"[^'\"]*['\"][^>]*>.*?</a>\s*</li>", re.S | re.I)
    m = pat.search(html)
    if not m:
        return html
    html = html[:m.start()] + html[m.end():]
    # Whichever tab is now last has to carry the rounded corner.
    tabs = re.search(r"(<ul id='tab'>)(.*?)(</ul>)", html, re.S)
    if tabs:
        items = re.findall(r"<li.*?</li>", tabs.group(2), re.S)
        if items:
            fixed = []
            for i, it in enumerate(items):
                it = re.sub(r"class='(?:first|last)'", "class=''", it)
                if i == 0:
                    it = it.replace("<li class=''", "<li class='first'", 1)
                if i == len(items) - 1:
                    it = it.replace("<li class=''", "<li class='last'", 1)
                fixed.append(it)
            html = (html[:tabs.start()] + tabs.group(1) + "".join(fixed)
                    + tabs.group(3) + html[tabs.end():])
    return html


def remove_firewall_subtab(html):
    """The advice was about opening ports to a server that no longer exists."""
    return _drop_subtab(html, r"download_firewall\.php")


def remove_todo_subtab(html):
    """The list lives on as GitHub issues labelled `original list`, and is retired.

    It tracked a live game's backlog against a forum that is not published,
    so every item linked somewhere that cannot be read.
    """
    return _drop_subtab(html, r"wiki/dev")


def remove_tools_subtab(html):
    """Hidden for now: the tools were helper spreadsheets for a live game."""
    return _drop_subtab(html, r"wiki/tools")


def remove_wallpapers_subtab(html):
    """Only thumbnails survived the archive, so the page is not worth showing."""
    return _drop_subtab(html, r"wiki/wallpapers")


_CONTACT_RE = re.compile(
    r"<a\s[^>]*href=['\"][^'\"]*(?:support_)?contact\.php[^'\"]*['\"][^>]*>(.*?)</a>",
    re.S | re.I)


_TABSTRIP_RE = re.compile(r"<ul id='tab'>.*?</ul>", re.S)


def redirect_contact_links(html):
    """Repoint 'contact support' links in page bodies at GitHub issues.

    These are scattered through the wiki as absolute links to contact.php on the
    original domain, which is dead. Doing it here rather than per page catches
    the duplicate copies DokuWiki left behind under _export/ and */index.html.

    The sub-tab strip is left alone. Its Contact tab is part of the site's
    navigation and should keep both its label and its destination; the Contact
    page it leads to is what carries the GitHub link.
    """
    strip = _TABSTRIP_RE.search(html)
    if not strip:
        return _CONTACT_RE.sub(_to_github, html)
    head, tabs, tail = html[:strip.start()], strip.group(0), html[strip.end():]
    return _CONTACT_RE.sub(_to_github, head) + tabs + _CONTACT_RE.sub(_to_github, tail)


def _to_github(m):
    return '<a href="%s" target="_blank">%s</a>' % (GITHUB_ISSUES, m.group(1))


# Only href/src/action are rewritten. title= and og:image content= keep the
# original absolute URL: they are not clickable, and leaving them records what
# the address used to be.
_ABS_SELF_RE = re.compile(
    r"(?P<attr>(?:href|src|action)\s*=\s*(?P<q>[\"']))"
    r"https?://(?:www\.)?cosmicsupremacy\.com"
    r"(?P<path>/[^\"']*)(?P=q)", re.I)


def localise_self_links(html):
    """Rewrite absolute links back to this site as site-relative paths.

    The archive is full of links that spell out the original domain. Left alone
    they point at a host that no longer answers, which is indistinguishable from
    a broken site. Made relative, they either hit the restored page or land on
    the "not restored yet" 404, which is the honest answer either way.
    """
    return _ABS_SELF_RE.sub(
        lambda m: m.group("attr") + m.group("path") + m.group("q"), html)


_BEACON_RE = re.compile(
    r"<div class=\"no\"><img[^>]*indexer\.php[^>]*/?>\s*</div>", re.I)
_BEACON_IMG_RE = re.compile(r"<img[^>]*indexer\.php[^>]*/?>", re.I)


def strip_indexer_beacons(html):
    """Remove DokuWiki's indexer pixel.

    It is a 1x1 tracking image pointing at a PHP endpoint that was never
    archived. It renders as a broken-image icon and marks 165 references as
    missing, drowning out the images that a reader would actually notice.
    """
    html = _BEACON_RE.sub("", html)
    return _BEACON_IMG_RE.sub("", html)


# Fourteen of the twenty smiley GIFs this wiki used were never archived, and the
# six that survive are 2008-era 15px GIFs. Mixing the two looks broken, most
# obviously on the DokuWiki syntax page that lists them all in one table, so all
# of them become Unicode emoji: nothing to host, nothing to license, and they
# scale with the surrounding text.
#
# Keys are the image filename; values are (emoji, the alt text DokuWiki used).
SMILEYS = {
    "icon_smile.gif":     ("\N{SLIGHTLY SMILING FACE}", ":-)"),
    "icon_smile2.gif":    ("\N{SMILING FACE WITH SMILING EYES}", "=)"),
    "icon_biggrin.gif":   ("\N{GRINNING FACE WITH SMILING EYES}", ":-D"),
    "icon_wink.gif":      ("\N{WINKING FACE}", ";-)"),
    "icon_sad.gif":       ("\N{SLIGHTLY FROWNING FACE}", ":-("),
    "icon_cool.gif":      ("\N{SMILING FACE WITH SUNGLASSES}", "8-)"),
    "icon_confused.gif":  ("\N{CONFUSED FACE}", ":-?"),
    "icon_doubt.gif":     ("\N{FACE WITH ONE EYEBROW RAISED}", ":-/"),
    "icon_doubt2.gif":    ("\N{THINKING FACE}", ":-\\"),
    "icon_eek.gif":       ("\N{FACE SCREAMING IN FEAR}", "8-O"),
    "icon_surprised.gif": ("\N{FACE WITH OPEN MOUTH}", ":-O"),
    "icon_neutral.gif":   ("\N{NEUTRAL FACE}", ":-|"),
    "icon_lol.gif":       ("\N{FACE WITH TEARS OF JOY}", "LOL"),
    "icon_razz.gif":      ("\N{FACE WITH STUCK-OUT TONGUE}", ":-P"),
    "icon_fun.gif":       ("\N{GRINNING CAT FACE WITH SMILING EYES}", "^_^"),
    "icon_silenced.gif":  ("\N{ZIPPER-MOUTH FACE}", ":-X"),
    "icon_exclaim.gif":   ("\N{HEAVY EXCLAMATION MARK SYMBOL}", ":!:"),
    "icon_question.gif":  ("\N{BLACK QUESTION MARK ORNAMENT}", ":?:"),
    "fixme.gif":          ("\N{WARNING SIGN}", "FIXME"),
    "delete.gif":         ("\N{CROSS MARK}", "DELETEME"),
    "wink.gif":           ("\N{WINKING FACE}", ";-)"),
    # The forum's set, which the news posts use. None of it was archived.
    "smile.gif":          ("\N{SLIGHTLY SMILING FACE}", "Smile"),
    "biggrin.gif":        ("\N{GRINNING FACE WITH SMILING EYES}", "Big Grin"),
    "confused.gif":       ("\N{CONFUSED FACE}", "Confused"),
    "cool.gif":           ("\N{SMILING FACE WITH SUNGLASSES}", "Cool"),
    "crying.gif":         ("\N{CRYING FACE}", "Crying"),
    "eek.gif":            ("\N{FACE SCREAMING IN FEAR}", "Shocked"),
    "evil.gif":           ("\N{SMILING FACE WITH HORNS}", "Evil"),
    "lol.gif":            ("\N{FACE WITH TEARS OF JOY}", "LOL"),
    "mad.gif":            ("\N{POUTING FACE}", "Mad"),
    "neutral.gif":        ("\N{NEUTRAL FACE}", "Neutral"),
    "redface.gif":        ("\N{FLUSHED FACE}", "Red Face"),
    "rolleyes.gif":       ("\N{FACE WITH ROLLING EYES}", "Roll Eyes"),
    "surprised.gif":      ("\N{FACE WITH OPEN MOUTH}", "Surprised"),
    "tongue.gif":         ("\N{FACE WITH STUCK-OUT TONGUE}", "Tongue"),
}

_SMILEY_IMG_RE = re.compile(
    r'<img[^>]*?src\s*=\s*(?:"(?P<dq>[^"]*)"|\'(?P<sq>[^\']*)\')[^>]*>',
    re.I)


def modernise_smileys(html):
    """Swap smiley images for the equivalent emoji."""

    def sub(m):
        src = m.group("dq")
        if src is None:
            src = m.group("sq")
        low = src.lower()
        if "/smileys/" not in low and "/smilies/" not in low:
            return m.group(0)
        name = low.rsplit("/", 1)[-1].split("?")[0]
        entry = SMILEYS.get(name)
        if not entry:
            return m.group(0)
        emoji, alt = entry
        return ('<span class="smiley" title="%s" role="img" '
                'aria-label="%s">%s</span>' % (alt, alt, emoji))

    return _SMILEY_IMG_RE.sub(sub, html)


# Anchors pointing at the two retired ToDo pages. Most are written relative
# ("../dev.html"), so matching on a full path would miss them.
_ANCHOR_RE = re.compile(
    r"<a[^>]*href=(?:\"([^\"]*)\"|'([^']*)')[^>]*>.*?</a>", re.S | re.I)
_LI_RE = re.compile(r"<li[^>]*>.*?</li>", re.S | re.I)
_BCSEP_RE = re.compile(r"\s*<span class=\"bcsep\">[^<]*</span>", re.I)


def _is_retired(href):
    path = href.split("?")[0].split("#")[0].lower()
    return path.endswith("/dev.html") or path == "dev.html" or "todo-guide" in path


def remove_retired_links(html):
    """Drop links to the retired ToDo pages.

    Both are GitHub issues labelled `original list`.
    A list entry goes whole, because the text beside it describes a page that
    no longer exists. Anywhere else the anchor goes on its own, taking a
    following breadcrumb separator with it so no trail ends in a chevron.
    """

    def li_holds_retired(m):
        for am in _ANCHOR_RE.finditer(m.group(0)):
            if _is_retired(am.group(1) or am.group(2) or ""):
                return ""
        return m.group(0)

    html = _LI_RE.sub(li_holds_retired, html)

    def drop_anchor(m):
        if _is_retired(m.group(1) or m.group(2) or ""):
            return ""
        return m.group(0)

    html = _ANCHOR_RE.sub(drop_anchor, html)
    # A separator left stranded at the start of a trail or doubled up.
    html = re.sub(r'(<span class="bcsep">[^<]*</span>\s*){2,}',
                  lambda m: m.group(1), html, flags=re.I)
    return html


# The home page carries the same note inline, written when its override was made
# by hand. Every other page gets it from here.
ACCOUNT_NOTE = """<!-- [ ] TODO: restore the account login here when multiplayer is implemented.
     Hidden for now because there is no server to authenticate against: the
     original form posted to this page with action=login, and Register and
     Forgot Password both pointed at pages that cannot work yet. -->"""

_ACCOUNT_RE = re.compile(r"<div\s+class=['\"]section account['\"]\s*>", re.I)
_DIV_TAG_RE = re.compile(r"<div\b[^>]*>|</div\s*>", re.I)


def remove_account_box(html):
    """Drop the Account panel from the right-hand column.

    The form posts a login to a static host, and Register and Forgot Password
    lead to archived pages that cannot do anything. Left in place it is the most
    inviting thing on the page, so a new arrival's first action fails.

    The panel wraps four nested divs, so the end is found by counting depth
    rather than matching to the first `</div>`, which would close the header and
    orphan the rest.
    """
    m = _ACCOUNT_RE.search(html)
    if not m:
        return html
    depth = 0
    for tag in _DIV_TAG_RE.finditer(html, m.start()):
        depth += -1 if tag.group(0).startswith("</") else 1
        if depth == 0:
            return html[:m.start()] + ACCOUNT_NOTE + html[tag.end():]
    # Unbalanced markup: leave the page alone rather than truncate it.
    return html


# The home page override was written with this note inline. The patch rewrites
# it to the same text, so the wording lives here and every page follows it.
GALAXIES_NOTE = (
    "<p><b>Galaxy One is open.</b><br><span class='small'>Download the "
    "launcher to join.</span></p>")

# The listing the referee publishes after each tick (server/public_listing.py).
GALAXIES_SRC = ("https://firebasestorage.googleapis.com/v0/b/"
                "cs-resurgence.firebasestorage.app/o/public%2Fgalaxies.json?alt=media")

# The note stays when the listing cannot be read or names no galaxy.
GALAXIES_PANEL = (
    "<div id='galaxy-list' data-src='" + GALAXIES_SRC + "'>" + GALAXIES_NOTE
    + "</div><script type='text/javascript' src='/scripts/galaxies.js'></script>")

_GALAXIES_RE = re.compile(r"<div\s+class=['\"]section galaxies['\"]\s*>", re.I)
_SECTION_CONTENT_RE = re.compile(
    r"<div\s+class=['\"]section_content['\"]\s*>", re.I)
# The panel's title; it lists only the galaxies running now.
_GALAXIES_HEADER_RE = re.compile(r"(>\s*)Galaxies(\s*<)")


def replace_galaxy_list(html):
    """Replace the archived galaxy list with the live one.

    The Galaxies panel lists whatever galaxies were running on the day the page
    was captured, with a registered-player count and links into galaxy pages
    that either 404 or show a snapshot of a game from 2023. Each page was
    captured on a different day, so the counts disagree with each other as well
    as with reality. `galaxies.js` fills the panel with the open galaxies'
    titles and turns, and the coming-soon note stays until it does. The
    header reads "Active Galaxies".

    Only the panel's content is replaced. The header and footer divs carry the
    panel's background art, so the box keeps its place in the column.
    """
    m = _GALAXIES_RE.search(html)
    if not m:
        return html
    content = _SECTION_CONTENT_RE.search(html, m.end())
    if not content:
        return html
    depth = 1
    for tag in _DIV_TAG_RE.finditer(html, content.end()):
        depth += -1 if tag.group(0).startswith("</") else 1
        if depth == 0:
            header = _GALAXIES_HEADER_RE.sub(
                r"\1Active Galaxies\2", html[m.end():content.start()])
            return (html[:m.end()] + header
                    + html[content.start():content.end()] + "\n\t    "
                    + GALAXIES_PANEL + "\n\t" + html[tag.start():])
    # Unbalanced markup: leave the page alone rather than truncate it.
    return html


# The footer's bookmark bar links to Digg, del.icio.us, Ma.gnolia and other
# services that are gone, and its RSS feed is an archived copy that never updates.
_SOCIAL_BAR_RE = re.compile(
    r"<div\s+class=['\"]social['\"][^>]*>(?:(?!<div\b).)*?</div\s*>\s*", re.I | re.S)


def remove_social_bar(html):
    return _SOCIAL_BAR_RE.sub("", html)


# DokuWiki's Search, Login, Index, Recent changes, Old revisions and Show page
# buttons are forms that ask the wiki engine for a page, and no engine runs here.
# Each carries a hidden `do` field, which no other form on the site has.
_WIKI_FORM_RE = re.compile(
    r"<form\b(?:(?!</form>).)*?name=['\"]do['\"](?:(?!</form>).)*?</form\s*>", re.I | re.S)


def remove_wiki_buttons(html):
    return _WIKI_FORM_RE.sub("", html)


# The sidebar's Game Preview box plays the trailer through a Flash player,
# which no browser runs. The override pages show the same trailer as an MP4
# in a video element; the archive pages get the same markup.
_FLASH_PREVIEW_RE = re.compile(
    r"<embed\b[^>]*?src=['\"]/images/preloadFLV\.swf['\"][^>]*?/?>", re.I | re.S)
PREVIEW_VIDEO = ("<video width='180' height='132' autoplay loop >\n"
                 "    <source type='video/mp4' src='/images/preview.mp4' ></source>\n"
                 "    Videos not supported by this browser\n"
                 "</video>")


def replace_flash_preview(html):
    return _FLASH_PREVIEW_RE.sub(lambda _m: PREVIEW_VIDEO, html)


# The trailer is silent, so its text alternative is a description (WCAG
# 1.2.1), read out with the video and hidden on screen.
_PREVIEW_VIDEO_RE = re.compile(
    r"<video\b(?![^>]*aria-describedby)([^>]*)>(\s*<source[^>]*/images/preview\.mp4.*?</video>)",
    re.I | re.S)
PREVIEW_DESCRIPTION = (
    "<p id='preview-description' class='visually-hidden'>Game preview, a silent two-minute "
    "tour of the game: the galaxy map with its suns and planets, the empire rankings, a "
    "planet's production list and statistics, a fleet moving between systems, the ship "
    "design screen, a planet in orbit, a battle report, and the research tree.</p>"
    "<p class='preview-length' aria-hidden='true'>2:00, silent</p>")


def describe_preview(html):
    return _PREVIEW_VIDEO_RE.sub(
        lambda m: f"<video{m.group(1)} aria-describedby='preview-description'>{m.group(2)}"
                  + PREVIEW_DESCRIPTION, html, count=1)


# Screen readers pick a page's language from the html element. The archive's
# pages state none; the wiki's already say English.
_HTML_TAG_RE = re.compile(r"<html\b(?![^>]*\blang=)([^>]*)>", re.I)


def declare_language(html):
    return _HTML_TAG_RE.sub(lambda m: f'<html lang="en"{m.group(1)}>', html, count=1)


# The Game Preview plays only when the visitor starts it (Opquast 124), from
# a still of its first scene, and loads nothing until then. Its controls
# pause it (WCAG 2.2.2).
PREVIEW_POSTER = "/images/preview_poster.jpg"
_AUTOPLAY_RE = re.compile(r"<video\b([^>]*\bautoplay\b[^>]*?)\s*>", re.I)
_PLAY_ATTR_RE = re.compile(r"\s+(autoplay|controls|muted)\b", re.I)


def video_on_request(html):
    return _AUTOPLAY_RE.sub(
        lambda m: f"<video{_PLAY_ATTR_RE.sub('', m.group(1))} controls muted "
                  f"preload='none' poster='{PREVIEW_POSTER}'>", html)


# Each page's main column is its main landmark (WCAG 1.3.1): the archive and
# the wiki keep it in left_content, the 404 page in its page div.
_MAIN_COLUMN_RE = re.compile(r"<div\b(?![^>]*\brole=)([^>]*\bid=['\"]left_content['\"][^>]*)>", re.I)
_PAGE_DIV_RE = re.compile(r'<div\b(?![^>]*\brole=)([^>]*\bclass="page\b[^"]*"[^>]*)>', re.I)


def mark_main(html):
    if re.search(r"\brole=['\"]main['\"]", html, re.I):
        return html
    new = _MAIN_COLUMN_RE.sub(lambda m: f"<div{m.group(1)} role='main'>", html, count=1)
    if new == html:
        new = _PAGE_DIV_RE.sub(lambda m: f'<div{m.group(1)} role="main">', html, count=1)
    return new


# Every image has a text alternative (WCAG 1.1.1). Score graphs, logos,
# screenshots and installer dialogs say what they show; the news and feature
# illustrations sit beside text that names them, so they are decoration.
_ALT_FOR = [
    (re.compile(r"/scoregraphs/scoregraph_\d+\.png"), "Graph of the players' scores by turn"),
    (re.compile(r"/downloads/(CS_Logo_\w+|CosmicSupremacy)\.(jpg|gif)"), "Cosmic Supremacy logo"),
    (re.compile(r"/images/GalaxyPass\.png"),
     "Firefox asking what to do with GalaxyPass.csgalaxy, set to open it with the Cosmic Supremacy client"),
    (re.compile(r"/images/GalaxyPassManual\.png"),
     "A browser asking whether to save GalaxyPass.csgalaxy, a file type it does not know"),
    (re.compile(r"/pageimages/download\.png"), "Download the installer"),
]
_NO_ALT_IMG_RE = re.compile(r"<img\b(?![^>]*\balt=)([^>]*?)(\s*/?)>", re.I)
_SRC_RE = re.compile(r"\bsrc=['\"]([^'\"]*)", re.I)
_SCREENSHOT_RE = re.compile(r"/images/screen\d+\.png")
_CAPTION_RE = re.compile(r"\s*<br>\s*([^:<]+)", re.I)


def describe_images(html):
    def alt(m):
        src = _SRC_RE.search(m.group(1))
        src = src.group(1) if src else ""
        text = next((t for pat, t in _ALT_FOR if pat.search(src)), "")
        if _SCREENSHOT_RE.search(src):
            cap = _CAPTION_RE.match(html, m.end())
            text = cap.group(1).strip() if cap else "Screenshot"
        return f'<img{m.group(1)} alt="{text}"{m.group(2)}>'
    return _NO_ALT_IMG_RE.sub(alt, html)


# The wiki gave each picture its file name, or nothing, as alt text.
# `image_alts.json` holds the text each one should have, by its media name
# (Opquast 116, 118).
IMAGE_ALTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "image_alts.json")
with open(IMAGE_ALTS, encoding="utf-8") as _fh:
    _WIKI_ALTS = json.load(_fh)
_FILE_ALT_IMG_RE = re.compile(
    r"<img\b[^>]*\balt=(['\"])([^'\"<>]*\.(?:png|jpe?g|gif|bmp))?\1[^>]*>", re.I)
_ALT_ATTR_RE = re.compile(r"\balt=(['\"])[^'\"]*\1")
_TITLE_ATTR_RE = re.compile(r"\s+title=(['\"])[^'\"]*\.(?:png|jpe?g|gif|bmp)\1", re.I)
_MEDIA_PATH_RE = re.compile(r"/wiki/_media/(.+?)(?:@[^.]*)?((?:\.\w+)+)$")
# The wiki's own rendering of a picture; an empty alt elsewhere is decoration.
_WIKI_RENDERED_RE = re.compile(r"/wiki/_media/[^'\"]*@|/wiki/lib/exe/fetch\.php")


def media_name(src):
    """The wiki's name for a picture: `guides/frig.jpg`, or the address it came from."""
    src = _html.unescape(src)
    m = _MEDIA_PATH_RE.search(src.split("?")[0])
    if m:
        return m.group(1) + m.group(2)
    return urllib.parse.parse_qs(urllib.parse.urlparse(src).query).get("media", [src])[0]


def name_wiki_images(html):
    def named(m):
        tag = m.group(0)
        src = _SRC_RE.search(tag)
        if not src or (not m.group(2) and not _WIKI_RENDERED_RE.search(src.group(1))):
            return tag
        text = _WIKI_ALTS.get(media_name(src.group(1)))
        if text is None:
            return tag
        text = _html.escape(text)
        return _TITLE_ATTR_RE.sub("", _ALT_ATTR_RE.sub(lambda _a: f'alt="{text}"', tag, count=1))
    return _FILE_ALT_IMG_RE.sub(named, html)


# A link whose only content is a picture takes its name from the picture's
# text (WCAG 2.4.4, 4.1.2). The wiki gives its pictures an empty alt, and most
# of them link to the picture at full size.
_BARE_IMAGE_LINK_RE = re.compile(
    r"(<a\b[^>]*\bhref=(['\"])([^'\"]*)\2[^>]*>\s*<img\b[^>]*?\balt=)(['\"])\4([^>]*>\s*</a>)", re.I)
_LINK_TEXT_FOR = [
    (re.compile(r"/button5-start\.png"), "Get started"),
    (re.compile(r"/button5-download\.png"), "Download"),
    (re.compile(r"/button5-screenshots\.png"), "Screenshots"),
] + [(re.compile(r"/images/News%d\.png" % n), "Full size: " + text) for n, text in enumerate([
    "An orange planet beside a grey nebula, a small moon above",
    "A bright sun with its planets' orbits",
    "A rust-coloured planet over a small solar system",
    "A glaring white sun behind two green planets",
    "A purple and yellow planet, a small nebula behind it",
    "A grey planet below a blue-white sun and its orbits",
    "A ringed purple planet with a green ringed moon",
    "A pink nebula among stars",
    "A blue and green planet with continents and seas",
    "A blazing sun with a brown planet in front of it",
    "A pale green planet under a hazy nebula",
    "A pale planet in close-up beside a grey nebula",
], 1)]
_PICTURE_HREF_RE = re.compile(r"/_detail/|/_media/|\.(png|jpe?g|gif|svg)\b", re.I)


def _plain_name(path):
    stem = re.split(r"[@?#]", path.rstrip("/").rsplit("/", 1)[-1])[0]
    stem = re.sub(r"(\.\w{2,4})+$", "", stem).replace("_", " ").replace("-", " ")
    return re.sub(r"(?<=[A-Za-z])(?=\d)", " ", stem).strip()


def name_image_links(html):
    def named(m):
        src = _SRC_RE.search(m.group(0))
        src = src.group(1) if src else ""
        text = next((t for pat, t in _ALT_FOR + _LINK_TEXT_FOR if pat.search(src)), "")
        if not text:
            href = m.group(3)
            text = (f"Full size: {_plain_name(src)}" if _PICTURE_HREF_RE.search(href)
                    else _plain_name(href).capitalize())
        return f'{m.group(1)}"{text}"{m.group(5)}'
    return _BARE_IMAGE_LINK_RE.sub(named, html)


# The animated banner loops for ever (WCAG 2.2.2). The page shows its resting
# frame, `overrides/images/CosmicSupremacy_banner_still.png`, and still links
# the animation for download.
_ANIMATED_BANNER = "<img border='0' src='/downloads/CosmicSupremacy.gif' alt=\"Cosmic Supremacy logo\">"
STILL_BANNER = ("<img border='0' src='/images/CosmicSupremacy_banner_still.png' alt=\"Cosmic Supremacy, "
                "A Free Massively Multiplayer Space Strategy Game: the animated banner, shown still\">")


def still_banner(html):
    return html.replace(_ANIMATED_BANNER, STILL_BANNER)


# The wiki lists an empty heading in its contents as a link with no text.
_EMPTY_TOC_LINK_RE = re.compile(r'<a href="#[^"]*" class="toc">\s*</a>')


def drop_empty_toc_links(html):
    return _EMPTY_TOC_LINK_RE.sub("", html)


# The wiki's Italian pages sit in the English site: the menu, notice and
# sidebar stay English and the wiki text is marked Italian (WCAG 3.1.2,
# Opquast 132). In that text, the English contents heading and links to
# English pages say so (Opquast 131). DokuWiki names a page's namespace first
# in its keywords; its index and backlink pages, not indexed, are all English.
_ITALIAN_RE = re.compile(r'<meta name="keywords" content="it,')
_NOINDEX_RE = re.compile(r'<meta name="robots" content="noindex', re.I)
_WIKI_TEXT_RE = re.compile(r'(<div class="page")(>.*?)(<div class="meta">)', re.S)
_OUT_LINK_RE = re.compile(r'<a\b(?![^>]*\bhreflang=)([^>]*\bhref="(?!#|/wiki/it/|/wiki/_detail/|/wiki/_media/)[^"]*"[^>]*)>([^<]*)', re.I)
_URL_TEXT_RE = re.compile(r"^\s*(https?://\S*)?\s*$")


def _english_link(m):
    lang = "" if _URL_TEXT_RE.match(m.group(2)) else ' lang="en"'
    return f'<a{m.group(1)} hreflang="en"{lang}>{m.group(2)}'


def mark_italian(html):
    if not _ITALIAN_RE.search(html) or _NOINDEX_RE.search(html) or ' lang="it"' in html:
        return html
    def text(m):
        body = m.group(2).replace('<div class="tocheader', '<div lang="en" class="tocheader', 1)
        return f'{m.group(1)} lang="it" xml:lang="it"{_OUT_LINK_RE.sub(_english_link, body)}{m.group(3)}'
    return _WIKI_TEXT_RE.sub(text, html, count=1)


# A link into the Italian wiki says its page is Italian (Opquast 131).
_ITALIAN_LINK_RE = re.compile(r'<a\b(?![^>]*\bhreflang=)([^>]*\bhref="/wiki/it/[^"]*")', re.I)


def mark_italian_links(html):
    return _ITALIAN_LINK_RE.sub(r'<a\1 hreflang="it"', html)


# A final-score table's first row holds its column headings (WCAG 1.3.1). The
# archive marks them as bold data cells, after a table tag left unclosed.
_SCORE_TABLE_RE = re.compile(r"<table id='list'<tr>(.*?)</tr>", re.S)
_BOLD_CELL_RE = re.compile(r"<td\b([^>]*)><b>(.*?)</b></td>", re.S)


def _heading_cell(m):
    attrs = m.group(1) if "align=" in m.group(1) else m.group(1) + " align='left'"
    return f"<th scope='col'{attrs}>{m.group(2)}</th>"


def label_score_tables(html):
    return _SCORE_TABLE_RE.sub(
        lambda m: f"<table id='list'><tr>{_BOLD_CELL_RE.sub(_heading_cell, m.group(1))}</tr>", html)


# The galaxy history lays its galaxies out in a grid of cells, not a data table.
_GALAXY_GRID = "<table id='list' width='100%'>"


def mark_galaxy_grid(html):
    return html.replace(_GALAXY_GRID, "<table id='list' width='100%' role='presentation'>")


# overrides/css/access.css holds the contrast, target size and reflow fixes.
# It comes last in the head, so it wins over the archive's stylesheets.
ACCESS_CSS = "<link href='/css/access.css' rel='stylesheet' type='text/css' />"
VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1" />'
_HEAD_END_RE = re.compile(r"</head>", re.I)


def link_access_css(html):
    if ACCESS_CSS in html:
        return html
    return _HEAD_END_RE.sub(lambda m: ACCESS_CSS + "\n" + m.group(0), html, count=1)


# Phones lay a page out at the screen's width, so the stacked layout applies.
def fit_the_screen(html):
    if re.search(r"<meta[^>]+name=['\"]viewport['\"]", html, re.I):
        return html
    return _HEAD_END_RE.sub(lambda m: VIEWPORT + "\n" + m.group(0), html, count=1)


# The wiki's back-to-top control is a button inside a link, two targets on one
# spot (WCAG 2.5.8). A plain link does the same without script.
_BACK_TO_TOP_RE = re.compile(
    r'<a class="nolink" href="#dokuwiki__top"><input type="button" class="button" '
    r'value="Back to top"[^>]*/></a>')
BACK_TO_TOP = '<a class="backtotop" href="#dokuwiki__top">Back to top</a>'


def plain_back_to_top(html):
    return _BACK_TO_TOP_RE.sub(BACK_TO_TOP, html)


# The front page's art is 1448 px wide, drawn at 640. Each screen fetches the
# copy its width needs (overrides/wiki/_media/manual/karei-s-art-*.jpg).
_ART = '/wiki/_media/manual/karei-s-art'
_FRONT_ART = f'<img src="{_ART}.jpg" alt="" border="0" width="640" height="480"'
# The archived first news page shows the full-size file, shrunk by the browser.
_FRONT_ART_SHRUNK = f'<img src="{_ART}.jpg" alt="" border="0" class="resizeImage"'
FRONT_ART = (f'<img src="{_ART}-640.jpg" srcset="{_ART}-640.jpg 640w, {_ART}-960.jpg 960w, '
             f'{_ART}-1280.jpg 1280w" sizes="(max-width: 989px) 100vw, 640px" alt="" border="0" '
             f'width="640" height="480"')


# A wiki page whose author wrapped DokuWiki heading markup in a colour span
# shows the equals signs as text (Opquast 14). They become the bold label
# the author meant.
_RAW_HEADING_RE = re.compile(r"(?<![=\w])(={4,6})[ \t]*([^=<>\n]{1,80}?)[ \t]*\1(?![=\w])")


def render_raw_headings(html):
    return _RAW_HEADING_RE.sub(r"<strong>\2</strong>", html)


# The manual's contents page links the glossary, which the revival added
# (Opquast 7).
_MANUAL_WELCOME = "<p>\nWelcome to the Manual of Cosmic Supremacy.\n</p>"
GLOSSARY_LINK = ("<p>\nNew to a term? The <a href=\"/wiki/manual/glossary.html\" "
                 "class=\"wikilink1\" title=\"manual:glossary\">Glossary</a> explains "
                 "the game's terms and abbreviations.\n</p>")


def link_glossary(html):
    if GLOSSARY_LINK in html:
        return html
    return html.replace(_MANUAL_WELCOME, _MANUAL_WELCOME + "\n\n" + GLOSSARY_LINK, 1)


# The banner at the top of every page leads home (Opquast 155).
_EMPTY_HEADER = "<div id='page_header'></div>"
HOME_LINK = ("<div id='page_header'><a class='home-link' href='/'>"
             "Cosmic Supremacy home page</a></div>")


def link_banner_home(html):
    return html.replace(_EMPTY_HEADER, HOME_LINK)


# The menu tab and page tab for where the visitor is say so to screen readers
# (Opquast 157); the archive's styles already show them.
_ACTIVE_TAB_RE = re.compile(r"""(<li\b[^>]*\bid=['"]active['"][^>]*>\s*<a\b)(?![^>]*aria-current)""", re.I)


def mark_current_tab(html):
    return _ACTIVE_TAB_RE.sub(r'\1 aria-current="true"', html)


# The page tabs mark their current tab with a class, so the menu's
# id='active' is the page's only one (Opquast 236).
_TAB_LIST_RE = re.compile(r"<ul id='tab'>.*?</ul>", re.S)
_TAB_ACTIVE_RE = re.compile(r"class='([^']*)' id='active'")


def unique_active_ids(html):
    def tabs(m):
        return _TAB_ACTIVE_RE.sub(lambda n: "class='%s'" % (n.group(1) + " current").strip(), m.group(0))
    return _TAB_LIST_RE.sub(tabs, html)


# The archive's pages are stored as UTF-8 but declared ISO-8859-15 (Opquast 233).
_LATIN_CHARSET_RE = re.compile(r"charset=iso-8859-15", re.I)


def declare_utf8(html):
    return _LATIN_CHARSET_RE.sub("charset=utf-8", html)


# Archive news dates are day first, 05.04.2015 (Opquast 231).
_NEWS_DATE_RE = re.compile(r"(<span class='newsdate'>Posted on )(\d\d)\.(\d\d)\.(\d{4})(</span>)")


def machine_news_dates(html):
    return _NEWS_DATE_RE.sub(r"\1<time datetime='\4-\3-\2'>\2.\3.\4</time>\5", html)


# A wiki table with column headings is named after the heading above it; one
# with a single heading or none is a box of links (Opquast 242, 243).
_WIKI_TABLE_RE = re.compile(r'<table class="inline">(.*?)</table>', re.S)
_HEADING_RE = re.compile(r"<h([1-6])\b[^>]*>(.*?)</h\1>", re.S)


def label_wiki_tables(html):
    def label(m):
        body = m.group(1)
        if body.count("<th") < 2:
            return '<table class="inline" role="presentation">%s</table>' % body
        heads = list(_HEADING_RE.finditer(html, 0, m.start()))
        if not heads:
            return m.group(0)
        name = " ".join(re.sub(r"<[^>]+>", "", heads[-1].group(2)).split())
        return '<table class="inline"><caption class="visually-hidden">%s</caption>%s</table>' % (name, body)
    return _WIKI_TABLE_RE.sub(label, html)


# Pictures players hosted elsewhere load over https (Opquast 200); the ones
# their hosts no longer serve say so (checked 5 December 2026).
LOST_OUTSIDE_IMAGES = {
    "i922.photobucket.com/albums/ad67/raf7/Macadamia_zpsgt9o1vyp.jpg",
    "i922.photobucket.com/albums/ad67/raf7/PlainVanillaTG_zpscb686a16.jpg",
    "i922.photobucket.com/albums/ad67/raf7/Water_Element_Symbol_zpsoyqbvqqz.png",
    "i922.photobucket.com/albums/ad67/raf7/Zebra1_zpsvknsymmd.jpg",
    "i922.photobucket.com/albums/ad67/raf7/aprilfoolsday_zpsf77d97ee.jpg",
    "i922.photobucket.com/albums/ad67/raf7/lucky_charm_pik_zpsb0lnfgdb.jpg",
    "store.isons.com/content/220634/product_images/Nuts/Carpathian_English_Walnut.jpg",
    "www.natlong.com/1ss.jpg",
    "www.natlong.com/yah.jpg",
}
LOST_IMAGE_NOTE = ('<span style="display:inline-block;padding:4px 8px;margin:10px;'
                   'border:1px dashed #888;color:#ccc;font:11px Verdana,sans-serif;">'
                   'picture no longer online</span>')
_HTTP_IMG_RE = re.compile(r"""<img\b[^>]*?\ssrc=(["'])http://([^"']+)\1[^>]*>""", re.I)


def secure_outside_images(html):
    def fix(m):
        if m.group(2) in LOST_OUTSIDE_IMAGES:
            return LOST_IMAGE_NOTE
        return m.group(0).replace("http://" + m.group(2), "https://" + m.group(2), 1)
    return _HTTP_IMG_RE.sub(fix, html)


# The archive's feed link lost its host; the feed is on this site.
def local_feed_link(html):
    return html.replace("href='http:///rssfeed.php", "href='/rssfeed.php")


# The menu's capitals come from the stylesheet (Opquast 192), so screen readers
# read words, not letters.
MENU_WORDS = {"THE GAME": "The game", "DOWNLOAD": "Download", "SCREENSHOTS": "Screenshots",
              "COMMUNITY": "Community", "SUPPORT": "Support", "WIKI / MANUAL": "Wiki / manual",
              "FACEBOOK": "Facebook"}
_MENU_LIST_RE = re.compile(r"<ul id=['\"]menu['\"].*?</ul>", re.S)
_MENU_LABEL_RE = re.compile(r"(>)(%s)(</a>)" % "|".join(re.escape(k) for k in MENU_WORDS))


def menu_case(html):
    return _MENU_LIST_RE.sub(lambda m: _MENU_LABEL_RE.sub(
        lambda n: n.group(1) + MENU_WORDS[n.group(2)] + n.group(3), m.group(0)), html)


# Links open in the same window (Opquast 146); the browser's own controls
# open a new one when the visitor wants it.
_NEW_WINDOW_RE = re.compile(r"""\s+target\s*=\s*(["']?)_blank\1""", re.I)


def same_window(html):
    return _NEW_WINDOW_RE.sub("", html)


def size_front_art(html):
    html = html.replace(_FRONT_ART_SHRUNK, FRONT_ART + ' class="resizeImage"')
    return html.replace(_FRONT_ART, FRONT_ART)


_INSTALL_LINE_RE = re.compile(
    r"<p>\s*You need to download and install the\s+<a\s[^>]*>\s*client-software\s*</a>"
    r"\s*,\s*in order to enter any of the galaxies listed below\s*</p>", re.I)
_LAUNCHER_LINE = (
    "<p>To enter a galaxy you need the launcher.</p>"
    "<p><a href=\"/download_client.php.html\" class=\"dl-btn\">Download the launcher</a></p>")


def say_launcher(html):
    """Replace the archived "download and install the client-software" line.

    The Download panel on archived pages still describes the 2015 installer.
    The hand-written pages carry the launcher wording in their overrides; this
    gives every archived page the same text and button.
    """
    return _INSTALL_LINE_RE.sub(lambda m: _LAUNCHER_LINE, html)


PATCHES = [
    ("remove the Live Chat tab", remove_live_chat),
    ("point the Forum tab at the Facebook group", repoint_forum_tab),
    ("hide the dead account login", remove_account_box),
    ("replace the archived galaxy list", replace_galaxy_list),
    ("say launcher in the Download panel", say_launcher),
    ("remove the Firewall sub-tab", remove_firewall_subtab),
    ("hide the Tools sub-tab", remove_tools_subtab),
    ("remove the ToDo List sub-tab", remove_todo_subtab),
    ("remove links to retired ToDo pages", remove_retired_links),
    ("remove the Wallpapers sub-tab", remove_wallpapers_subtab),
    ("point contact links at GitHub", redirect_contact_links),
    ("localise absolute self-links", localise_self_links),
    ("strip DokuWiki indexer beacons", strip_indexer_beacons),
    ("modernise smileys", modernise_smileys),
    ("point support e-mail at GitHub", redirect_support_email),
    ("remove the social bookmark bar", remove_social_bar),
    ("remove the wiki's engine buttons", remove_wiki_buttons),
    ("play the Game Preview without Flash", replace_flash_preview),
    ("declare the page's language", declare_language),
    ("start the Game Preview only on request", video_on_request),
    ("describe the silent trailer", describe_preview),
    ("mark the main column as the main landmark", mark_main),
    ("give every image a text alternative", describe_images),
    ("say what each wiki picture shows", name_wiki_images),
    ("name every link that is only a picture", name_image_links),
    ("show the animated banner still", still_banner),
    ("drop the wiki's empty contents links", drop_empty_toc_links),
    ("mark the wiki's Italian text as Italian", mark_italian),
    ("say a link leads to an Italian page", mark_italian_links),
    ("give the score tables column headings", label_score_tables),
    ("mark the galaxy history grid as layout", mark_galaxy_grid),
    ("replace the wiki's back-to-top button with a link", plain_back_to_top),
    ("serve the front page's art at the size drawn", size_front_art),
    ("fit the page to the screen", fit_the_screen),
    ("link the accessibility stylesheet", link_access_css),
    ("render wiki headings left as text", render_raw_headings),
    ("link the glossary from the manual", link_glossary),
    ("open links in the same window", same_window),
    ("link the banner home", link_banner_home),
    ("tell screen readers the current tab", mark_current_tab),
    ("type the menu in words, capitalised by the stylesheet", menu_case),
    ("load outside pictures over https", secure_outside_images),
    ("point the feed link at this site", local_feed_link),
    ("mark the current page tab with a class", unique_active_ids),
    ("declare the archive pages UTF-8", declare_utf8),
    ("give archive news dates a machine-readable form", machine_news_dates),
    ("name the wiki's data tables and mark its link boxes as layout", label_wiki_tables),
]


def apply_all(html):
    """Run every patch. Returns (html, set of descriptions that changed it)."""
    hit = set()
    for name, fn in PATCHES:
        new = fn(html)
        if new != html:
            hit.add(name)
            html = new
    return html, hit
