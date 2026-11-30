#!/usr/bin/env python3
"""Convert Push the Ball from its OneBus (VT03) cartridge to an MMC3 NES ROM.

    python3 tools/convert_mmc3.py ptb.nes [-o build/ptb_mmc3.nes] [--report]

Bring your own ROM: the input must be the dump this project disassembles
(SHA-1 checked).  The output runs on a stock NES / Famicom with an MMC3
board (TKROM-style: 128 KiB PRG, 16 KiB CHR-ROM, 8 KiB PRG-RAM).

What it does, all derived from the input ROM and annotations/ptb.txt:

1. Opcodes.  The cartridge stores every opcode with bits 5 and 6 swapped
   and the OneBus CPU swaps them back; a stock 2A03 does not, so every
   instruction found by the disassembly is written out plainly.
2. Banking.  OneBus and MMC3 bank the same way here: 8 KiB PRG at $8000 and
   $A000 with $C000-$FFFF fixed to the last two banks, and CHR in two 2 KiB
   + four 1 KiB banks.  The register writes are moved to MMC3's $8000/$8001,
   mirroring to $A000 and the (unused) scanline IRQ to $C000-$E001.
3. Graphics.  The game draws everything with 16-colour tiles.  Each tile is
   re-encoded as a 4-colour NES tile:
   - background: every 16x16 area of the playfield uses at most three
     colours besides black, so each colour gets one fixed slot (1-3) and the
     areas share four NES palettes; the nametables' attribute bytes are
     rewritten to pick them.  No colours are lost.
   - sprites: each 8x16 sprite gets the NES sprite palette that matches its
     colours best, written into the attribute byte of every sprite entry in
     the cel data.  Sprites that use more than three colours lose the
     difference (nearest colour).
4. Palette.  The game keeps a 128-byte VT palette at $0400 and sends it with
   the VT's DMA-to-$2007 feature.  A replacement routine sends the 32 NES
   palette bytes, each taken from the VT entry chosen in step 3, so the
   game's own palette changes still show.
5. Leftover VT-only writes ($2010 video mode, $2018/$201A outer CHR bank,
   $4034 DMA control, $410B PRG mode) become NOPs: on a NES, $2010-$201F
   are mirrors of the PPU registers and must not be written.

New code goes in the unused zero-filled area at the end of bank 0F.
"""
import argparse
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import annotations  # noqa: E402
import disasm  # noqa: E402
import m6502  # noqa: E402
import miniasm  # noqa: E402
from nescolor import nes_rgb  # noqa: E402
import vtgfx  # noqa: E402

INPUT_SHA1 = '99443e0c5ea14358dad635cfe4a120b98aee2777'
BANK = 0x2000

# RAM the game never uses (only cleared at boot)
MMC3_SEL = 0x07F0       # last value written to $8000
NMI_SAVED_SEL = 0x07F1  # MMC3_SEL on NMI entry
PAL_COUNT = 0x07F2      # loop counter for the palette upload
FREE_START, FREE_END = 0xFA00, 0xFFD3   # inclusive; zero fill in bank 0F

CEL_BANK = 0x0B          # bank whose $8A00 table lists every cel
SCREEN_HEADER = 0xC003   # bank 0E
NT_ROM = [(4, 0x8000), (4, 0x8400)]  # raw nametables (bank, address)
BG_BANKS = range(12, 16)            # 1 KiB CHR banks used by the playfield
SPRITE_BANKS = range(0, 12)
OBJ_TYPES = 0xC900                  # bank 0E: object type table
NUM_TYPES = 14
OPPONENT_TYPES = (8, 9, 10)         # Nerual, Lexan, Skip (by opponent_index)
OPPONENT_INDEX = 0x05D2
SHARED_SPRITE_PALETTES = 2          # palettes 0-1 for everything, 2-3 per opponent
# code left unreachable by the JMPs patched over the start of a routine,
# plus the launcher stub (its $41xx writes do nothing on a NES)
DEAD_AFTER_PATCH = [(0xE152, 0xE1A3), (0xE234, 0xE237), (0xE23B, 0xE23E),
                    (0xE242, 0xE25D), (0xE075, 0xE0A0)]


def dist(a, b):
    ra, rb = nes_rgb(a), nes_rgb(b)
    return sum((x - y) ** 2 for x, y in zip(ra, rb))


def black(c):
    return (c & 0x0F) >= 0x0D and c not in (0x2D, 0x3D) or c == 0x1D


class Converter:
    def __init__(self, data, ann_path):
        self.src = data
        self.rom = disasm.Rom(data)
        self.prg = bytearray(self.rom.prg)
        self.ann = annotations.parse(ann_path)
        self.chr = bytearray(16 * 1024)
        self.report = []
        self.see_through_black = True

    def off(self, bank, addr):
        base = self.dis.base(bank)
        return bank * BANK + addr - base

    def rd(self, bank, addr):
        return self.prg[self.off(bank, addr)]

    def rdw(self, bank, addr):
        return self.rd(bank, addr) | self.rd(bank, addr + 1) << 8

    # -- 1. opcodes ------------------------------------------------------
    def decrypt(self):
        self.dis = disasm.Disassembler(self.rom, self.ann)
        self.dis.trace()
        n = 0
        for b, kinds in self.dis.kind.items():
            for o, k in enumerate(kinds):
                if k == 'op':
                    self.prg[b * BANK + o] = m6502.swap56(self.prg[b * BANK + o])
                    n += 1
        self.report.append('opcodes decrypted: %d' % n)

    # -- 3. graphics -----------------------------------------------------
    def vt_palette(self):
        ptr = self.rdw(14, SCREEN_HEADER + 10)
        pal = [0] * 128
        p = ptr
        for row in (0x00, 0x20, 0x40, 0x60):
            for i in range(16):
                pal[row + i] = self.rd(14, p)
                p += 2
        for i in (0x08, 0x10, 0x18):
            pal[i] = pal[0]
        self.vtpal = pal
        # sprite palette: what the cels load (first palette of cel 0)
        cel0 = self.rdw(CEL_BANK, 0x8A00)
        sp = self.rdw(CEL_BANK, cel0 + 2)
        self.sprpal = [self.rd(CEL_BANK, sp + v) for v in range(16)]

    def bg(self):
        vt = self.vtpal
        backdrop = vt[0]
        colour = lambda v: vt[vtgfx.pal_index(v, 0, False)]
        tiles = {}  # tile number -> 8x8 pixels (PPU $0000-$0FFF)
        banks = [12, 13, 14, 15, 0, 0, 0, 0]
        for t in range(256):
            tiles[t] = vtgfx.tile16(self.rom.prg, vtgfx.chr_tile_offset(banks, t))

        def cset(t):
            return {colour(p) for r in tiles[t] for p in r if p and colour(p) != backdrop}

        nts = [bytes(self.prg[self.off(b, a):self.off(b, a) + 0x400]) for b, a in NT_ROM]
        # colour conflicts: colours that share a 16x16 area or a tile
        groups = []
        for nt in nts:
            for by in range(15):
                for bx in range(16):
                    s = set()
                    for ty in (2 * by, 2 * by + 1):
                        for tx in (2 * bx, 2 * bx + 1):
                            if ty < 30:
                                s |= cset(nt[ty * 32 + tx])
                    groups.append(s)
        cols = sorted({c for g in groups for c in g})
        adj = {c: set() for c in cols}
        for g in groups:
            for a in g:
                adj[a] |= g - {a}
        slot = {}

        def colour_graph(i):
            if i == len(cols):
                return True
            c = cols[i]
            for s in (1, 2, 3):
                if all(slot.get(n) != s for n in adj[c]):
                    slot[c] = s
                    if colour_graph(i + 1):
                        return True
                    del slot[c]
            return False

        if not colour_graph(0):
            raise SystemExit('background colours do not fit three slots')
        # palettes: merge area colour sets whose slots agree
        pals = []
        area_pal = []
        for g in groups:
            want = {slot[c]: c for c in g}
            for i, p in enumerate(pals):
                if all(p.get(s, c) == c for s, c in want.items()):
                    p.update(want)
                    area_pal.append(i)
                    break
            else:
                pals.append(dict(want))
                area_pal.append(len(pals) - 1)
        if len(pals) > 4:
            raise SystemExit('background needs %d palettes' % len(pals))
        while len(pals) < 4:
            pals.append({})
        self.report.append('background: %d colours, slots %s, %d palettes'
                           % (len(cols), ' '.join('%02X:%d' % (c, slot[c]) for c in cols),
                              len([p for p in pals if p])))
        # rewrite attribute tables
        for n, (b, a) in enumerate(NT_ROM):
            base = self.off(b, a)
            for ay in range(8):
                for ax in range(8):
                    v = 0
                    for q, (dy, dx) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
                        by, bx = ay * 2 + dy, ax * 2 + dx
                        if by < 15:
                            v |= area_pal[n * 240 + by * 16 + bx] << (2 * q)
                    self.prg[base + 0x3C0 + ay * 8 + ax] = v
        # tiles: slot by colour, nearest slot for colours outside the map
        for bank in BG_BANKS:
            for t in range(64):
                px = vtgfx.tile16(self.rom.prg, bank * 0x800 + t * 32)
                rows = []
                for r in px:
                    row = []
                    for p in r:
                        c = colour(p)
                        if p == 0 or c == backdrop:
                            row.append(0)
                        elif c in slot:
                            row.append(slot[c])
                        else:
                            row.append(min(slot, key=lambda k: dist(k, c)) and
                                       slot[min(slot, key=lambda k: dist(k, c))])
                    rows.append(row)
                self.chr[bank * 0x400 + t * 16:bank * 0x400 + t * 16 + 16] = vtgfx.encode2(rows)
        # palette map: NES BG entry -> VT palette index
        first_idx = {}
        for v in range(1, 16):
            first_idx.setdefault(colour(v), vtgfx.pal_index(v, 0, False))
        self.palmap = [0] * 32
        for p in range(4):
            for s in (1, 2, 3):
                c = pals[p].get(s)
                self.palmap[p * 4 + s] = first_idx[c] if c is not None else 0

    def type_cels(self, t):
        """Cels named by the step records of object type t."""
        anims = self.rdw(14, self.rdw(14, OBJ_TYPES + 2 * t))
        steps = self.rdw(14, anims)
        cels, p, lim = set(), steps, 0x10000
        while p < lim:
            r = self.rdw(14, p)
            lim = min(lim, r if r > p else lim)
            # the cel list runs from byte 8 to the update routine that
            # follows the record; the cel count byte does not limit it,
            # because some update routines set the cel index directly
            h = self.rdw(14, r)
            n = h - (r + 8) if r + 8 < h <= r + 8 + 32 else self.rd(14, r + 3)
            cels |= {self.rd(14, r + 8 + k) for k in range(n)}
            p += 2
        cels.discard(0xFF)
        return cels

    def sprites(self):
        sp = self.sprpal
        cel_tab = 0x8A00
        ncel = (self.rdw(CEL_BANK, cel_tab) - cel_tab) // 2
        entries = []   # (rom offset of attribute byte, bank, tile)
        for i in range(ncel):
            c = self.rdw(CEL_BANK, cel_tab + 2 * i)
            bank = self.rdw(CEL_BANK, c) >> 6
            n = self.rd(CEL_BANK, c + 0x13)
            for s in range(n):
                e = c + 0x14 + 4 * s
                t = self.rd(CEL_BANK, e + 2)
                entries.append((self.off(CEL_BANK, e + 3), bank + (t >> 6), t & 0x3E, i))
        pairs = sorted({(b, t) for _, b, t, _ in entries})
        pix = {}
        for b, t in pairs:
            a = vtgfx.tile16(self.rom.prg, b * 0x800 + t * 32)
            z = vtgfx.tile16(self.rom.prg, b * 0x800 + (t + 1) * 32)
            pix[(b, t)] = a + z
        # colour usage per pair (by colour value; pixel 0 is transparent)
        use = {}
        for k, rows in pix.items():
            cnt = {}
            for r in rows:
                for p in r:
                    if p:
                        cnt[sp[p]] = cnt.get(sp[p], 0) + 1
            use[k] = cnt
        # Who uses each pair: one of the opponents (only one is ever on the
        # table, so each gets its own palettes) or everything else.
        opp_cels = [self.type_cels(t) for t in OPPONENT_TYPES]
        other_cels = set()
        for t in range(NUM_TYPES):
            if t not in OPPONENT_TYPES:
                other_cels |= self.type_cels(t)
        users = {}
        for _, b, t, cel in entries:
            if cel in other_cels:
                users.setdefault((b, t), set()).add('shared')
            for k, cs in enumerate(opp_cels):
                if cel in cs:
                    users.setdefault((b, t), set()).add(k)
        bank_owner = {}
        for (b, t), u in users.items():
            for x in u:
                bank_owner.setdefault(b, set()).add(x)
        owner = {}
        for k in pairs:
            u = users.get(k) or bank_owner.get(k[0], {'shared'})  # unreferenced cels: by bank
            owner[k] = next(iter(u)) if len(u) == 1 else 'shared'
        nopp = len(OPPONENT_TYPES)

        import itertools

        # The opponents stand in front of the black doorway, where the
        # backdrop colour shows through transparent pixels.  Their black
        # pixels can therefore be left transparent instead of using one of
        # the sprite palette's three colours.
        backdrop = self.vtpal[0]
        see_through = self.see_through_black

        def cost(cnt, p, k=None):
            if not p:
                return float('inf')
            total = 0
            for c, n in cnt.items():
                if see_through and c == backdrop and k is not None and owner[k] != 'shared':
                    continue
                total += n * min(dist(c, q) for q in p)
            return total

        def fit(members, fallback):
            if not members:
                return fallback
            cand = sorted({c for k in members for c in use[k]})
            if see_through and all(owner[k] != 'shared' for k in members):
                cand = [c for c in cand if c != backdrop] or cand
            return list(min(itertools.combinations(cand, min(3, len(cand))),
                            key=lambda p: sum(cost(use[k], p, k) for k in members)))

        def seed(keys, n, drop=()):
            out = []
            for k in sorted(keys, key=lambda k: -sum(use[k].values())):
                key = sorted((c for c in use[k] if c not in drop), key=lambda c: -use[k][c])[:3]
                if key and all(set(key) != set(p) for p in out):
                    out.append(key)
                if len(out) == n:
                    break
            while len(out) < n:
                out.append(out[-1] if out else [0x0F])
            return out

        ns = SHARED_SPRITE_PALETTES
        shared = seed([k for k in pairs if owner[k] == 'shared'], ns)
        own = [seed([k for k in pairs if owner[k] == o], 4 - ns, (backdrop,) if see_through else ())
               for o in range(nopp)]

        def palset(o):
            return shared + (own[o] if o != 'shared' else [])

        for _ in range(30):
            choice = {}
            for k in pairs:
                ps = palset(owner[k])
                choice[k] = min(range(len(ps)), key=lambda i: cost(use[k], ps[i], k))
            new_shared = [fit([k for k in pairs if choice[k] == i], shared[i]) for i in range(ns)]
            new_own = [[fit([k for k in pairs if owner[k] == o and choice[k] == i], own[o][i - ns])
                        for i in range(ns, 4)] for o in range(nopp)]
            if new_shared == shared and new_own == own:
                break
            shared, own = new_shared, new_own
        lost = sum(1 for k in pairs if not (set(use[k]) - ({backdrop} if see_through and owner[k] != 'shared' else set()))
                   <= set(palset(owner[k])[choice[k]]))
        # encode the pairs
        for (b, t), p in choice.items():
            pal = palset(owner[(b, t)])[p]
            clear = see_through and owner[(b, t)] != 'shared' and backdrop not in pal
            for half in (0, 1):
                rows = []
                for r in pix[(b, t)][half * 8:half * 8 + 8]:
                    rows.append([0 if v == 0 or (clear and sp[v] == backdrop) else
                                 1 + min(range(len(pal)), key=lambda i: dist(pal[i], sp[v]))
                                 for v in r])
                o = b * 0x400 + (t + half) * 16
                self.chr[o:o + 16] = vtgfx.encode2(rows)
        # every other sprite tile: nearest colour in palette 0
        done = {(b, t + h) for b, t in choice for h in (0, 1)}
        for b in SPRITE_BANKS:
            for t in range(64):
                if (b, t) in done:
                    continue
                pal = shared[0]
                rows = [[0 if v == 0 else 1 + min(range(len(pal)), key=lambda i: dist(pal[i], sp[v]))
                         for v in r] for r in vtgfx.tile16(self.rom.prg, b * 0x800 + t * 32)]
                self.chr[b * 0x400 + t * 16:b * 0x400 + t * 16 + 16] = vtgfx.encode2(rows)
        # palette bits in every sprite entry
        for o, b, t, _ in entries:
            self.prg[o] = (self.prg[o] & 0xFC) | choice[(b, t)]
        # one 32-byte NES palette map per opponent: the background and the
        # shared sprite palettes are the same in all; the last sprite
        # palette(s) belong to that opponent
        first_idx = {}
        for v in range(1, 16):
            first_idx.setdefault(sp[v], vtgfx.pal_index(v, 0, True))
        bg = self.palmap[:16]
        self.palmap = []
        for o in range(nopp):
            m = bg + [0] * 16
            for p, pal in enumerate(palset(o)):
                for s_, c in enumerate(pal):
                    m[16 + p * 4 + 1 + s_] = first_idx[c]
            m[16] = m[0]
            self.palmap += m
        fmt = lambda p: ' '.join('%02X' % c for c in p)
        self.report.append('sprites: %d 8x16 tile pairs, %d approximated; shared palettes %s; per opponent %s'
                           % (len(pairs), lost, ' / '.join(fmt(p) for p in shared),
                              '; '.join('%d: %s' % (o, ' / '.join(fmt(p) for p in own[o])) for o in range(nopp))))

    # -- 2, 4, 5. code ---------------------------------------------------
    def patch(self, bank, addr, data):
        o = self.off(bank, addr)
        self.prg[o:o + len(data)] = data

    def code(self):
        F = 15
        free = FREE_START
        for a in range(FREE_START, FREE_END + 1):
            if self.rd(F, a) != 0:
                raise SystemExit('free area not empty at $%04X' % a)
        syms = {
            'MMC3_SEL': MMC3_SEL, 'NMI_SAVED_SEL': NMI_SAVED_SEL,
            'PAL_COUNT': PAL_COUNT, 'OPPONENT_INDEX': OPPONENT_INDEX,
            'prg_8000_bank_x2': 0x30, 'prg_a000_bank_x2': 0x31,
            'ppu_ctrl_shadow': 0x18, 'palette_buffer': 0x0400,
        }
        for i, n in enumerate(range(0x41, 0x47)):
            syms['chr%d' % i] = n
        pm = ','.join('$%02X' % v for v in self.palmap)
        src = """
mmc3_init:
    lda #$80
    sta $A001           ; PRG-RAM on
    lda #$00
    sta $E000           ; IRQ off
    sta $A000           ; vertical mirroring
    sta MMC3_SEL
    sta $8000           ; PRG mode 0, CHR mode 0
    sta $2000           ; what the replaced code did
    rts
set_prg_8000_mmc3:
    lda #$06
    sta MMC3_SEL
    sta $8000
    lda prg_8000_bank_x2
    lsr a
    sta $8001
    rts
set_prg_a000_mmc3:
    lda #$07
    sta MMC3_SEL
    sta $8000
    lda prg_a000_bank_x2
    lsr a
    sta $8001
    rts
write_chr_banks_mmc3:
    lda #$00
    sta $8000
    lda chr0
    sta $8001
    lda #$01
    sta $8000
    lda chr1
    sta $8001
    lda #$02
    sta $8000
    lda chr2
    sta $8001
    lda #$03
    sta $8000
    lda chr3
    sta $8001
    lda #$04
    sta $8000
    lda chr4
    sta $8001
    lda #$05
    sta $8000
    lda chr5
    sta $8001
    lda MMC3_SEL
    sta $8000
    rts
nmi_enter:
    lda MMC3_SEL
    sta NMI_SAVED_SEL
    jmp ($003C)
nmi_leave:
    jsr set_prg_8000_mmc3
    lda NMI_SAVED_SEL
    sta MMC3_SEL
    sta $8000
    rts
upload_palette_nes:
    lda ppu_ctrl_shadow
    and #$7B
    sta $2000
    lda #$3F
    sta $2006
    lda #$00
    sta $2006
    lda OPPONENT_INDEX  ; one 32-byte map per opponent
    cmp #$03
    bcc pal_opp_ok
    lda #$00
pal_opp_ok:
    asl a
    asl a
    asl a
    asl a
    asl a
    tax
    lda #$20
    sta PAL_COUNT
pal_loop:
    ldy palmap,x
    lda palette_buffer,y
    sta $2007
    inx
    dec PAL_COUNT
    bne pal_loop
    rts
palmap:
    .byte %s
""" % pm
        blob, s = miniasm.assemble(src, free, syms)
        if free + len(blob) - 1 > FREE_END:
            raise SystemExit('patch code does not fit')
        self.patch(F, free, blob)
        J = lambda target: miniasm.assemble('jmp $%04X' % target, 0)[0]
        JSR = lambda target: miniasm.assemble('jsr $%04X' % target, 0)[0]
        NOP3 = bytes([0xEA] * 3)
        STA = lambda target: miniasm.assemble('sta a:$%04X' % target, 0)[0]
        STAX = lambda target: miniasm.assemble('sta a:$%04X,x' % target, 0)[0]
        changes = [
            (F, 0xFFD5, JSR(s['mmc3_init']) + bytes([0xEA, 0xEA])),  # lda #0 / sta $2000
            (F, 0xFFF2, bytes([0xEA] * 5)),                         # lda #$0A / sta $410B
            (F, 0xE231, J(s['set_prg_8000_mmc3'])),
            (F, 0xE238, J(s['set_prg_a000_mmc3'])),
            (F, 0xE23F, J(s['write_chr_banks_mmc3'])),
            (F, 0xE151, J(s['upload_palette_nes'])),
            (F, 0xF923, JSR(s['nmi_enter'])),
            (F, 0xF936, JSR(s['nmi_leave'])),
            (F, 0xF98A, NOP3),                                      # sta $4034
            (F, 0xF9A3, STA(0xA000)), (14, 0xC14D, STA(0xA000)),    # mirroring
            (F, 0xF9A8, NOP3), (14, 0xC1B1, NOP3), (14, 0xC2C3, NOP3),  # $2010
            (F, 0xF9AD, NOP3), (14, 0xC205, NOP3), (F, 0xE098, NOP3),   # $2018
            (F, 0xE094, NOP3),                                      # $201A
            (F, 0xF7B2, STA(0xE000)), (F, 0xF9D8, STA(0xE000)), (F, 0xE01C, STA(0xE000)),
            (F, 0xE49D, STAX(0xE000)),                              # $4103,x -> $E000/$E001
            (F, 0xE495, STA(0xC000)), (F, 0xE498, STA(0xC001)),
        ]
        for b, a, data in changes:
            self.patch(b, a, data)
        self.check_no_vt_left()
        self.report.append('code: %d patches, %d bytes of new code at $%04X'
                           % (len(changes), len(blob), free))

    def check_no_vt_left(self):
        """Re-trace the patched program and make sure no reachable
        instruction still touches a OneBus-only register."""
        bad = []
        prg = bytes(self.prg)
        for b, insns in self.dis.insn.items():
            for off, (mn, mode, v) in insns.items():
                o = b * BANK + off
                op = prg[o]
                if op not in m6502.OPS or mode not in ('abs', 'abx', 'aby'):
                    continue
                if m6502.OPS[op][1] not in ('abs', 'abx', 'aby'):
                    continue
                val = prg[o + 1] | prg[o + 2] << 8
                if 0x2010 <= val <= 0x201F or 0x4020 <= val <= 0x41FF:
                    addr = self.dis.base(b) + off
                    if not (b == 15 and any(lo <= addr <= hi for lo, hi in DEAD_AFTER_PATCH)):
                        bad.append('%02X:$%04X %s $%04X' % (b, addr, m6502.OPS[op][0], val))
        if bad:
            raise SystemExit('OneBus register access left: ' + ', '.join(bad))

    def output(self):
        hdr = bytes([0x4E, 0x45, 0x53, 0x1A, len(self.prg) // 0x4000, len(self.chr) // 0x2000,
                     0x40, 0x00, 0x01, 0, 0, 0, 0, 0, 0, 0])
        return hdr + bytes(self.prg) + bytes(self.chr)

    def run(self):
        self.decrypt()
        self.vt_palette()
        self.bg()
        self.sprites()
        self.code()
        return self.output()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('rom')
    ap.add_argument('-o', '--out', default=os.path.join(ROOT, 'build', 'ptb_mmc3.nes'))
    ap.add_argument('--ann', default=os.path.join(ROOT, 'annotations', 'ptb.txt'))
    ap.add_argument('--report', action='store_true', help='print what was converted')
    ap.add_argument('--any-rom', action='store_true', help='skip the SHA-1 check')
    ap.add_argument('--opaque-black', action='store_true',
                    help="keep the opponents' black pixels as a palette colour")
    a = ap.parse_args()
    data = open(a.rom, 'rb').read()
    sha = hashlib.sha1(data).hexdigest()
    if sha != INPUT_SHA1 and not a.any_rom:
        raise SystemExit('unexpected input ROM (SHA-1 %s); expected %s' % (sha, INPUT_SHA1))
    c = Converter(data, a.ann)
    c.see_through_black = not a.opaque_black
    out = c.run()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    open(a.out, 'wb').write(out)
    print('wrote %s  (%d bytes, SHA-1 %s)' % (a.out, len(out), hashlib.sha1(out).hexdigest()))
    if a.report:
        for line in c.report:
            print('  ' + line)


if __name__ == '__main__':
    main()
