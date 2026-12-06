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
    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
