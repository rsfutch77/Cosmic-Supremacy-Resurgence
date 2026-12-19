"""
test_patches.py: site-wide patches with a check of their own
============================================================
    python site\\tests\\test_patches.py
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import patches                                                  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


ARCHIVED = """<div class='section_content'>
	    <p> </p>
<embed id='preview' height='133' width='177' flashvars='' allowscriptaccess='always' allowfullscreen='false' wmode='opaque' quality='high' bgcolor='#242e38' name='preview' src='/images/preloadFLV.swf' type='application/x-shockwave-flash'/>

	</div>"""


def main():
    print('the Game Preview box (Website Checklist R5)')
    out, hit = patches.apply_all(ARCHIVED)
    check('the Flash embed is gone', ('preloadFLV' in out, '<embed' in out),
          (False, False))
    check('and the trailer plays as the override pages play it',
          patches.describe_preview(patches.video_on_request(patches.PREVIEW_VIDEO)) in out, True)
    check('the patch says so', 'play the Game Preview without Flash' in hit, True)
    override = os.path.join(os.path.dirname(HERE), 'overrides', 'game_news.php.html')
    with open(override, encoding='utf-8') as fh:
        page = fh.read()
    check('the markup is the override pages\' own',
          "<source type='video/mp4' src='/images/preview.mp4' ></source>" in page
          and "<video width='180' height='132' autoplay loop >" in page, True)
    check('a page with no embed is left alone',
          patches.replace_flash_preview(page), page)

    print('the page\'s language (Lighthouse html-has-lang)')
    check('a bare html element says English',
          patches.declare_language('<html>\n<head>'), '<html lang="en">\n<head>')
    wiki = '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en" dir="ltr">'
    check('one that states a language is left alone',
          patches.declare_language(wiki), wiki)
    check('and running it twice changes nothing',
          patches.declare_language(patches.declare_language('<html>')), '<html lang="en">')

    print('the Game Preview starts only on request (Opquast 124, WCAG 2.2.2)')
    video = "<video width='180' height='132' autoplay loop >"
    started = ("<video width='180' height='132' loop controls muted preload='none' "
               "poster='/images/preview_poster.jpg'>")
    check('an autoplaying video waits, with controls and a still', patches.video_on_request(video), started)
    check('    on the archive pages too, after the Flash patch',
          started[:-1] in patches.apply_all(ARCHIVED)[0], True)
    check('    and a second run changes nothing', patches.video_on_request(started), started)
    check('the still is in the overrides',
          os.path.isfile(os.path.join(os.path.dirname(HERE), 'overrides', 'images', 'preview_poster.jpg')), True)

    print('the main landmark (WCAG 1.3.1)')
    check('the main column is marked',
          patches.mark_main("<body><div id='left_content'>x</div>"),
          "<body><div id='left_content' role='main'>x</div>")
    check('    else the wiki page div, as on the 404 page',
          patches.mark_main('<div class="page">x</div>'), '<div class="page" role="main">x</div>')
    once = patches.mark_main("<div id='left_content'>x</div><div class=\"page\">y</div>")
    check('    once only, and a second run changes nothing',
          (once.count('role='), patches.mark_main(once)), (1, once))

    print('text alternatives (WCAG 1.1.1)')
    check('a score graph says what it is',
          patches.describe_images("<img border='0' src='/scoregraphs/scoregraph_374.png'>"),
          "<img border='0' src='/scoregraphs/scoregraph_374.png' alt=\"Graph of the players' scores by turn\">")
    check('a screenshot takes its caption',
          patches.describe_images("<img border='0' src='/images/screen4.png'><br>\n The Diplomacy/Treaties Screen: lists"),
          "<img border='0' src='/images/screen4.png' alt=\"The Diplomacy/Treaties Screen\"><br>\n The Diplomacy/Treaties Screen: lists")
    check('a linked logo is named',
          patches.describe_images("<a href='/downloads/CS_Logo_60x50.jpg'><img border='0' src='/downloads/CS_Logo_60x50.jpg'></a>"),
          "<a href='/downloads/CS_Logo_60x50.jpg'><img border='0' src='/downloads/CS_Logo_60x50.jpg' alt=\"Cosmic Supremacy logo\"></a>")
    news = '<img width="200" height="200" src="/images/News2.png" />'
    check('a news illustration is decoration',
          patches.describe_images(news), '<img width="200" height="200" src="/images/News2.png" alt="" />')
    check('    and an image with alt is left alone',
          patches.describe_images(patches.describe_images(news)), patches.describe_images(news))

    print('links that are only a picture (WCAG 2.4.4, 4.1.2)')
    shot = ('<a href="/wiki/_detail/manual/ship-design/shipdesign8@id=x.html" class="media">'
            '<img src="/wiki/_media/manual/ship-design/shipdesign8@w=&h=&cache=cache.png" class="media" alt="" /></a>')
    check('a wiki picture names its full-size link',
          'alt="Full size: shipdesign 8"' in patches.name_image_links(shot))
    check('a news button takes its label',
          'alt="Get started"' in patches.name_image_links(
              '<a href="/wiki/getstarted.html" target="_self"><img src="/wiki/_media/button5-start.png" alt="" border="0" /></a>'))
    check('    an image with text, or not alone in its link, is left alone',
          [patches.name_image_links(s) for s in (
              '<a href="/x.png"><img src="/x.png" alt="Logo"></a>',
              '<a href="/x.png"><img src="/x.png" alt="">Logo</a>')],
          ['<a href="/x.png"><img src="/x.png" alt="Logo"></a>',
           '<a href="/x.png"><img src="/x.png" alt="">Logo</a>'])
    check("the wiki's empty contents links go",
          patches.drop_empty_toc_links('<span class="li"><a href="#section" class="toc"></a></span>'),
          '<span class="li"></span>')

    print('the silent trailer has a text alternative (WCAG 1.2.1)')
    trailer = patches.describe_preview(patches.video_on_request(patches.PREVIEW_VIDEO))
    check('the trailer is described by a paragraph after it',
          ("aria-describedby='preview-description'" in trailer,
           trailer.endswith(patches.PREVIEW_DESCRIPTION)), (True, True))
    check('    once only', patches.describe_preview(trailer), trailer)

    print('nothing moves for more than five seconds (WCAG 2.2.2)')
    banner = "<a href='/downloads/CosmicSupremacy.gif'><img border='0' src='/downloads/CosmicSupremacy.gif' alt=\"Cosmic Supremacy logo\"></a>"
    check('the animated banner shows still and still links the animation',
          patches.still_banner(banner), f"<a href='/downloads/CosmicSupremacy.gif'>{patches.STILL_BANNER}</a>")
    check('    and its still is in the overrides',
          os.path.isfile(os.path.join(os.path.dirname(HERE), 'overrides', 'images', 'CosmicSupremacy_banner_still.png')))

    print('page language (WCAG 3.1.1, 3.1.2; Opquast 131, 132)')
    it = ('<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en" dir="ltr">\n'
          '<meta name="keywords" content="it,getstarted" />\n<ul id="menu"><li>THE GAME</li></ul>\n'
          '<div class="page">\n<div class="tocheader toctoggle" id="toc__header">Table of Contents</div>\n'
          '<p>Scarica il <a href="/download_client.php.html" class="urlextern">http://cosmicsupremacy.com/download_client.php</a> '
          'e scrivi al <a href="https://github.com/x/issues" class="urlextern">Support Contact Form</a>, '
          'o leggi <a href="/wiki/it/manual.html" class="wikilink1">il manuale</a>.</p>\n'
          '</div>\n<div class="meta">\n')
    out = patches.mark_italian(it)
    check('an Italian wiki page keeps the English site around it', out.startswith(it.split('<div class="page">')[0]), True)
    check('    its wiki text says Italian', '<div class="page" lang="it" xml:lang="it">' in out, True)
    check('    its English contents heading says English', '<div lang="en" class="tocheader' in out, True)
    check('    a link to an English page says so, and an English link text too',
          ('href="/download_client.php.html" class="urlextern" hreflang="en">' in out,
           'class="urlextern" hreflang="en" lang="en">Support Contact Form' in out), (True, True))
    check('    a link to another Italian page is left to the next patch',
          '<a href="/wiki/it/manual.html" class="wikilink1">' in out, True)
    check('    a second run changes nothing', patches.mark_italian(out), out)
    check('    its index page keeps English',
          patches.mark_italian(it + '<meta name="robots" content="noindex,nofollow" />'),
          it + '<meta name="robots" content="noindex,nofollow" />')
    link = '<a href="/wiki/it/manual/overview.html" class="breadcrumbs" title="it:manual:overview">overview</a>'
    check('a link into the Italian wiki says Italian', patches.mark_italian_links(link),
          '<a href="/wiki/it/manual/overview.html" hreflang="it" class="breadcrumbs" title="it:manual:overview">overview</a>')
    check('    once', patches.mark_italian_links(patches.mark_italian_links(link)), patches.mark_italian_links(link))

    print('score table headings (WCAG 1.3.1)')
    scores = ("<div align='center'><table id='list'<tr><td align='right'><b>#</b></td><td width='20'></td>"
              "<td><b>Playername</b></td><td align='center'><b>Fame<br>Earned</b></td></tr>"
              "<tr><td align='right'><b>1</b></td></tr>")
    out = patches.label_score_tables(scores)
    check('the first row is column headings, and the table tag closes',
          out, "<div align='center'><table id='list'><tr><th scope='col' align='right'>#</th><td width='20'></td>"
               "<th scope='col' align='left'>Playername</th><th scope='col' align='center'>Fame<br>Earned</th></tr>"
               "<tr><td align='right'><b>1</b></td></tr>")
    check('    and a second run changes nothing', patches.label_score_tables(out), out)
    grid = "<table id='list' width='100%'><tr align=center><td>"
    check('the galaxy history grid is layout',
          patches.mark_galaxy_grid(grid), "<table id='list' width='100%' role='presentation'><tr align=center><td>")
    check('    once', patches.mark_galaxy_grid(patches.mark_galaxy_grid(grid)), patches.mark_galaxy_grid(grid))

    print('the galaxy list panel')
    panel = ("<div class='section galaxies'>\n\t<div class='section_header galaxies'>\n\t\tGalaxies\n\t</div>\n"
             "\t<div class='section_content'>\n\t    <a href='/galaxy@galid=10.php.html'>Beta 5</a> (212)\n\t</div>\n"
             "\t<div class='section_footer'>&nbsp;</div>\n</div>")
    out = patches.replace_galaxy_list(panel)
    check('the header reads Active Galaxies', "\t\tActive Galaxies\n\t</div>" in out, True)
    check('    and the archived list is replaced', ('Beta 5' in out, patches.GALAXIES_PANEL in out), (False, True))
    check('    and a second run changes nothing', patches.replace_galaxy_list(out), out)

    print('the accessibility stylesheet, the viewport and target size (1.4.10, 2.5.8)')
    head = "<head><link href='/css/page.css' rel='stylesheet' type='text/css' />\n</head><body>"
    out = patches.apply_all(head)[0]
    check('the stylesheet comes after the archive\'s, with the viewport',
          out.index('page.css') < out.index('viewport') < out.index('access.css') < out.index('</head>'), True)
    check('    and a second run adds neither again', patches.apply_all(out)[0], out)
    css = os.path.join(os.path.dirname(HERE), 'overrides', 'css', 'access.css')
    check('    and the stylesheet is in the overrides', os.path.isfile(css), True)
    top = ('<a class="nolink" href="#dokuwiki__top"><input type="button" class="button" '
           'value="Back to top" onclick="window.scrollTo(0, 0)" title="Back to top" /></a>&nbsp;')
    check('the back-to-top button becomes one link',
          patches.plain_back_to_top(top), patches.BACK_TO_TOP + '&nbsp;')
    art = ('<img src="/wiki/_media/manual/karei-s-art.jpg" alt="" border="0" width="640" height="480" '
           'class="resizeImage" />')
    sized = patches.size_front_art(art)
    check('the front page art offers three sizes', len(re.findall(r'\.jpg \d+w', sized)), 3)
    check('the front page art keeps its drawn size', 'width="640" height="480" class="resizeImage"' in sized)
    check('the art elsewhere keeps its full size',
          patches.size_front_art('<img src="/wiki/_media/manual/karei-s-art.jpg" class="media" />'),
          '<img src="/wiki/_media/manual/karei-s-art.jpg" class="media" />')

    print('wiki heading markup is not shown as text (Opquast 14)')
    raw = "<span style='color:white; '>\n====== Race: ======\n</span>"
    check('a heading left as text becomes bold',
          patches.render_raw_headings(raw), "<span style='color:white; '>\n<strong>Race:</strong>\n</span>")
    check('script comparisons are left alone',
          patches.render_raw_headings('if (a === b && c == d) {}'), 'if (a === b && c == d) {}')
    print('wiki pictures say what they show, not their file name (Opquast 116, 118)')
    tag = ('<a href="/wiki/_detail/guides/frig@id=conceptart&cache=cache.jpg.html" class="media">'
           '<img src="/wiki/_media/guides/frig@w=&h=&cache=cache.jpg" class="media" '
           'title="frig.jpg" alt="frig.jpg" /></a>')
    out = patches.name_wiki_images(tag)
    check('the file name is gone', 'frig.jpg"' in out, False)
    check('the alt is the table\'s', f'alt="{patches._html.escape(patches._WIKI_ALTS["guides/frig.jpg"])}"' in out, True)
    check('    and a second run changes nothing', patches.name_wiki_images(out), out)
    lost = ('<img src="/wiki/lib/exe/fetch.php?w=&amp;h=&amp;cache=cache&amp;media=http%3A%2F%2Fwww.picapallooza.com'
            '%2Fphoto%2Fimg%2Faefda0c17ca72b8087b8256c91ae87c0%2FtThePhantom180.jpg" alt="tthephantom180.jpg" />')
    check('a lost picture is found by its address', 'tthephantom180.jpg' in patches.name_wiki_images(lost), False)
    check('every alt in the table is plain text', all('<' not in t and '\u2014' not in t for t in patches._WIKI_ALTS.values()), True)
    check('a picture with two extensions keeps both',
          patches.media_name('/wiki/_media/warstories/pirate@w=&h=&cache=cache.svg.png'), 'warstories/pirate.svg.png')
    news = "<img border='0' src='/images/News2.png' alt=''>"
    check('an unlinked news picture stays decoration', patches.apply_all(news)[0], news)
    linked = patches.apply_all("<a href='/images/News2.png'><img border='0' src='/images/News2.png'></a>")[0]
    check('    and a linked one says what it shows', 'alt="Full size: A bright sun' in linked, True)
    detail = '<img src="/wiki/_media/manual/karei-s-art.jpg" class="img_detail" alt="karei-s-art.jpg" title="karei-s-art.jpg" />'
    check('a full-size view without the wiki\'s sizing is named too', 'alt="karei' in patches.name_wiki_images(detail), False)
    print('the front art is served at the size drawn')
    shrunk = '<img src="/wiki/_media/manual/karei-s-art.jpg" alt="" border="0" class="resizeImage" />'
    out = patches.size_front_art(shrunk)
    check('the archived news page gets the sized copies', 'karei-s-art-640.jpg' in out and 'srcset=' in out, True)
    check('and keeps its class', out.endswith(' class="resizeImage" />'), True)
    check('    and stays decorative after every patch',
          ('srcset=' in patches.apply_all(shrunk)[0], 'alt=""' in patches.apply_all(shrunk)[0]), (True, True))
    print('the banner leads home (Opquast 155)')
    check('the empty banner becomes a link', patches.link_banner_home("<div id='page_header'></div>"), patches.HOME_LINK)
    check('    once', patches.link_banner_home(patches.HOME_LINK), patches.HOME_LINK)

    print('the current tab is named to screen readers (Opquast 157)')
    tab = "<li class='' style='width:141px;' id='active'><a href='/c.html' style='width:141px;'>COMMUNITY</a></li><li><a href='/d.html'>D</a></li>"
    check('the active tab says it is current', patches.mark_current_tab(tab),
          tab.replace("id='active'><a ", "id='active'><a aria-current=\"true\" "))
    check('    once', patches.mark_current_tab(patches.mark_current_tab(tab)), patches.mark_current_tab(tab))

    print('one active id, utf-8, dates and tables (Opquast 231 to 243)')
    page = "<ul id='menu'><li class='' id='active'><a>M</a></li></ul><ul id='tab'><li class='first' id='active'><a>T</a></li></ul>"
    check('the tab loses the id, the menu keeps it', patches.unique_active_ids(page),
          "<ul id='menu'><li class='' id='active'><a>M</a></li></ul><ul id='tab'><li class='first current'><a>T</a></li></ul>")
    check('a page declared ISO-8859-15 is declared UTF-8',
          patches.declare_utf8("content='text/html; charset=iso-8859-15'"), "content='text/html; charset=utf-8'")
    check('an archive news date is machine-readable',
          patches.machine_news_dates("<span class='newsdate'>Posted on 05.04.2015</span>"),
          "<span class='newsdate'>Posted on <time datetime='2015-04-05'>05.04.2015</time></span>")
    data = '<h2 id="x">Ship <b>Rank</b></h2><table class="inline"><tr><th>A</th><th>B</th></tr></table>'
    check('a data table is named after the heading above it', patches.label_wiki_tables(data),
          '<h2 id="x">Ship <b>Rank</b></h2><table class="inline"><caption class="visually-hidden">Ship Rank</caption><tr><th>A</th><th>B</th></tr></table>')
    box = '<table class="inline"><tr><th>Guide</th></tr><tr><td><a>x</a></td></tr></table>'
    check('a box of links is layout', patches.label_wiki_tables(box),
          box.replace('class="inline"', 'class="inline" role="presentation"'))

    print('outside pictures load over https (Opquast 200)')
    img = '<img width="200" src="http://i720.photobucket.com/albums/ww203/Nongolf/testtube_zpsa0e3f40d.jpg" alt="" />'
    check('a picture still online is fetched over https', patches.secure_outside_images(img), img.replace('http://', 'https://'))
    gone = '<img src="http://www.natlong.com/yah.jpg" alt="" />'
    check('a picture gone from its host says so', patches.secure_outside_images(gone), patches.LOST_IMAGE_NOTE)
    local = '<img src="/images/x.png" alt="x" />'
    check('a picture on this site stays', patches.secure_outside_images(local), local)
    check('the feed link points here', patches.local_feed_link("<link rel='alternate' href='http:///rssfeed.php' />"),
          "<link rel='alternate' href='/rssfeed.php' />")

    print('the menu is typed in words (Opquast 192)')
    menu = "<ul id='menu'><li><a href='/g'>THE GAME</a></li><li><a href='/w'>WIKI / MANUAL</a></li></ul><p><a href='/x'>SUPPORT</a></p>"
    check('menu labels in words', patches.menu_case(menu),
          "<ul id='menu'><li><a href='/g'>The game</a></li><li><a href='/w'>Wiki / manual</a></li></ul><p><a href='/x'>SUPPORT</a></p>")

    print('links open in the same window (Opquast 146)')
    check('every kind of target is dropped',
          patches.same_window('<a href="x" target="_blank">a</a><a href=\'y\' target=\'_blank\'>b</a><a href=z target=_blank>c</a>'),
          '<a href="x">a</a><a href=\'y\'>b</a><a href=z>c</a>')
    check('    other targets stay', patches.same_window('<a href="x" target="_self">a</a>'), '<a href="x" target="_self">a</a>')
    print('the manual links the glossary')
    welcome = "<p>\nWelcome to the Manual of Cosmic Supremacy.\n</p>\n\n<p>\nYou are invited</p>"
    once = patches.link_glossary(welcome)
    check('the contents page gains the link', '/wiki/manual/glossary.html' in once, True)
    check('the link is added once', patches.link_glossary(once), once)
    check('other pages are left alone', patches.link_glossary('<p>Overview</p>'), '<p>Overview</p>')
    print('archived pages say launcher, not installer')
    old = "<p>You need to download and install the <a href=download_client.php>client-software</a>, in order to enter any of the galaxies listed below</p>"
    new = patches.say_launcher(old)
    check('the installer line is gone', 'install' in new, False)
    check('the launcher button is added', 'class="dl-btn"' in new, True)
    check('the line is replaced once', patches.say_launcher(new), new)
    check('other text is left alone', patches.say_launcher('<p>Overview</p>'), '<p>Overview</p>')
    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
