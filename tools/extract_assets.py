#!/usr/bin/env python3
"""Dump Push the Ball's graphics and data from your ROM into build/assets/.

    python3 tools/extract_assets.py ptb.nes [--out build/assets]

Everything is written under build/ (git-ignored); nothing here is ever
committed.  Output:

  tiles/chr_NN.png        every 1 KiB CHR bank (64 tiles, 16-colour), drawn
                          with the background palette (banks 12-15) or the
                          sprite palette (banks 0-11); native size
  tiles_2x/chr_NN.png     the same at 2x
  tiles/chr_NN.bin        the bank's raw 2 KiB of 16-colour tile data
  screens/nametable_N.png the two nametables in bank 04 as the PPU draws them
  screens/nametable_N.bin raw 1 KiB nametable + attribute data
  cels/cel_NN.png         each of the 57 animation cels, assembled from its
                          sprite list (flips and palette applied), native size
  cels_2x/cel_NN.png      the same at 2x
  cels/cels.txt           cel table: CHR bank, palette, hitbox, sprite list
  palettes/palettes.png   the screen's 128-entry palette and the sprite
                          palettes the cels load
  palettes/palettes.txt   the same as NES colour numbers
  objects.txt             object types -> animations -> step records
  banks/bank_NN.bin       each 8 KiB PRG bank as stored (opcodes scrambled)

Colours are an approximation (tools/nescolor.py), not any particular TV or
emulator palette.  Sound and the unidentified data banks are only dumped
raw: their formats are not decoded yet.
"""
import argparse
import hashlib
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import vtgfx  # noqa: E402
from nescolor import nes_rgb  # noqa: E402

INPUT_SHA1 = '99443e0c5ea14358dad635cfe4a120b98aee2777'
BANK = 0x2000
CEL_BANK = 0x0B
SCREEN_HEADER = 0xC003    # bank 0E
OBJ_TYPES = 0xC900        # bank 0E, 14 types
NUM_TYPES = 14


def png(path, w, h, rgb, scale=1):
    """Write an RGB image (list of rows of (r, g, b) or None = transparent)."""
    raw = bytearray()
    for y in range(h * scale):
        raw.append(0)
        row = rgb[y // scale]
        for x in range(w * scale):
            c = row[x // scale]
            raw += bytes(c + (255,)) if c is not None else b'\0\0\0\0'
    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xFFFFFFFF)
    data = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w * scale, h * scale, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(bytes(raw), 9)) + chunk(b'IEND', b''))
    open(path, 'wb').write(data)


class Rom:
    def __init__(self, data):
        self.prg = data[16:16 + data[4] * 0x4000]

    def addr(self, bank, cpu, base):
        return bank * BANK + cpu - base

    def b(self, bank, cpu, base):
        return self.prg[self.addr(bank, cpu, base)]

    def w(self, bank, cpu, base):
        o = self.addr(bank, cpu, base)
        return self.prg[o] | self.prg[o + 1] << 8


def screen_palette(rom):
    ptr = rom.w(14, SCREEN_HEADER + 10, 0xC000)
    pal = [0] * 128
    for r, row in enumerate((0x00, 0x20, 0x40, 0x60)):
        for i in range(16):
            pal[row + i] = rom.b(14, ptr + 2 * (r * 16 + i), 0xC000)
    for i in (0x08, 0x10, 0x18):
        pal[i] = pal[0]
    return pal


def cels(rom):
    out = []
    first = rom.w(CEL_BANK, 0x8A00, 0x8000)
    for i in range((first - 0x8A00) // 2):
        c = rom.w(CEL_BANK, 0x8A00 + 2 * i, 0x8000)
        rec = {
            'addr': c,
            'chr': rom.w(CEL_BANK, c, 0x8000) >> 6,
            'pals': [rom.w(CEL_BANK, c + 2 + 2 * k, 0x8000) for k in range(4)],
            'hitbox': [rom.b(CEL_BANK, c + 10 + k, 0x8000) for k in range(8)],
            'sprites': [],
        }
        for s in range(rom.b(CEL_BANK, c + 0x13, 0x8000)):
            e = c + 0x14 + 4 * s
            rec['sprites'].append(tuple(rom.b(CEL_BANK, e + k, 0x8000) for k in range(4)))
        out.append(rec)
    return out


def sprite_pal(rom, ptr):
    return [rom.b(CEL_BANK, ptr + v, 0x8000) for v in range(16)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('rom')
    ap.add_argument('--out', default=os.path.join(ROOT, 'build', 'assets'))
    ap.add_argument('--any-rom', action='store_true', help='skip the SHA-1 check')
    a = ap.parse_args()
    data = open(a.rom, 'rb').read()
    if hashlib.sha1(data).hexdigest() != INPUT_SHA1 and not a.any_rom:
        raise SystemExit('unexpected input ROM; expected SHA-1 %s' % INPUT_SHA1)
    rom = Rom(data)
    out = a.out
    for d in ('tiles', 'tiles_2x', 'screens', 'cels', 'cels_2x', 'palettes', 'banks'):
        os.makedirs(os.path.join(out, d), exist_ok=True)

    vt = screen_palette(rom)
    cl = cels(rom)
    spal = sprite_pal(rom, cl[0]['pals'][0])
    bg_col = lambda p: None if p == 0 else nes_rgb(vt[vtgfx.pal_index(p, 0, False)])
    sp_col = lambda p, pal=spal: None if p == 0 else nes_rgb(pal[p])

    # raw banks
    for b in range(len(rom.prg) // BANK):
        open(os.path.join(out, 'banks', 'bank_%02X.bin' % b), 'wb').write(rom.prg[b * BANK:(b + 1) * BANK])

    # tiles
    for bank in range(16):
        colf = bg_col if bank >= 12 else sp_col
        img = [[None] * 128 for _ in range(32)]
        for t in range(64):
            px = vtgfx.tile16(rom.prg, bank * 0x800 + t * 32)
            for y in range(8):
                for x in range(8):
                    img[(t // 16) * 8 + y][(t % 16) * 8 + x] = colf(px[y][x])
        png(os.path.join(out, 'tiles', 'chr_%02X.png' % bank), 128, 32, img)
        png(os.path.join(out, 'tiles_2x', 'chr_%02X.png' % bank), 128, 32, img, 2)
        open(os.path.join(out, 'tiles', 'chr_%02X.bin' % bank), 'wb').write(rom.prg[bank * 0x800:(bank + 1) * 0x800])

    # nametables
    banks = [12, 13, 14, 15, 0, 0, 0, 0]
    for n, src in enumerate((0x8000, 0x8400)):
        nt = rom.prg[4 * BANK + src - 0x8000:4 * BANK + src - 0x8000 + 0x400]
        open(os.path.join(out, 'screens', 'nametable_%d.bin' % n), 'wb').write(nt)
        img = [[None] * 256 for _ in range(240)]
        back = nes_rgb(vt[0])
        for ty in range(30):
            for tx in range(32):
                at = nt[0x3C0 + (ty // 4) * 8 + tx // 4]
                pa = (at >> (((ty // 2) & 1) * 4 + ((tx // 2) & 1) * 2)) & 3
                px = vtgfx.tile16(rom.prg, vtgfx.chr_tile_offset(banks, nt[ty * 32 + tx]))
                for y in range(8):
                    for x in range(8):
                        p = px[y][x]
                        img[ty * 8 + y][tx * 8 + x] = back if p == 0 else nes_rgb(vt[vtgfx.pal_index(p, pa, False)])
        png(os.path.join(out, 'screens', 'nametable_%d.png' % n), 256, 240, img)

    # cels
    lines = ['cel  addr   chr  palette  hitbox(up,left,down,right,+4)    sprites (y,x,tile,attr)']
    for i, c in enumerate(cl):
        pal = sprite_pal(rom, c['pals'][0]) if c['pals'][0] else spal
        spr = []
        for (y, x, t, at) in c['sprites']:
            sy, sx = (y ^ 0x80) - 0x80, (x ^ 0x80) - 0x80
            bank, tile = c['chr'] + (t >> 6), t & 0x3E
            spr.append((sy, sx, bank, tile, at))
        lines.append('%3d  $%04X  %02X   $%04X    %s    %s' % (
            i, c['addr'], c['chr'], c['pals'][0], ' '.join('%02X' % v for v in c['hitbox']),
            ' '.join('(%d,%d,%02X,%02X)' % s for s in c['sprites'])))
        if not spr:
            continue
        x0 = min(s[1] for s in spr)
        y0 = min(s[0] for s in spr)
        w = max(s[1] for s in spr) - x0 + 8
        h = max(s[0] for s in spr) - y0 + 16
        img = [[None] * w for _ in range(h)]
        for sy, sx, bank, tile, at in reversed(spr):   # first sprite on top
            pix = vtgfx.tile16(rom.prg, bank * 0x800 + tile * 32) + \
                vtgfx.tile16(rom.prg, bank * 0x800 + (tile + 1) * 32)
            if at & 0x80:
                pix = pix[::-1]
            for yy in range(16):
                row = pix[yy][::-1] if at & 0x40 else pix[yy]
                for xx in range(8):
                    if row[xx]:
                        img[sy - y0 + yy][sx - x0 + xx] = nes_rgb(pal[row[xx]])
        png(os.path.join(out, 'cels', 'cel_%02d.png' % i), w, h, img)
        png(os.path.join(out, 'cels_2x', 'cel_%02d.png' % i), w, h, img, 2)
    open(os.path.join(out, 'cels', 'cels.txt'), 'w').write('\n'.join(lines) + '\n')

    # palettes
    ptrs = sorted({c['pals'][0] for c in cl if c['pals'][0]})
    rows = [[vt[r * 16 + i] for i in range(16)] for r in range(8)] + \
        [sprite_pal(rom, p) for p in ptrs]
    img = [[nes_rgb(rows[r][i // 16]) for i in range(256)] for r in range(len(rows)) for _ in range(16)]
    png(os.path.join(out, 'palettes', 'palettes.png'), 256, 16 * len(rows), img)
    txt = ['screen palette ($0400-$047F as the game builds it; row = 16 entries)']
    txt += ['  $%02X: %s' % (r * 16, ' '.join('%02X' % v for v in rows[r])) for r in range(8)]
    txt += ['sprite palettes loaded by cels (bank 0B)']
    txt += ['  $%04X: %s' % (p, ' '.join('%02X' % v for v in sprite_pal(rom, p))) for p in ptrs]
    open(os.path.join(out, 'palettes', 'palettes.txt'), 'w').write('\n'.join(txt) + '\n')

    # object tables
    def wd(a):
        return rom.w(14, a, 0xC000)
    txt = []
    for t in range(NUM_TYPES):
        g = wd(OBJ_TYPES + 2 * t)
        anim_tab = wd(g)
        step_tab = wd(anim_tab)
        txt.append('type %2d: groups $%04X -> anims $%04X -> steps $%04X' % (t, g, anim_tab, step_tab))
        p = step_tab
        lim = 0x10000
        while p < lim:
            r = wd(p)
            lim = min(lim, r if r > p else lim)
            n = rom.b(14, r + 3, 0xC000)
            cl_ = [rom.b(14, r + 8 + k, 0xC000) for k in range(n)]
            txt.append('    step $%04X: update $%04X, %d frames per cel, cels %s'
                       % (r, wd(r), rom.b(14, r + 2, 0xC000), ' '.join('%02X' % v for v in cl_)))
            p += 2
    open(os.path.join(out, 'objects.txt'), 'w').write('\n'.join(txt) + '\n')

    n = sum(len(f) for _, _, f in os.walk(out))
    print('wrote %d files to %s' % (n, out))


if __name__ == '__main__':
    main()
