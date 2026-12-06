"""
news.py: the home page's news items, one file each in site/news/

A file is named `YYYY-MM-DD-anything.html`. Its first line is the title, as
plain text; the rest is the body, as HTML. `stage.py` renders every item,
newest first, where the home page override holds the marker, and writes them
as the site's RSS feed.
"""
import datetime
import email.utils
import html
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
NEWS_DIR = os.path.join(HERE, "news")
MARKER = "<!-- news items -->"
NAME_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})-.+\.html$")
MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")
# The feed the news page names in its <link rel="alternate">.
SITE = "https://cosmicresurgence.com/"
FEED_TITLE = "Cosmic Supremacy: Resurgence news"

ITEM = """<tr><td valign='top' width='100%'>

\t<table class='content_pane'>
\t\t<tr>
\t\t\t<td class='content_heading' width='100%'>
\t\t\t\t{title}<span class='newsdate'>Posted on {date}</span>
\t\t\t</td>
\t\t</tr>
\t</table>

\t<table class='content_pane'>
\t\t<tr>
\t\t\t<td valign='top' colspan='2'>
{body}
\t\t\t</td>
\t\t</tr>
\t</table>

</td></tr>
"""


def spelled(day):
    """A date with the month in words, which no reader can read the wrong way
    round: 1 December 2026."""
    return "%d %s %d" % (day.day, MONTHS[day.month - 1], day.year)


# Read by people as written, by machines from datetime (Opquast 231).
def time_tag(day):
    return "<time datetime='%s'>%s</time>" % (day.isoformat(), spelled(day))


def dated(folder=NEWS_DIR):
    """(file name, date, title, body) for each item, newest first. Same-day
    items are ordered by file name, last first."""
    out = []
    if not os.path.isdir(folder):
        return out
    for fn in os.listdir(folder):
        m = NAME_RE.match(fn)
        if not m:
            continue
        with open(os.path.join(folder, fn), encoding="utf-8") as fh:
            title, _nl, body = fh.read().partition("\n")
        day = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        out.append((fn, day, title.strip(), body.strip()))
    out.sort(key=lambda r: (r[1], r[0]), reverse=True)
    return out


def items(folder=NEWS_DIR):
    """(date, title, body) for each item, newest first."""
    return [(day, title, body) for _fn, day, title, body in dated(folder)]


def feed(folder=NEWS_DIR):
    """The items as RSS 2.0, newest first."""
    rows = dated(folder)
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<rss version="2.0">', '<channel>',
           "<title>%s</title>" % html.escape(FEED_TITLE),
           "<link>%s</link>" % SITE,
           "<description>News of the Cosmic Supremacy revival: releases, "
           "galaxies and the site.</description>",
           "<language>en</language>"]
    for fn, day, title, body in rows:
        when = email.utils.format_datetime(datetime.datetime(
            day.year, day.month, day.day, 12, tzinfo=datetime.timezone.utc))
        out += ["<item>",
                "<title>%s</title>" % html.escape(title),
                "<link>%s</link>" % SITE,
                '<guid isPermaLink="false">%s</guid>' % html.escape(fn),
                "<pubDate>%s</pubDate>" % when,
                "<description><![CDATA[%s]]></description>"
                % body.replace("]]>", "]]]]><![CDATA[>"),
                "</item>"]
    out += ["</channel>", "</rss>", ""]
    return "\n".join(out)


def write_feed(path, folder=NEWS_DIR):
    """Write the feed to `path`, replacing the archived one. Returns how many
    items it carries."""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(feed(folder))
    return len(dated(folder))


def render(rows):
    return "\n".join(ITEM.format(title=html.escape(title), date=time_tag(day), body=body)
                     for day, title, body in rows)


def render_into(path, folder=NEWS_DIR):
    """Replace the marker in the page at `path` with the items, and return how
    many there were. A page without the marker is left alone and gets None."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    if MARKER not in text:
        return None
    rows = items(folder)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.replace(MARKER, render(rows)))
    return len(rows)
