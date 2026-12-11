"""
test_stage.py: link rewriting during staging
============================================
    python site\\tests\\test_stage.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import stage                                                    # noqa: E402

PASS, FAIL = [], []


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def main():
    print('a link to a staged page keeps its anchor')
    staged = {'support_terms.php.html', 'wiki/guides/customs.html'}
    check('the footer\'s Privacy link',
          stage.rewrite_links('<a href="/support_terms.php.html#privacy">', 'wiki/manual/x.html', staged),
          ('<a href="/support_terms.php.html#privacy">', 1))
    check('a relative wiki link to a section',
          stage.rewrite_links("<a href='customs.html#civilization-traits'>", 'wiki/guides/x.html', staged),
          ("<a href='/wiki/guides/customs.html#civilization-traits'>", 1))
    check('an in-page anchor is left alone',
          stage.rewrite_links('<a href="#top">', 'wiki/guides/x.html', staged), ('<a href="#top">', 0))

    print('an unmarked archive page is put under its menu section (Opquast 157)')
    menu = ("<ul id='menu'><li class='first'><a href='/game_news.php.html'>THE GAME</a></li>"
            "<li class=''><a href='/community_halloffame.php.html'>COMMUNITY</a></li>"
            "<li class=''><a href='/wiki/getstarted.html'>SUPPORT</a></li></ul>")
    check('a galaxy page sits under COMMUNITY', stage.mark_section(menu, 'galaxy@galid=10.php.html'),
          menu.replace("<li class=''><a href='/community", "<li class='' id='active'><a href='/community"))
    check('the tutorial galaxy sits under SUPPORT', stage.mark_section(menu, 'tutorialgalaxy.php.html'),
          menu.replace("<li class=''><a href='/wiki/getstarted", "<li class='' id='active'><a href='/wiki/getstarted"))
    marked = menu.replace("<li class='first'>", "<li class='first' id='active'>")
    check('a page already marked keeps its mark', stage.mark_section(marked, 'galaxy.php.html'), marked)
    check('other pages are left alone', stage.mark_section(menu, 'screenshots.php.html'), menu)

    print('the 404 page carries the site menu (Opquast 225)')
    with open(os.path.join(os.path.dirname(stage.__file__), '404.html'), encoding='utf-8') as fh:
        check('404.html has the menu stage.py writes', stage.SITE_MENU in fh.read(), True)

    print('every font stack ends in a generic family (Opquast 190)')
    check('a stack without one gets sans-serif', stage.end_font_stack('td { font-family: Tahoma, Helvetica; }'),
          'td { font-family: Tahoma, Helvetica, sans-serif; }')
    check('    in the font shorthand too', stage.end_font_stack('body{font:11px Verdena,Arial,Helvetica}'),
          'body{font:11px Verdena,Arial,Helvetica, sans-serif}')
    check('    and before !important', stage.end_font_stack('p { font-family: Arial, Helvetica !important; }'),
          'p { font-family: Arial, Helvetica, sans-serif !important; }')
    kept = 'p { font-family: Verdana, Arial, sans-serif; } q { font-family: Arial; }'
    check('a stack that ends well, or one font, stays', stage.end_font_stack(kept), kept)

    print('a link nothing on the site answers is unlinked (Opquast 152)')
    staged = {'wiki/guides/unsguide/attacktricks.html'}
    page = ('This guide has been created by <a href="../../../../cosmicsupremacy.com/forum/profile@userid=2999.php.html" '
            'class="urlextern">CaptainSpyy</a>.')
    out, dead = stage.unlink_dead_links(page, 'wiki/guides/unsguide/attacktricks.html', staged)
    check('a forum profile the archive never published', out, 'This guide has been created by CaptainSpyy.')
    lost = ('<a href="/wiki/lib/exe/fetch.php?cache=cache&amp;media=http%3A%2F%2Fexample.com%2Fdestroyer1a.jpg" class="media">'
            '<img src="x" alt="Destroyer artwork (image not preserved)" /></a>')
    out, dead = stage.unlink_dead_links(lost, 'wiki/getstarted.html', staged)
    check('a picture another site held, now lost', out, '<img src="x" alt="Destroyer artwork (image not preserved)" />')
    kept = '<a href="/wiki/guides/unsguide/attacktricks.html">guide</a>'
    check('a staged page keeps its link', stage.unlink_dead_links(kept, 'wiki/faq.html', staged)[0], kept)

    print('the analytics tag loads only on the live hosts')
    page = stage.analytics('<html><head><title>x</title></head><body></body></html>')
    check('the tag goes in before </head>',
          page.index('src="/scripts/analytics.js"') < page.index('</head>'))
    js = stage.analytics_js()
    check('the host check comes first',
          js.index('["cosmicresurgence.com", "www.cosmicresurgence.com"].indexOf(location.hostname)')
          < js.index('googletagmanager.com'))
    check('no script tag loads Google\'s tag unconditionally',
          'googletagmanager.com' in page, False)
    check('a second pass adds nothing', stage.analytics(page), page)
    old = "<html><head><script>gtag('config', 'x');</script></head></html>"
    check('a page staged with the tag inline gets no second one',
          stage.analytics(old), old)

    print('inline script is served from files, for a policy without unsafe-inline')
    page = ("<html><body onload='load_galaxy(20);'><script>var a = 1;</script>"
            "<script type='text/x-template'>{x}</script>"
            "<a href='javascript:showHide()'>Show</a></body></html>")
    out, files = stage.externalize_scripts(page)
    check('no inline block is left', '<script>' in out, False)
    check('the block\'s text is in a file', 'var a = 1;' in files.values())
    check('the file is named by its text',
          bool(stage.externalize_scripts('<script>var a = 1;</script>')[1].keys()
               & files.keys()))
    check('a block of another type is left alone',
          "<script type='text/x-template'>{x}</script>" in out)
    check('the body loses its onload', 'onload' in out, False)
    check('which runs from a load listener',
          any("addEventListener('load'" in t and 'load_galaxy(20);' in t
              for t in files.values()))
    check('a javascript: link becomes a data-call link',
          'href="#" data-call="showHide"' in out)
    check('and the page loads the script that runs it',
          f'src="/{stage.CALLS_JS}"' in out and stage.CALLS_JS in files)
    check('nothing inline is left', stage.inline_left(out), 0)
    check('a second pass changes nothing', stage.externalize_scripts(out), (out, {}))
    check('an archived form has no inline handler',
          stage.inline_left(stage.disable_forms('<form action="/x"><input></form>')), 0)

    print('the notice: reuse, the capture day, and no second copy')
    import datetime
    page = stage.inject('<html><body>x</body></html>', datetime.date(2013, 1, 31))
    check('it says the revival\'s code may be reused', 'MIT License' in page)
    check('and names the day the archive captured the page',
          "captured it on <time datetime='2013-01-31'>31 January 2013</time>" in page)
    check('an override names no capture day',
          'captured it' in stage.inject('<html><body>x</body></html>'), False)
    check('a page that already has a notice gets a fresh one, once',
          stage.inject(page.replace('MIT License', 'old wording'), datetime.date(2013, 1, 31)), page)
    check('an archive page from the mirror has a capture day',
          stage.captured_on('galaxy@galid=10.php.html') is not None)

    print('a policy says when it last changed (Opquast 6)')
    here = os.path.join(os.path.dirname(HERE), 'overrides', 'support_terms.php.html')
    out = stage.stamp_updated('<p>' + stage.UPDATED_MARK + '</p>', here)
    check('the marker becomes a dated line',
          out.startswith("<p>Last updated <time datetime='2026-") and out.endswith(' 2026</time>.</p>'))
    check('a page without the marker is left alone', stage.stamp_updated('<p>x</p>', here), '<p>x</p>')

    print('no picture or script is fetched from another host')
    pb = 'https://i1200.photobucket.com/albums/bb340/t1ngl1ng/sheep_zpsa1d5e352.png'
    out, copies, gone = stage.drop_outside_images(
        f'<p>a<img src="{pb}" alt="" border="0" />b<img src=\'//i.imgur.com/x.png\' alt=\'A sheep\'></p>')
    check('a picture the mirror lacks is dropped, leaving its alt text', out, '<p>abA sheep</p>')
    check('    and both are counted', (copies, len(gone)), ({}, 2))
    kept = '<img src="/images/Rank1.gif" alt="x" /><img src="http://cosmicsupremacy.com/a.png">'
    check('the site\'s own pictures stay', stage.drop_outside_images(kept)[0], kept)
    old = stage.outside_copy
    try:
        stage.outside_copy = lambda url: ('outside/i.imgur.com/x.png', 'C:/m/x.png')
        out, copies, gone = stage.drop_outside_images('<img src="https://i.imgur.com/x.png" alt="">')
        check('a picture the mirror holds is served from here',
              (out, copies), ('<img src="/outside/i.imgur.com/x.png" alt="">',
                              {'outside/i.imgur.com/x.png': 'C:/m/x.png'}))
    finally:
        stage.outside_copy = old
    page = ('<head><link rel="stylesheet" href="/jquery-ui-1.10.2/themes/base/jquery.ui.all.css">\n'
            '<script type="text/javascript" src="https://www.google.com/jsapi"></script>\n'
            '<script src="/jquery-ui-1.10.2/jquery-1.9.1.js"></script>\n'
            '<link rel="stylesheet" href="css/chartelements.css">\n'
            '<script>\ngoogle.load("visualization", "1");\n</script>\n'
            '<script src="/scripts/galaxies.js"></script>\n'
            "</head><body onload='load_galaxy(20);'><div align='center'><table id='list'></table>"
            "<div id='container' >\n\t<div id='subbody'>\n\t\t<div id='sidebar'><ol id='select_empire'></ol>"
            "</div><div id='content'><div id='tabs'></div></div>\n\t</div>\n</div>\n</div></body>")
    out = stage.drop_score_chart(page)
    check('the jsapi chart goes with everything that serves it', out,
          '<head><script src="/scripts/galaxies.js"></script>\n'
          "</head><body><div align='center'><table id='list'></table>\n</div></body>")
    check('a page without jsapi is left alone', stage.drop_score_chart(out), out)

    public = os.path.join(os.path.dirname(HERE), 'public')
    if os.path.isdir(public):
        import re
        banned = re.compile(r'photobucket|imgur|google\.com/jsapi', re.I)
        outside = re.compile(r"""<(?:img|script|iframe|embed|source)\b[^>]*\ssrc\s*=\s*["']?(?:https?:)?//"""
                             r"""(?!(?:www\.)?cosmicresurgence\.com)[a-z0-9]""", re.I)
        found, loads = [], []
        for dirpath, _dirs, files in os.walk(public):
            for fn in files:
                if fn.endswith(('.html', '.htm', '.css', '.js', '.php')):
                    full = os.path.join(dirpath, fn)
                    with open(full, encoding='utf-8', errors='replace') as fh:
                        text = fh.read()
                    rel = os.path.relpath(full, public)
                    if banned.search(text):
                        found.append(rel)
                    if outside.search(text):
                        loads.append(rel)
        check('no staged file names photobucket, imgur or google.com/jsapi', found, [])
        check('no staged page loads a picture or script from another host', loads, [])
    else:
        print('  skip  public/ is not staged')
    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
