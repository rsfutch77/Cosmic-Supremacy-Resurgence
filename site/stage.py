#!/usr/bin/env python3
"""Stage part of the cosmicsupremacy.com mirror for static hosting.

The mirror stores pages under filenames that encode the original query string
(`game_news@sid=abc.php.html`), but the archived markup links to the original
URLs (`/game_news.php?sid=abc`). A static host strips the query and looks for a
file literally named `game_news.php`, which does not exist, so every link 404s.

This copies a chosen set of pages plus the assets they need, then rewrites the
links in the staged copies to point at the staged filenames. The mirror on disk
is never modified.

    python stage.py                  # home page only; everything else 404s
    python stage.py --set core       # + the session-free top-level pages
    python stage.py --set full       # + the wiki, including the manual
    python stage.py --list --set full    # show what a set contains, copy nothing

Re-running wipes and rebuilds public/, so it is always reproducible.
"""

import argparse
import datetime
import hashlib
import html as htmllib
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))          # <repo>/site
REPO = os.path.dirname(HERE)
# The 1 GB archive and its downloader stay out of git; only this directory is
# tracked, because public/ is entirely derived from the two of them.
WAYBACK = os.path.join(REPO, "tools", "wayback")
sys.path.insert(0, WAYBACK)
import wayback_grab as wg  # noqa: E402  (reuse the mirror's own path logic)
import patches            # noqa: E402  site-wide edits, see patches.py
import heads              # noqa: E402  each page's own title and description
import inventory          # noqa: E402  writes TODO-content.md
import news               # noqa: E402  the home page's news items

HOST = "cosmicsupremacy.com"
# Where the site is served now, for canonical links and the sitemap.
SITE = "https://cosmicresurgence.com/"
SRC = os.path.join(WAYBACK, "cosmicsupremacy_mirror", HOST)
# Captures of `cosmicsupremacy.com:80` sit in their own folder, and some pages
# exist only there.
SRC_80 = SRC + "_80"
DST = os.path.join(HERE, "public")
# Hand-written replacements for archived pages. Copied over the staged output,
# then rewritten and injected like everything else, so an edited page still
# gets working links and the attribution footer without remembering to add them.
OVERRIDES = os.path.join(HERE, "overrides")

# Attribute refs in the archived markup use single quotes about as often as double.
REF_RE = re.compile(
    r"""(?P<pre>(?:href|src)\s*=\s*)(?P<q>['"])(?P<url>[^'"]*)(?P=q)""", re.I)
CSS_URL_RE = re.compile(r"""url\(\s*['"]?([^'")]+)['"]?\s*\)""", re.I)

ASSET_EXT = {".css", ".js", ".png", ".jpg", ".jpeg", ".gif", ".ico",
             ".mp4", ".svg", ".ttf", ".woff", ".woff2", ".swf",
             ".psd"}   # the logos page offers the logo's Photoshop source
PAGE_EXT = {".html", ".htm"}

# DokuWiki serves its CSS and JS through PHP endpoints (css.php, js.php) and its
# feeds through feed.php. They are assets in everything but file extension; the
# wiki renders completely unstyled without them.
ASSET_PHP_STEMS = {"css", "js", "feed", "rssfeed"}


def is_asset(rel):
    ext = os.path.splitext(rel)[1].lower()
    if ext in ASSET_EXT:
        return True
    if ext == ".php":
        stem = os.path.basename(rel).split("@")[0].split(".")[0].lower()
        return stem in ASSET_PHP_STEMS
    return False

# Held back deliberately: the forum carries real users' posts, names and
# avatars. Nothing under these prefixes is staged, so they always 404.
EXCLUDE_PREFIXES = ("forum/", "wiki/_export/",
                    "wiki/howto")    # editing the wiki, which is gone with the forum

# The crawler turned fragments of the wiki's JavaScript into URLs and then
# archived 404 pages under those names. They are not pages, they are parser
# debris, and publishing them puts nonsense in the site tree.
JUNK_PATH_RE = re.compile(
    r"[+'()\[\]]|;|this\.|\.get\(|indexOf|className|DOKU_BASE|XMLHTTP"
    r"|domLib|ajax_qsearch|=file", re.I)

# DokuWiki's page for a topic nobody wrote, archived under the topic's name.
# Served with a 200 it is a soft 404, so it is not staged and its links unlink.
STUB_MARKER = 'id="this-topic-does-not-exist-yet"'
STUBS = set()

# Backlink and index views and image viewers are served but left out of the
# sitemap. firebase.json sends noindex for the same patterns.
UNINDEXED_RE = re.compile(r"@do=|^wiki/_detail/")

# Whole pages that are deliberately not republished. Nav entries for some are
# stripped by patches.py, other links show as plain text, and firebase.json
# must not rewrite anything to them.
EXCLUDE_PAGES = {
    "chat.php.html",             # live chat needs a server nobody is running
    "download_firewall.php.html",  # firewall rules for a server that is gone
    "wiki/tools.html",           # hidden until the tools are worth shipping
    "wiki/wallpapers.html",      # only thumbnails survived; nothing to show
    "wiki/dev.html",             # retired; captured to the CSV at the repo root
    "wiki/guides/todo-guide.html",  # ditto; it only described wiki/dev.html
    "wiki/bg.html",              # its one picture was a 404 on the original too
    "register.php.html",         # account forms for a server that is gone
    "forgotpw.php.html",
    # Old galaxies whose score graph was never archived.
    "galaxyscores@galid=44.php.html",
    "galaxyscores@galid=409.php.html",
    "galaxyscores@galid=410.php.html",
    "galaxyscores@galid=415.php.html",
    "galaxyscores@galid=417.php.html",
    "galaxyscores@galid=497.php.html",
    "galaxyscores@galid=500.php.html",
    "galaxyscores@galid=515.php.html",
}

# No robots meta is injected: the site is indexable. The archived pages carry
# DokuWiki's own `index,follow` tags, which are stripped anyway so that what a
# crawler sees comes from firebase.json and robots.txt alone.

# Injected into staged pages only; the mirror on disk is never modified. The
# archived markup is someone else's work, so every served page says so and says
# how to reach whoever is hosting it, and links the terms page's privacy section.
NOTICE = """
<div style="max-width:990px;margin:0 auto;padding:14px 18px;
     font:11px Verdana,Arial,sans-serif;color:#7a94ad;line-height:1.6;
     background:#001019;border-top:1px solid rgba(255,255,255,0.12);">
  Cosmic Supremacy and the original contents of this site are the work and
  property of their original creator. This is an unofficial preservation of a
  site that went offline, rebuilt from public web archives so the work is not
  lost. No ownership is claimed and nothing here is sold.{captured}
  The revival's own code is free to reuse under the
  <a href="https://github.com/rsfutch77/Cosmic-Supremacy-Resurgence/blob/main/LICENSE"
  style="color:#a9c6e0;text-decoration:underline;">MIT License</a>; the original
  text and art are not ours to license.
  If you are the original owner and would like this taken down or handed over,
  contact us in the <a href="https://www.facebook.com/groups/145339627564"
  style="color:#a9c6e0;text-decoration:underline;">Facebook group</a>.
  <br><a href="/"
  style="color:#a9c6e0;text-decoration:underline;">Home</a> &middot;
  <a href="/search.html"
  style="color:#a9c6e0;text-decoration:underline;">Search</a> &middot;
  <a href="/support_terms.php.html#privacy"
  style="color:#a9c6e0;text-decoration:underline;">Privacy</a> &middot;
  <a href="/site_map.html"
  style="color:#a9c6e0;text-decoration:underline;">Site map</a>
</div>
"""


# --------------------------------------------------------------------------
# Choosing what to publish
# --------------------------------------------------------------------------

def canonical_pages():
    """Top-level pages with no query string encoded in their filename.

    An `@` in the name means the capture carried a query string, which on this
    site is almost always a session id, making it a duplicate of the clean page.
    """
    return [fn for fn in sorted(os.listdir(SRC))
            if fn.endswith(".php.html") and "@" not in fn
            and fn not in EXCLUDE_PAGES]


def mirror_file(rel):
    """The mirror's copy of `rel`, or None.

    A page captured only with a session id stands in for its clean name.
    """
    for root in (SRC, SRC_80):
        path = os.path.join(root, rel.replace("/", os.sep))
        if os.path.isfile(path):
            return path
    return sid_captures().get(rel)


_SID_INDEX = None


def without_sid(name):
    """`name` with the `sid` dropped from its query, or None if it has none."""
    stem, at, rest = name.partition("@")
    if not at or not rest.endswith(".php.html"):
        return None
    params = rest[:-len(".php.html")].split("&")
    kept = [p for p in params if not p.lower().startswith("sid=")]
    if len(kept) == len(params):
        return None
    return stem + ("@" + "&".join(kept) if kept else "") + ".php.html"


def sid_captures():
    """Clean top-level page name to a session-id capture of it, first by name."""
    global _SID_INDEX
    if _SID_INDEX is None:
        _SID_INDEX = {}
        for root in (SRC, SRC_80):
            if not os.path.isdir(root):
                continue
            for fn in sorted(os.listdir(root)):
                clean = without_sid(fn)
                if clean and clean not in _SID_INDEX:
                    _SID_INDEX[clean] = os.path.join(root, fn)
    return _SID_INDEX


_MEDIA_INDEX = None


def media_variants(rel):
    """Every capture of a wiki media file, whatever size it was fetched at.

    DokuWiki resizes on a query (`?w=400&h=236`) and the archive often holds a
    file at one size only. The full-size capture comes first.
    """
    global _MEDIA_INDEX
    if _MEDIA_INDEX is None:
        _MEDIA_INDEX = {}
        for root in (SRC, SRC_80):
            for dirpath, _dirs, files in os.walk(os.path.join(root, "wiki", "_media")):
                folder = os.path.relpath(dirpath, root).replace(os.sep, "/")
                for fn in files:
                    # `pirate@w=&h=&cache=cache.svg.png` is `pirate.svg.png`
                    name, _at, query = fn.partition("@")
                    key = folder + "/" + name + (query[query.find("."):] if "." in query else "")
                    variant = folder + "/" + fn
                    if variant not in _MEDIA_INDEX.setdefault(key, []):
                        _MEDIA_INDEX[key].append(variant)
        for found in _MEDIA_INDEX.values():
            found.sort(key=lambda f: (0 if "@" not in f else 1 if "@w=&h=" in f else 2, f))
    return _MEDIA_INDEX.get(rel, [])


def wiki_pages():
    out = set()
    for root in (SRC, SRC_80):
        wroot = os.path.join(root, "wiki")
        if not os.path.isdir(wroot):
            continue
        for dirpath, _dirs, files in os.walk(wroot):
            for fn in files:
                if not fn.endswith(".html") or "@" in fn:
                    continue
                rel = os.path.relpath(os.path.join(dirpath, fn), root)
                out.add(rel.replace(os.sep, "/"))
    return sorted(out)


def build_set(name):
    pages = ["index.html"]
    if name in ("core", "full"):
        pages += canonical_pages()
    if name == "full":
        pages += wiki_pages()
    seen, uniq = set(), []
    for p in pages:
        if (p not in seen and not p.startswith(EXCLUDE_PREFIXES)
                and p not in EXCLUDE_PAGES
                and not JUNK_PATH_RE.search(p)):
            seen.add(p)
            uniq.append(p)
    return uniq


# --------------------------------------------------------------------------
# Resolving a markup reference to a staged file
# --------------------------------------------------------------------------

def local_for(url_path, query, as_html):
    """Ask the mirror's own naming function what it called this URL.

    Reversing the mangled filenames is ambiguous because the query string can
    contain dots and long ones were hashed, so map forward instead.
    """
    url = urllib.parse.urlunsplit(("http", HOST, url_path, query, ""))
    rel = wg.local_path_for(url, "text/html" if as_html else "", True)
    prefix = HOST + "/"
    return rel[len(prefix):] if rel.startswith(prefix) else rel


SELECTING_PARAMS = {"page", "galid"}


def candidates(ref, base_dir):
    """Mirror-relative paths this reference could mean, best guess first.

    Session ids make one page look like hundreds of URLs, so a link carrying a
    sid that was never captured should still find the clean copy of the page.
    """
    if re.match(r"^(mailto:|javascript:|data:|#)", ref, re.I):
        return []
    ref = ref.replace("&amp;", "&")  # the mirror's rewriter never decoded these
    if ref.startswith("//"):
        ref = "http:" + ref
    split = urllib.parse.urlsplit(ref)
    if split.scheme or split.netloc:
        # An absolute link back to the site's own host is still a local page.
        # The archive is full of these and left alone they point at the dead
        # original domain, which looks like a working link and is not.
        host = split.netloc.lower().split("@")[-1].split(":")[0]
        if host not in (HOST, "www." + HOST):
            return []
    path, query = split.path, split.query
    if not path and not query:
        return []

    if path.startswith("/"):
        rel = path.lstrip("/")
    else:
        rel = posixpath.normpath(posixpath.join(base_dir, path)) if base_dir else path
        if rel.startswith(".."):
            return []
    rel = rel.lstrip("/")

    if rel.endswith("lib/exe/fetch.php") and query:
        media = urllib.parse.parse_qs(query).get("media", [""])[0]
        if media.startswith(("http://", "https://")):
            mp = urllib.parse.urlsplit(media)
            mhost = mp.netloc.lower().split(":")[0]
            if mhost in (HOST, "www." + HOST):
                return candidates(mp.path, "")
        return []

    # The mirror's rewriter already turned some links into its own filenames,
    # `screenshots@sid=abc.php.html`, so the query is read back out of the name.
    folder, name = posixpath.split(rel)
    if "@" in name and not query:
        stem, _at, rest = name.partition("@")
        rest = rest[:-5] if rest.endswith(".html") else rest
        ext = ".php" if rest.endswith(".php") else ""
        decoded = "/" + posixpath.join(folder, stem + ext)
        out = [rel] + [c for c in candidates(decoded + "?" + rest[:len(rest) - len(ext)], "")
                       if c != rel]
        return out

    queries = [query]
    if query:
        kept = [kv for kv in urllib.parse.parse_qsl(query, keep_blank_values=True)
                if kv[0].lower() != "sid"]
        without_sid = urllib.parse.urlencode(kept)
        if without_sid != query:
            queries.append(without_sid)
        # `?page=2` or `?galid=5` names different content, so the bare page
        # does not stand in for it.
        if "" not in queries and not {k.lower() for k, _v in kept} & SELECTING_PARAMS:
            queries.append("")

    out = []
    for q in queries:
        for as_html in (True, False):
            cand = local_for("/" + rel, q, as_html)
            if cand not in out:
                out.append(cand)

    if rel.startswith("wiki/_media/"):
        for cand in media_variants(rel):
            if cand not in out:
                out.append(cand)

    # A DokuWiki image viewer only frames the image, so the image stands in for
    # a viewer that was never captured.
    if rel.startswith("wiki/_detail/"):
        for cand in candidates("/wiki/_media/" + rel[len("wiki/_detail/"):], ""):
            if cand not in out:
                out.append(cand)
    return out


NEVER_ARCHIVED = inventory.never_archived()

_IMG_RE = re.compile(
    '<img[^>]*?src\\s*=\\s*(?:"(?P<dq>[^"]*)"|\'(?P<sq>[^\']*)\')[^>]*>',
    re.I)


def mark_missing_images(html, page_rel, staged):
    """Replace images the archive never captured with a visible TODO marker.

    A broken-image icon says nothing about what is missing. This names the file
    so a replacement can be found, and makes the gaps countable while browsing.
    """
    base = posixpath.dirname(page_rel)
    found = []

    def sub(m):
        src = m.group("dq")
        if src is None:
            src = m.group("sq")
        for cand in candidates(src, base):
            if cand in staged:
                return m.group(0)
        if not candidates(src, base):      # external image, not ours to judge
            return m.group(0)
        found.append(src)
        if inventory.image_key(src) in NEVER_ARCHIVED:
            return ('<span style="display:inline-block;padding:4px 8px;'
                    'border:1px dashed #888;color:#666;font:11px Verdana,sans-serif;'
                    'background:#f4f4f4;">image not archived</span>')
        # The comment opener is split from the "[ ]" so a TODO scanner finds the
        # marker in the staged pages, where it is a task, and not here.
        return (
            '<!--' ' [ ] TODO(image): not in the web archive, needs a replacement: '
            + src.replace("--", "- -") + ' -->'
            '<span style="display:inline-block;padding:4px 8px;border:1px dashed #b00;'
            'color:#b00;font:11px Verdana,sans-serif;background:#fff5f5;">'
            '[ ] missing image</span>'
        )

    return _IMG_RE.sub(sub, html), found


# Pictures players hosted on other sites (photobucket, imgur). Loading one hands
# the visitor's address to that host, so a copy the mirror holds is served from
# here under OUTSIDE_DIR and any other picture is replaced by its alt text.
OUTSIDE_DIR = "outside"
OWN_HOSTS = {HOST, "www." + HOST, "cosmicresurgence.com", "www.cosmicresurgence.com"}
_OUTSIDE_IMG_RE = re.compile(
    r"""<img\b[^>]*?\ssrc\s*=\s*(["'])((?:https?:)?//[^"']+)\1[^>]*>""", re.I)
_ALT_TEXT_RE = re.compile(r"""\salt\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)


def outside_copy(url):
    """(staged path, mirror path) of the mirror's copy of an outside picture, or None."""
    url = htmllib.unescape(url)
    if url.startswith("//"):
        url = "https:" + url
    rel = wg.local_path_for(url, "", True)
    path = os.path.join(os.path.dirname(SRC), rel.replace("/", os.sep))
    return (OUTSIDE_DIR + "/" + rel, path) if os.path.isfile(path) else None


def drop_outside_images(html):
    """Serve outside pictures from the mirror or drop them.

    Returns the page, {staged path: mirror path} to copy, and the dropped srcs.
    """
    copies, dropped = {}, []

    def sub(m):
        src = m.group(2)
        host = urllib.parse.urlsplit(htmllib.unescape(src)).netloc.lower().split(":")[0]
        if host in OWN_HOSTS:
            return m.group(0)
        found = outside_copy(src)
        if found:
            copies[found[0]] = found[1]
            return m.group(0).replace(src, "/" + urllib.parse.quote(found[0]), 1)
        dropped.append(src)
        alt = _ALT_TEXT_RE.search(m.group(0))
        return (alt.group(1) if alt.group(1) is not None else alt.group(2)) if alt else ""

    return _OUTSIDE_IMG_RE.sub(sub, html), copies, dropped


# Later galaxy score pages drew a chart with Google's chart loader
# (www.google.com/jsapi), fed by charts/get_scores.php, which the archive never
# captured. The loader, the chart script, the jQuery UI it ran on, its styles,
# its onload call and its empty tabs all go; the final scores table stays.
_JSAPI_RE = re.compile(
    r"""[ \t]*<script\b[^>]*\bsrc\s*=\s*["'][^"']*//www\.google\.com/jsapi[^"']*["'][^>]*>\s*</script\s*>\n?""",
    re.I)
_CHART_SCRIPT_RE = re.compile(r"[ \t]*<script\b[^>]*>(?:(?!</script).)*?google\.load\(.*?</script\s*>\n?",
                              re.I | re.S)
_CHART_ASSET_RE = re.compile(
    r"""[ \t]*<(?:script|link)\b[^>]*\b(?:src|href)\s*=\s*["'][^"']*(?:jquery-ui-1\.10\.2/|css/chartelements\.css)[^"']*["'][^>]*>(?:\s*</script\s*>)?\n?""",
    re.I)
_CHART_ONLOAD_RE = re.compile(r"""(<body\b[^>]*?)\s+onload\s*=\s*(["'])\s*load_galaxy\(\d+\);?\s*\2""", re.I)
_CHART_BOX_RE = re.compile(r"<div id=['\"]container['\"]\s*>", re.I)
_DIV_TAG_RE = re.compile(r"<(/?)div\b[^>]*>", re.I)


def drop_score_chart(html):
    """Remove the jsapi score chart and everything that only serves it."""
    if not _JSAPI_RE.search(html):
        return html
    html = _JSAPI_RE.sub("", html)
    html = _CHART_SCRIPT_RE.sub("", html)
    html = _CHART_ASSET_RE.sub("", html)
    html = _CHART_ONLOAD_RE.sub(r"\1", html)
    m = _CHART_BOX_RE.search(html)
    if m and "select_empire" in html[m.end():m.end() + 400]:
        depth = 0
        for d in _DIV_TAG_RE.finditer(html, m.start()):
            depth += -1 if d.group(1) else 1
            if depth == 0:
                html = html[:m.start()] + html[d.end():]
                break
    return html


def rewrite_links(text, page_rel, staged):
    """Point every reference that has a staged target at that target."""
    base_dir = posixpath.dirname(page_rel)
    count = 0

    def sub(match):
        nonlocal count
        url = match.group("url")
        # The link keeps its anchor, such as the footer's #privacy.
        frag = url[url.index("#"):] if "#" in url else ""
        for cand in candidates(url, base_dir):
            if cand in staged:
                count += 1
                q = match.group("q")
                return match.group("pre") + q + "/" + cand + frag + q
        return match.group(0)

    return REF_RE.sub(sub, text), count


# DokuWiki marks a link to a page nobody wrote with class wikilink2 and shows
# it in red. The page never existed, so the link loses its href and keeps the
# red text, which the wiki's own CSS still styles.
_RED_LINK_RE = re.compile(r"<a\b[^>]*\bwikilink2\b[^>]*>", re.I)
_HREF_ATTR_RE = re.compile(r"""\s+href\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
RED_LINK_ATTR = ' data-red-link="never written on the original wiki"'


def unlink_red_links(html, page_rel, staged):
    base = posixpath.dirname(page_rel)
    count = 0

    def sub(m):
        nonlocal count
        tag = m.group(0)
        href = _HREF_ATTR_RE.search(tag)
        if not href:
            return tag
        cands = candidates(href.group(1) or href.group(2) or "", base)
        if not cands or any(c in staged for c in cands):
            return tag
        count += 1
        return _HREF_ATTR_RE.sub("", tag, count=1)[:-1] + RED_LINK_ATTR + ">"

    return _RED_LINK_RE.sub(sub, html), count


# An internal link to anything not published keeps its text and loses the link.
# A pager button for a page that was never captured is dropped, and a pager
# with no buttons left goes with it.
_ANCHOR_RE = re.compile(r"<a\b([^>]*)>(.*?)</a\s*>", re.I | re.S)
_PAGER_BUTTON_RE = re.compile(
    r"^\s*(?:&laquo;|«)?\s*(?:\d+|next|prev|previous|first|last)?\s*(?:&raquo;|»)?\s*$",
    re.I)
_PAGER_RE = re.compile(r"<p\b[^>]*>\s*Pages \(\d+\):.*?</p>", re.I | re.S)


# The mirror's rewriter turned some links to the old host into paths that climb
# above the site's root: `../../../../cosmicsupremacy.com/forum/...`.
_CLIMB_TO_HOST_RE = re.compile(r"^(?:\.\./)+(?:www\.)?%s/" % re.escape(HOST), re.I)
# A wiki link to a picture another site held, which the archive never kept.
_LOST_PICTURE_RE = re.compile(r"lib/exe/fetch\.php\?[^\"']*\bmedia=https?%3A", re.I)


def unlink_dead_links(html, page_rel, staged):
    """Return the page and the target of each link it removed."""
    base = posixpath.dirname(page_rel)
    dead = []

    def sub(m):
        href = _HREF_ATTR_RE.search(m.group(1))
        if not href:
            return m.group(0)
        ref = _CLIMB_TO_HOST_RE.sub("/", href.group(1) or href.group(2) or "")
        if _LOST_PICTURE_RE.search(ref):
            dead.append("lost picture")
            return m.group(2)
        cands = candidates(ref, base)
        if not cands or any(c in staged for c in cands):
            return m.group(0)
        dead.append(next((c for c in cands if "sid=" not in c), cands[0]))
        inner = m.group(2)
        return "" if inner.strip() and _PAGER_BUTTON_RE.match(inner) else inner

    def pager(m):
        if not re.search(r"<a\b", m.group(0), re.I):
            return ""
        # The ellipsis led to the last page; without a link after it, it goes too.
        return re.sub(r"<b>\s*\.\.\.\s*</b>(?![\s\S]*<a\b)", "", m.group(0))

    return _PAGER_RE.sub(pager, _ANCHOR_RE.sub(sub, html)), dead


# Google Analytics 4. Empty serves no tag. The id is public: every page carries it.
GA_MEASUREMENT_ID = "G-K0M04EEN4W"     # the "Cosmic Resurgence" web stream

# Consent Mode: no ad storage anywhere, and in the EEA, UK and Switzerland no
# analytics cookies either, so those visitors send cookieless pings.
CONSENT_REGIONS = ["AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE",
                   "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT",
                   "RO", "SK", "SI", "ES", "SE", "IS", "LI", "NO", "GB", "CH"]
# Only these hosts load the tag, so local previews and test runs count nothing.
ANALYTICS_HOSTS = ["cosmicresurgence.com", "www.cosmicresurgence.com"]
# A page staged before the tag moved to its own file carries it inline.
ANALYTICS_MARKS = ("/scripts/analytics.js", "gtag('config'")
ANALYTICS_JS = "scripts/analytics.js"
ANALYTICS = """if ({hosts}.indexOf(location.hostname) !== -1) {{
  var ga = document.createElement('script');
  ga.async = true;
  ga.src = 'https://www.googletagmanager.com/gtag/js?id={id}';
  document.head.appendChild(ga);
  window.dataLayer = window.dataLayer || [];
  window.gtag = function () {{ dataLayer.push(arguments); }};
  gtag('consent', 'default', {{ad_storage: 'denied', ad_user_data: 'denied',
    ad_personalization: 'denied', analytics_storage: 'granted'}});
  gtag('consent', 'default', {{analytics_storage: 'denied', region: {regions}}});
  gtag('js', new Date());
  gtag('config', '{id}', {{cookie_flags: 'SameSite=Lax;Secure'}});
}}
"""


def analytics_js():
    """The tag's script, served from ANALYTICS_JS."""
    return ANALYTICS.format(id=GA_MEASUREMENT_ID, regions=json.dumps(CONSENT_REGIONS),
                            hosts=json.dumps(ANALYTICS_HOSTS))


def analytics(html):
    """Add the analytics tag before </head>. Idempotent; nothing without an id."""
    if not GA_MEASUREMENT_ID or any(mark in html for mark in ANALYTICS_MARKS):
        return html
    m = re.search(r"</head>", html, re.I)
    if not m:
        return html
    tag = '<script src="/%s"></script>\n' % ANALYTICS_JS
    return html[:m.start()] + tag + html[m.start():]


# The Content-Security-Policy allows no inline script, so a page's inline
# script is served from a file of its own, named by its text: the same block on
# many pages is one file.
INLINE_DIR = "scripts/inline"
# A `javascript:name()` link becomes `data-call`, which this script runs.
CALLS_JS = "scripts/calls.js"
CALLS = """document.addEventListener('click', function (e) {
  var a = e.target.closest ? e.target.closest('[data-call]') : null;
  if (!a) return;
  e.preventDefault();
  var f = window[a.getAttribute('data-call')];
  if (typeof f === 'function') f();
});
"""
_INLINE_SCRIPT_RE = re.compile(
    r"<script\b(?![^>]*\bsrc\s*=)([^>]*)>(.*?)</script\s*>", re.I | re.S)
_SCRIPT_TYPE_RE = re.compile(r"\btype\s*=\s*[\"']?([^\"'\s>]+)", re.I)
_BODY_ONLOAD_RE = re.compile(
    r"(<body\b[^>]*?)\s+onload\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", re.I)
_JS_HREF_RE = re.compile(
    r"""href\s*=\s*(["'])\s*javascript:\s*([A-Za-z_$][\w$]*)\s*\(\s*\)\s*;?\s*\1""",
    re.I)
# What `externalize_scripts` cannot move: any other handler or script URL.
_LEFT_INLINE_RE = re.compile(r"\son[a-z]+\s*=|javascript:", re.I)


def _before_body_end(html, tag):
    m = re.search(r"</body>", html, re.I)
    return html[:m.start()] + tag + html[m.start():] if m else html + tag


def externalize_scripts(html):
    """Move a page's inline script into files. Returns (page, {path: text}).

    Script blocks become `src` references, the body's `onload` a load listener
    in a file of its own, and `javascript:name()` links `data-call` links run
    by CALLS_JS. A block of another type, such as a template, is left alone.
    Idempotent: a second pass finds nothing to move.
    """
    files = {}

    def keep(text):
        path = "%s/%s.js" % (INLINE_DIR,
                             hashlib.sha256(text.encode("utf-8")).hexdigest()[:16])
        files[path] = text
        return "/" + path

    def block(m):
        attrs, body = m.group(1), m.group(2)
        kind = _SCRIPT_TYPE_RE.search(attrs)
        if not body.strip() or (kind and "javascript" not in kind.group(1).lower()):
            return m.group(0)
        return '<script%s src="%s"></script>' % (attrs, keep(body))

    html = _INLINE_SCRIPT_RE.sub(block, html)
    m = _BODY_ONLOAD_RE.search(html)
    if m:
        code = htmllib.unescape(m.group(2) if m.group(2) is not None else m.group(3))
        html = html[:m.start()] + m.group(1) + html[m.end():]
        src = keep("window.addEventListener('load', function () {\n  %s\n});\n"
                   % code.strip())
        html = _before_body_end(html, '<script src="%s"></script>\n' % src)
    html, calls = _JS_HREF_RE.subn(
        lambda m: 'href="#" data-call="%s"' % m.group(2), html)
    if calls and ('src="/%s"' % CALLS_JS) not in html:
        html = _before_body_end(html, '<script src="/%s"></script>\n' % CALLS_JS)
    if calls:
        files[CALLS_JS] = CALLS
    return html, files


def inline_left(html):
    """How many handlers or script URLs a page still carries inline."""
    return len(_LEFT_INLINE_RE.findall(html))


NOTICE_MARK = "property of their original creator"
_ANY_ROBOTS_RE = re.compile(r"\s*<meta[^>]+name=[\"']robots[\"'][^>]*>", re.I)

# An archived form (registration, password reset) posts to a server that no
# longer exists, and some ask for a password. Every field is disabled through a
# disabled fieldset, so nothing can be typed or sent, and a line says why.
FORM_MARK = "data-archived-form"
FORM_OPEN_RE = re.compile(r"(<form\b[^>]*>)", re.I)
FORM_CLOSE_RE = re.compile(r"(</form\s*>)", re.I)
FORM_NOTE = ("<p class='archived-form-note'><b>This form is from the original "
             "site and no longer works.</b> Its fields are disabled and nothing "
             "is sent anywhere.</p>")


def disable_forms(html):
    """Make every form inert. Idempotent through FORM_MARK."""
    if FORM_MARK in html or not FORM_OPEN_RE.search(html):
        return html
    html = FORM_OPEN_RE.sub(
        lambda m: (FORM_NOTE + m.group(1)[:-1] + " " + FORM_MARK
                   + "><fieldset disabled "
                   "style='border:0;margin:0;padding:0'>"), html)
    return FORM_CLOSE_RE.sub(lambda m: "</fieldset>" + m.group(1), html)


# A notice already on a page, from an override copied out of public/ or an
# earlier pass. It holds no other <div>.
_NOTICE_RE = re.compile(
    r"\n?<div style=\"max-width:990px;margin:0 auto;padding:14px 18px;.*?</div>\n?",
    re.S)
CAPTURED = (" This page is from the original site, as the Internet Archive "
            "captured it on {day}.")


def inject(html, captured=None):
    """Strip stale robots tags, make archived forms inert, and add the attribution
    before </body>, naming the day the archive captured the page when known.

    Must be idempotent. Overrides are made by copying a file out of public/,
    which already carries a notice, so a notice found on the page is replaced
    rather than stacked.

    Every robots tag is dropped, both the archived DokuWiki `index,follow` and
    the `noindex` this site used to inject. Nothing replaces them, so indexing
    is governed by firebase.json and robots.txt in one place.
    """
    html = _ANY_ROBOTS_RE.sub("", html)
    html = disable_forms(html)
    html = analytics(html)

    html = _NOTICE_RE.sub("", html)
    notice = NOTICE.replace("{captured}", CAPTURED.format(day=news.time_tag(captured))
                            if captured else "")
    m = re.search(r"</body>", html, re.I)
    return html[:m.start()] + notice + html[m.start():] if m else html + notice


_CAPTURES = None


def captured_on(rel):
    """The day the Internet Archive captured the mirror's copy of `rel`, or None."""
    global _CAPTURES
    if _CAPTURES is None:
        _CAPTURES = {}
        mirror = os.path.dirname(SRC)
        try:
            with open(os.path.join(mirror, "manifest.jsonl"), encoding="utf-8") as fh:
                for line in fh:
                    rec = json.loads(line)
                    if rec.get("path") and rec.get("timestamp"):
                        _CAPTURES[os.path.normcase(os.path.join(
                            mirror, rec["path"].replace("/", os.sep)))] = rec["timestamp"]
        except (OSError, ValueError):
            pass
    src = mirror_file(rel)
    ts = _CAPTURES.get(os.path.normcase(src)) if src else None
    if not ts or len(ts) < 8:
        return None
    return datetime.date(int(ts[:4]), int(ts[4:6]), int(ts[6:8]))


# An override says when it was last changed where it holds this marker: the day
# of the last commit to touch its file, else the file's own date.
UPDATED_MARK = "<!-- last updated -->"


def last_changed(path):
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cs", "--", path],
                             cwd=HERE, capture_output=True, text=True, timeout=30)
        if out.returncode == 0 and out.stdout.strip():
            return datetime.date.fromisoformat(out.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return datetime.date.fromtimestamp(os.path.getmtime(path))


def stamp_updated(text, path):
    """Fill the marker with the day `path` last changed."""
    if UPDATED_MARK not in text:
        return text
    return text.replace(UPDATED_MARK,
                        "Last updated %s." % news.time_tag(last_changed(path)))


_CANONICAL_RE = re.compile(r"<link\b[^>]*\brel=['\"]canonical['\"][^>]*>\s*", re.I)


# Wiki pages the archive holds at a second address, each a capture of the same
# page on another date. The second address names the first as canonical, so
# search engines and the sitemap know the page once.
WIKI_ALIASES = {
    "wiki/index.html": "wiki/start.html",
    "wiki/doku.php.html": "wiki/start.html",
    "wiki/faq/index.html": "wiki/faq.html",
    "wiki/getstarted/index.html": "wiki/getstarted.html",
    "wiki/guides/index.html": "wiki/guides.html",
    "wiki/manual/index.html": "wiki/manual.html",
    "wiki/manual/loyalty-corruption_.html": "wiki/manual/loyalty-corruption.html",
}


def canonical_url(rel, seed):
    """The address a page is known by. The seed is also served at /, and / wins."""
    if rel in ("index.html", seed):
        return SITE
    rel = WIKI_ALIASES.get(rel, rel)
    return SITE + urllib.parse.quote(rel, safe="/@=&;,+")


def canonical(html, rel, seed):
    """Name the page's own address, replacing any canonical link the archive
    carried, which points at the old domain. Idempotent."""
    html = _CANONICAL_RE.sub("", html)
    url = canonical_url(rel, seed).replace("&", "&amp;")
    m = re.search(r"</head>", html, re.I)
    if not m:
        return html
    return html[:m.start()] + '<link rel="canonical" href="%s" />\n' % url + html[m.start():]


def write_sitemap(path, pages, seed):
    """Every staged page once, by its canonical address."""
    urls = sorted({canonical_url(r, seed) for r in pages})
    with open(path, "w", encoding="utf-8") as fh:
        fh.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                 '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
        for u in urls:
            fh.write("  <url><loc>%s</loc></url>\n" % u.replace("&", "&amp;"))
        fh.write("</urlset>\n")
    return len(urls)


# The site map page is a second way to reach every page besides the menu
# (WCAG 2.4.5). The footer notice links it from every page.
SITE_MAP = "site_map.html"
SITE_MAP_GROUPS = [("The site", ""), ("The manual", "wiki/manual/"),
                   ("Wiki pages in Italian", "wiki/it/"), ("The wiki", "wiki/")]
_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.I | re.S)
_TITLE_DECOR_RE = re.compile(r"^Cosmic Supremacy Wiki\s*(&raquo;|»)\s*|\s*-\s*Cosmic Supremacy$")


# Archived pages the menu left unmarked sit under the section that links them
# (Opquast 157): galaxy history links the galaxies, getstarted the tutorial.
SECTION_FOR = [("tutorialgalaxy", "/wiki/getstarted.html"),
               (("galaxy", "premium", "voting"), "/community_halloffame.php.html")]


def mark_section(html, rel):
    if "id='menu'" not in html or re.search(r"\bid=['\"]active['\"]", html):
        return html
    for prefix, href in SECTION_FOR:
        if rel.startswith(prefix):
            return re.sub(r"(<li\b[^>]*?)(>\s*<a href=['\"]%s['\"])" % re.escape(href),
                          r"\1 id='active'\2", html, count=1)
    return html


# Every font stack ends in a generic family (Opquast 190), so a reader without
# the named fonts still gets the kind of type the site asked for.
GENERIC_FAMILIES = {"serif", "sans-serif", "monospace", "cursive", "fantasy",
                    "system-ui", "inherit", "initial", "unset"}
_FONT_STACK_RE = re.compile(r"(font-family\s*:\s*|font\s*:[^;}]*?)([^;}:]*,[^;}]*?)(\s*(?:!important)?\s*)(?=[;}])", re.I)
_STYLESHEET_RE = re.compile(r"(\.css|/css[^/]*\.php)$", re.I)


def end_font_stack(css):
    def fix(m):
        last = m.group(2).rsplit(",", 1)[-1].strip().strip("'\"").lower()
        if last in GENERIC_FAMILIES:
            return m.group(0)
        return m.group(1) + m.group(2).rstrip() + ", sans-serif" + m.group(3)
    return _FONT_STACK_RE.sub(fix, css)


def end_font_stacks(copied):
    changed = 0
    for rel in copied:
        if not _STYLESHEET_RE.search(rel):
            continue
        full = os.path.join(DST, rel.replace("/", os.sep))
        with open(full, encoding="utf-8", errors="replace") as fh:
            css = fh.read()
        new = end_font_stack(css)
        if new != css:
            with open(full, "w", encoding="utf-8") as fh:
                fh.write(new)
            changed += 1
    return changed


def page_title(rel):
    with open(os.path.join(DST, rel.replace("/", os.sep)), encoding="utf-8", errors="replace") as fh:
        m = _TITLE_RE.search(fh.read())
    title = " ".join(m.group(1).split()) if m else rel
    return _TITLE_DECOR_RE.sub("", title) or rel


def site_pages(pages, seed):
    """Each staged page once, as (title, href, site map group)."""
    paths = {}
    for r in pages:
        url = canonical_url(r, seed)
        paths.setdefault(url, url[len(SITE):] or "")
    out = []
    for rel in sorted(set(paths.values())):
        name = next(n for n, prefix in SITE_MAP_GROUPS if rel.startswith(prefix)
                    and (prefix or "/" not in rel))
        title = "Home" if rel == "" else page_title(urllib.parse.unquote(rel))
        out.append((title, "/" + rel, name))
    return out


def write_frame(path, title, description, heading, body, head=""):
    """A page in the 404 page's frame, with the notice."""
    with open(os.path.join(HERE, "404.html"), encoding="utf-8") as fh:
        style = re.search(r"<style>.*?</style>", fh.read(), re.S).group(0)
    page = ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8" />\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1" />\n'
            '<title>%s - Cosmic Supremacy</title>\n'
            '<link rel="shortcut icon" href="/pageimages/favicon.ico" />\n'
            '<meta name="description" content="%s" />\n%s\n%s'
            '</head>\n<body>\n<div class="page" role="main">\n%s\n'
            '<div class="card">\n<h1>%s</h1>\n%s\n</div>\n</div>\n</body>\n</html>\n'
            % (title, description, style, head, HOME_HEADER + "\n" + SITE_MENU, heading, FRAME_BODY))
    # The body goes in after inject, which would disable a live form as archived.
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(inject(page).replace(FRAME_BODY, body))


FRAME_BODY = "<!-- frame body -->"


# The banner leads home (Opquast 155).
HOME_HEADER = '<a class="header" href="/"><span class="sr">Cosmic Supremacy home page</span></a>'

# The archive's menu, under the banner of the 404 page and its frame (Opquast 225).
SITE_MENU = ('<nav class="menu" aria-label="Site menu"><ul><li><a href="/game_news.php.html">The game</a></li><li><a href="/download_client.php.html">Download</a></li><li><a href="/screenshots.php.html">Screenshots</a></li><li><a href="/community_halloffame.php.html">Community</a></li><li><a href="/wiki/getstarted.html">Support</a></li><li><a href="/wiki/manual.html">Wiki / manual</a></li><li><a href="https://www.facebook.com/groups/145339627564">Facebook</a></li></ul></nav>')


def write_site_map(path, pages, seed):
    """Every staged page once, by title, grouped as the site is."""
    groups = {name: [] for name, _ in SITE_MAP_GROUPS}
    for title, href, name in site_pages(pages, seed):
        groups[name].append((title, href))
    body = ['<p><a href="/">Back to the home page</a> &middot; <a href="/search.html">Search the site</a></p>']
    for name, _ in SITE_MAP_GROUPS:
        if groups[name]:
            body.append('<h2>%s</h2>\n<ul>' % name)
            body += ['  <li><a href="%s"%s>%s</a></li>'
                     % (href.replace("&", "&amp;"),
                        ' hreflang="it"' if href.startswith("/wiki/it/") else "", t)
                     for t, href in sorted(groups[name], key=lambda x: x[0].lower())]
            body.append("</ul>")
    write_frame(path, "Site map", "Every page of the Cosmic Supremacy site, its manual "
                "and its archive, by section.", "Site map", "\n".join(body),
                '<style>h2 { font-size: 16px; color: #fff; margin: 22px 0 8px; } '
                'li { line-height: 24px; } a { text-decoration: underline; }</style>\n')
    return sum(len(v) for v in groups.values())


# Site search (Opquast 168 to 170): the browser searches a text index of every
# page; results have their own address and keep the box filled in.
SEARCH = "search.html"
SEARCH_INDEX = "search_index.json"
SEARCH_TEXT_LIMIT = 6000  # characters of text kept per page
_NOTICE_START = NOTICE.strip().split("\n")[0]
_UNSEARCHED_RE = re.compile(
    r"<(script|style|noscript|head)\b.*?</\1>|<ul id=['\"](?:menu|tab)['\"].*?</ul>"
    r"|<div class=\"breadcrumbs\">.*?</div>|<div class=\"plugin_translation\">.*?</ul></div>"
    r"|<div class=\"toc\">.*?(?=<h1\b)|<a class=['\"](?:home-link|header)['\"].*?</a>", re.I | re.S)
_TAG_RE = re.compile(r"<[^>]+>")
# The wiki's own page column, or else the main landmark.
_WIKI_PAGE_RE = re.compile(r"<div class=\"page\"")
_MAIN_START_RE = re.compile(r"<[a-z]+\b[^>]*\brole=['\"]main['\"]", re.I)
# A manual page opens with a section of links to its neighbours ("Map Window
# Links"); the search skips it, and the page's own first heading names it.
_LINKS_SECTION_RE = re.compile(r"<h1\b[^>]*>(?:(?!</h1>).)*?\sLinks(?:</a>)?</h1>.*?(?=<h1\b|$)", re.I | re.S)
_H1_RE = re.compile(r"<h1\b[^>]*>(.*?)</h1>", re.I | re.S)


def plain(html):
    return " ".join(htmllib.unescape(_TAG_RE.sub(" ", html)).split())


def page_text(rel):
    """The page's own heading and the text of its main column."""
    with open(os.path.join(DST, rel.replace("/", os.sep)), encoding="utf-8", errors="replace") as fh:
        html = fh.read()
    html = html.split(_NOTICE_START)[0]
    main = _WIKI_PAGE_RE.search(html) or _MAIN_START_RE.search(html)
    if main:
        html = html[main.start():]
    html = _LINKS_SECTION_RE.sub(" ", _UNSEARCHED_RE.sub(" ", html))
    h1 = _H1_RE.search(html)
    return (plain(h1.group(1)) if h1 else ""), plain(html)[:SEARCH_TEXT_LIMIT]


def write_search(dst, pages, seed):
    entries = []
    for title, href, name in site_pages(pages, seed):
        rel = urllib.parse.unquote(href[1:]) or "index.html"
        heading, text = page_text(rel)
        entries.append([href, title, name, text, heading])
    seen = {}
    for e in entries:
        seen[e[4]] = seen.get(e[4], 0) + 1
    index = []
    for href, title, name, text, heading in entries:
        # A wiki page's title is its address ("manual:ship-commands", "faq"); its
        # heading reads better, with its own name added where guide pages share one.
        if ":" in title or (" " not in title and title == title.lower()):
            own = title.split(":")[-1].replace("-", " ").capitalize()
            title = (own if not heading else heading if seen[heading] == 1
                     else "%s (%s)" % (heading, own.lower()))
        index.append([href, title, name, text])
    with open(os.path.join(dst, SEARCH_INDEX), "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, separators=(",", ":"))
    body = ('<form action="/search.html" method="get" role="search">\n'
            '<label for="q">Words to find</label>\n'
            '<input type="search" id="q" name="q" />\n'
            '<button type="submit">Search</button>\n</form>\n'
            '<p id="status" role="status"></p>\n<ol id="results"></ol>\n'
            '<noscript><p>Search needs JavaScript. The <a href="/site_map.html">site map</a> '
            'lists every page.</p></noscript>\n'
            '<p class="more">Every page is also listed by section on the '
            '<a href="/site_map.html">site map</a>.</p>\n'
            '<script src="/scripts/search.js"></script>')
    write_frame(os.path.join(dst, SEARCH), "Search", "Search every page of the Cosmic "
                "Supremacy site, its manual and its archive.", "Search the site", body,
                '<style>form { margin: 18px 0; } input { font: inherit; padding: 4px 6px; width: 60%; } '
                'button { font: inherit; padding: 4px 12px; } label { display: block; margin-bottom: 6px; } '
                '#results li { margin: 0 0 14px; } #results a { text-decoration: underline; font-size: 14px; } '
                '.section { color: #8a9fb8; font-size: 11px; margin-left: 6px; } '
                '.snippet { margin: 2px 0 0; } mark { background: #4a3a10; color: #fff; } '
                '.more { margin-top: 22px; }</style>\n')
    return len(index)


# --------------------------------------------------------------------------
# Copying
# --------------------------------------------------------------------------

def copy(rel, copied, missing):
    if rel.startswith(EXCLUDE_PREFIXES) or JUNK_PATH_RE.search(rel):
        return False
    src = mirror_file(rel)
    if src is None:
        missing.add(rel)
        return False
    if rel in copied:
        return True
    if rel in STUBS or is_stub(rel, src):
        STUBS.add(rel)
        return False
    dst = os.path.join(DST, rel.replace("/", os.sep))
    os.makedirs(os.path.dirname(dst) or DST, exist_ok=True)
    shutil.copy2(src, dst)
    copied[rel] = os.path.getsize(src)
    return True


def is_page(rel):
    return os.path.splitext(rel)[1].lower() in PAGE_EXT


def is_stub(rel, src):
    if not (rel.startswith("wiki/") and is_page(rel)):
        return False
    with open(src, "r", encoding="utf-8", errors="replace") as fh:
        return STUB_MARKER in fh.read()


FOLLOW_PREFIXES = ("wiki/", "community_", "game_news@", "galaxy@", "galaxyscores@")


def follow_links(rel, copied, missing):
    """Stage the archived pages a staged page links to that its set left out.

    These are captures named after their query string, mostly DokuWiki image
    viewers and backlink lists. A session-id capture is a duplicate of the clean
    page, so a link is only followed to a capture without one, and only into
    the wiki, the community pages, and the galaxy and score pages they list.
    """
    with open(os.path.join(DST, rel.replace("/", os.sep)),
              "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    found = []
    for match in REF_RE.finditer(text):
        if not match.group("pre").lower().startswith("href"):
            continue
        for cand in candidates(match.group("url"), posixpath.dirname(rel)):
            if cand in copied:
                break
            if (is_page(cand) and cand.startswith(FOLLOW_PREFIXES) and "sid=" not in cand
                    and not cand.startswith(inventory.INTENTIONAL)
                    and cand not in EXCLUDE_PAGES and mirror_file(cand)
                    and copy(cand, copied, missing)):
                found.append(cand)
                break
    return found


def collect_assets(text, base_dir, copied, missing, css_queue):
    for match in REF_RE.finditer(text):
        for cand in candidates(match.group("url"), base_dir):
            if cand in copied:
                break
            if is_asset(cand):
                if copy(cand, copied, missing) and cand.endswith(".css"):
                    css_queue.append(cand)
                break


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", dest="setname", default="home",
                    choices=["home", "core", "full"])
    ap.add_argument("--seed", default="game_news.php.html",
                    help="page served at / (default: the archived home page)")
    ap.add_argument("--list", action="store_true", help="show the set and exit")
    args = ap.parse_args()

    if not os.path.isdir(SRC):
        sys.exit("mirror not found at " + SRC)

    pages = build_set(args.setname)
    if args.seed not in pages:
        pages.insert(0, args.seed)

    if args.list:
        print("set '%s' -> %d pages" % (args.setname, len(pages)))
        for p in pages:
            print("   ", p)
        return

    seed_src = os.path.join(SRC, args.seed.replace("/", os.sep))
    if not os.path.isfile(seed_src):
        sys.exit("seed page not found: " + seed_src)

    # Empty public/ rather than deleting it. On Windows an editor, indexer or
    # dev server frequently holds a handle on the directory itself, which makes
    # rmtree fail even though every file inside is removable.
    if os.path.isdir(DST):
        for name in os.listdir(DST):
            victim = os.path.join(DST, name)
            if os.path.isdir(victim) and not os.path.islink(victim):
                shutil.rmtree(victim, ignore_errors=True)
            else:
                try:
                    os.remove(victim)
                except OSError:
                    pass
        leftover = sum(len(f) for _r, _d, f in os.walk(DST))
        if leftover:
            print("  warning: %d file(s) in public/ could not be removed" % leftover)
    else:
        os.makedirs(DST)

    copied, missing, css_queue = {}, set(), []

    for rel in pages:
        copy(rel, copied, missing)

    followed = 0
    queue = [rel for rel in copied if is_page(rel)]
    while queue:
        found = follow_links(queue.pop(), copied, missing)
        followed += len(found)
        queue += found

    # Assets referenced by any staged page.
    for rel in list(copied):
        if os.path.splitext(rel)[1].lower() not in PAGE_EXT:
            continue
        with open(os.path.join(DST, rel.replace("/", os.sep)),
                  "r", encoding="utf-8", errors="replace") as fh:
            # The chart's jQuery UI and styles are not staged with it.
            collect_assets(drop_score_chart(fh.read()), posixpath.dirname(rel),
                           copied, missing, css_queue)

    # CSS pulls in its own backgrounds; without these the pages render bare.
    seen_css = set()
    while css_queue:
        css_rel = css_queue.pop()
        if css_rel in seen_css:
            continue
        seen_css.add(css_rel)
        with open(mirror_file(css_rel), "r", encoding="utf-8", errors="replace") as fh:
            css = fh.read()
        for ref in CSS_URL_RE.findall(css):
            for cand in candidates(ref, posixpath.dirname(css_rel)):
                if is_asset(cand):
                    if copy(cand, copied, missing) and cand.endswith(".css"):
                        css_queue.append(cand)
                    break

    # Hand-written pages win over whatever came out of the archive.
    override_count = 0
    overridden = set()
    if os.path.isdir(OVERRIDES):
        for dirpath, _dirs, files in os.walk(OVERRIDES):
            for fn in files:
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, OVERRIDES).replace(os.sep, "/")
                if rel == "README.md":      # documents the directory, not content
                    continue
                dst = os.path.join(DST, rel.replace("/", os.sep))
                os.makedirs(os.path.dirname(dst) or DST, exist_ok=True)
                shutil.copy2(full, dst)
                if os.path.splitext(rel)[1].lower() in PAGE_EXT:
                    with open(full, encoding="utf-8", errors="replace") as fh:
                        text = fh.read()
                    stamped = stamp_updated(text, full)
                    if stamped != text:
                        with open(dst, "w", encoding="utf-8") as fh:
                            fh.write(stamped)
                copied[rel] = os.path.getsize(full)
                overridden.add(rel)
                override_count += 1

    # The home page's news items (site/news/), before the seed is copied to /.
    news_count = None
    news_page = os.path.join(DST, args.seed.replace("/", os.sep))
    if os.path.isfile(news_page):
        news_count = news.render_into(news_page)
    # The archived feed stopped in 2021; the news page names this one.
    feed_count = news.write_feed(os.path.join(DST, "rssfeed.php"))
    copied["rssfeed.php"] = os.path.getsize(os.path.join(DST, "rssfeed.php"))

    # The seed is also served at /. Copied after overrides so that editing the
    # seed page updates the front page too, rather than only its own URL.
    seed_staged = os.path.join(DST, args.seed.replace("/", os.sep))
    if os.path.isfile(seed_staged):
        shutil.copy2(seed_staged, os.path.join(DST, "index.html"))
        copied["index.html"] = os.path.getsize(seed_staged)

    # Only now is the staged set final, so links can be pointed at it.
    staged = set(copied)
    rewritten = 0
    red_links = 0
    dead_links = {}
    patch_hits = {}
    image_todos = {}
    outside_copies, outside_dropped = {}, []
    charts = 0
    scripts = {}
    inline_pages = []
    for rel in sorted(copied):
        if os.path.splitext(rel)[1].lower() not in PAGE_EXT:
            continue
        full = os.path.join(DST, rel.replace("/", os.sep))
        with open(full, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        charted = drop_score_chart(text)
        charts += charted != text
        text, n = rewrite_links(charted, rel, staged)
        rewritten += n
        text, n = unlink_red_links(text, rel, staged)
        red_links += n
        # Patches run first: they strip the indexer beacon, which would
        # otherwise be counted and marked as a missing image on every page.
        text = mark_section(text, rel)
        text, hit = patches.apply_all(text)
        # After the patches, which repoint some links that would otherwise go.
        text, gone = unlink_dead_links(text, rel, staged)
        for target in gone:
            if (target not in EXCLUDE_PAGES and target not in STUBS
                    and not target.startswith(EXCLUDE_PREFIXES)):
                dead_links[target] = dead_links.get(target, 0) + 1
        text, missing_imgs = mark_missing_images(text, rel, staged)
        for src in missing_imgs:
            image_todos.setdefault(src, []).append(rel)
        text, found, gone = drop_outside_images(text)
        outside_copies.update(found)
        outside_dropped += gone
        for name in hit:
            patch_hits[name] = patch_hits.get(name, 0) + 1
        text, files = externalize_scripts(
            canonical(heads.retitle(inject(text, None if rel in overridden
                                           or (rel == "index.html"
                                               and args.seed in overridden)
                                           else captured_on(rel)), rel),
                      rel, args.seed))
        scripts.update(files)
        if inline_left(text):
            inline_pages.append(rel)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(text)

    for rel, src in sorted(outside_copies.items()):
        out = os.path.join(DST, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        shutil.copy2(src, out)
        copied[rel] = os.path.getsize(src)

    # Release binaries are not staged here. The client zip is attached to the
    # GitHub release for its tag, which serves the download and counts it, and
    # download_client.php.html links there. Keeping the 30 MB build out of
    # public/ also keeps it off this host's bandwidth and out of every re-stage.

    # Crawling and indexing are both allowed. The forum and everything else
    # withheld is absent from public/ entirely, so there is nothing here that a
    # Disallow would need to protect.
    pages = [r for r in copied if os.path.splitext(r)[1].lower() in PAGE_EXT
             and not UNINDEXED_RE.search(r)]
    sitemap_count = write_sitemap(os.path.join(DST, "sitemap.xml"), pages, args.seed)
    print("  sitemap.xml: %d pages" % sitemap_count)
    print("  %s: %d pages" % (SITE_MAP, write_site_map(os.path.join(DST, SITE_MAP), pages, args.seed)))
    print("  %s: %d pages" % (SEARCH_INDEX, write_search(DST, pages, args.seed)))
    with open(os.path.join(DST, "robots.txt"), "w", encoding="utf-8") as fh:
        fh.write("User-agent: *\nAllow: /\nSitemap: %ssitemap.xml\n" % SITE)
    with open(os.path.join(HERE, "404.html"), encoding="utf-8") as fh:
        text, files = externalize_scripts(fh.read())
    scripts.update(files)
    with open(os.path.join(DST, "404.html"), "w", encoding="utf-8") as fh:
        fh.write(text)
    print("  stylesheets given a generic font family: %d" % end_font_stacks(copied))
    if GA_MEASUREMENT_ID:
        scripts[ANALYTICS_JS] = analytics_js()
    for path, body in sorted(scripts.items()):
        out = os.path.join(DST, path.replace("/", os.sep))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(body)

    page_count = sum(1 for r in copied
                     if os.path.splitext(r)[1].lower() in PAGE_EXT)
    total = sum(os.path.getsize(os.path.join(DST, r.replace("/", os.sep)))
                for r in copied
                if os.path.isfile(os.path.join(DST, r.replace("/", os.sep))))
    print("set '%s': %d files (%d pages), %.1f MiB"
          % (args.setname, len(copied), page_count, total / 1048576))
    print("  links repointed at staged pages: %d" % rewritten)
    print("  linked pages staged from outside the set: %d" % followed)
    print("  red links to unwritten wiki pages unlinked: %d" % red_links)
    print("  links to unpublished targets unlinked: %d" % sum(dead_links.values()))
    print("  empty wiki stubs not staged:     %d" % len(STUBS))
    print("  inline scripts moved to files:   %d" % len(scripts))
    print("  news feed items:                 %d" % feed_count)
    print("  score charts removed with jsapi: %d pages" % charts)
    print("  outside pictures served from the mirror: %d, dropped: %d"
          % (len(outside_copies), len(outside_dropped)))
    if inline_pages:
        print("  pages still carrying inline handlers or script URLs: %d (%s)"
              % (len(inline_pages), ", ".join(inline_pages[:5])))
    if override_count:
        print("  hand-written overrides applied:  %d" % override_count)
    if news_count is None:
        print("  news items: NOT rendered, the home page has no %s" % news.MARKER)
    else:
        print("  news items on the home page:     %d" % news_count)
    for name, n in sorted(patch_hits.items()):
        print("  site-wide patch: %-32s %d pages" % (name, n))
    staged.add(SITE_MAP)                  # written after the pages that link it
    n_img, n_tgt, n_ref = inventory.write(
        os.path.join(HERE, "TODO-content.md"), image_todos, DST, staged, candidates,
        dead_links)
    print("  TODO-content.md: %d missing images, %d broken link targets (%d refs)"
          % (n_img, n_tgt, n_ref))
    if image_todos:
        print("  images not in the mirror: %d distinct (%d places), %d marked TODO"
              % (len(image_todos), sum(len(v) for v in image_todos.values()), n_img))
    for name, _fn in patches.PATCHES:
        if name not in patch_hits:
            print("  site-wide patch MATCHED NOTHING: %s" % name)
    if missing:
        print("  referenced but absent from mirror: %d" % len(missing))


if __name__ == "__main__":
    main()
