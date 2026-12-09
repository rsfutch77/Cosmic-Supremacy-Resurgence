"""
test_png_clean.py: a coat of arms is rewritten before anyone else decodes it
============================================================================
    python server\\tests\\test_png_clean.py

`turn_store.clean_png` keeps IHDR, PLTE, tRNS and the image data, drops every
other chunk, and refuses a file whose chunks or image data do not add up.
"""
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

import turn_store                                               # noqa: E402

PASS, FAIL = [], []


def check(name, got, want=True):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f'  {"ok  " if ok else "FAIL"}  {name}')
    if not ok:
        print(f'          wanted {want!r}, got {got!r}')


def chunk(tag, data):
    return (struct.pack('>I', len(data)) + tag + data
            + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff))


def ihdr(width, height, depth=8, ctype=2, interlace=0):
    return chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, depth, ctype,
                                      0, 0, interlace))


def rgb(width=4, height=3, extra=b'', rows=None, level=9):
    rows = rows if rows is not None else b''.join(
        b'\x00' + b'\x10\x20\x30' * width for _ in range(height))
    return (turn_store.PNG_SIGNATURE + ihdr(width, height) + extra
            + chunk(b'IDAT', zlib.compress(rows, level)) + chunk(b'IEND', b''))


def refused(png):
    try:
        turn_store.clean_png(png)
    except ValueError:
        return True
    return False


def chunks(png):
    out, pos = [], 8
    while pos < len(png):
        size, = struct.unpack('>I', png[pos:pos + 4])
        out.append(png[pos + 4:pos + 8])
        pos += 12 + size
    return out


def main():
    print('a plain image')
    plain = rgb()
    check('comes back as it was', turn_store.clean_png(plain), plain)
    loose = rgb(level=1)
    check('compressed another way, it comes back with the same pixels',
          turn_store.clean_png(loose), plain)

    print('\nchunks that are not needed to draw it are dropped')
    noisy = rgb(extra=chunk(b'tEXt', b'Comment\0hello')
                + chunk(b'iCCP', b'x\0\0' + zlib.compress(b'profile'))
                + chunk(b'prVt', b'private'))
    check('text, profile and private chunks go',
          chunks(turn_store.clean_png(noisy)), [b'IHDR', b'IDAT', b'IEND'])

    print('\na palette image keeps its palette and transparency')
    rows = b''.join(b'\x00' + bytes([0, 1, 0, 1]) for _ in range(2))
    pal = (turn_store.PNG_SIGNATURE + ihdr(4, 2, 8, 3)
           + chunk(b'PLTE', b'\xff\0\0\0\xff\0') + chunk(b'tRNS', b'\x80')
           + chunk(b'IDAT', zlib.compress(rows, 9)) + chunk(b'IEND', b''))
    check('PLTE and tRNS stay', chunks(turn_store.clean_png(pal)),
          [b'IHDR', b'PLTE', b'tRNS', b'IDAT', b'IEND'])

    print('\nan interlaced image is sized by its passes')
    # 1 by 1 interlaced: only the first pass has a pixel.
    tiny = (turn_store.PNG_SIGNATURE + ihdr(1, 1, interlace=1)
            + chunk(b'IDAT', zlib.compress(b'\x00\x01\x02\x03', 9))
            + chunk(b'IEND', b''))
    check('is read', turn_store.clean_png(tiny), tiny)

    print('\nwhat is refused')
    good = rgb()
    bad_crc = good[:-5] + bytes([good[-5] ^ 1]) + good[-4:]
    check('a chunk whose CRC is wrong', refused(bad_crc))
    check('a chunk that runs past the end', refused(good[:-6]))
    check('no IEND', refused(good[:-12]))
    check('bytes after IEND', refused(good + b'x'))
    check('IHDR not first', refused(turn_store.PNG_SIGNATURE
                                    + chunk(b'tEXt', b'a\0b') + good[8:]))
    check('an unknown critical chunk', refused(rgb(extra=chunk(b'ABCD', b''))))
    check('image data shorter than IHDR gives',
          refused(rgb(rows=b'\x00' + b'\x10\x20\x30' * 4)))
    check('image data longer than IHDR gives',
          refused(rgb(rows=b'\x00' + b'\x10\x20\x30' * 4 * 10)))
    check('a row with an unknown filter',
          refused(rgb(rows=b''.join(b'\x07' + b'\x10\x20\x30' * 4
                                    for _ in range(3)))))
    check('a bit depth the colour type does not have',
          refused(turn_store.PNG_SIGNATURE + ihdr(4, 3, 4, 2) + good[33:]))
    check('a palette image with no palette',
          refused(turn_store.PNG_SIGNATURE + ihdr(4, 2, 8, 3)
                  + chunk(b'IDAT', zlib.compress(rows, 9))
                  + chunk(b'IEND', b'')))
    check('a size over the limit', refused(rgb(width=5000, height=1)))
    bomb = rgb(rows=b'\0' * (50 * 1024 * 1024))
    check('a bomb, without inflating it all', refused(bomb))
    check('not a PNG at all', refused(b'GIF89a' * 9))

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
