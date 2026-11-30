#!/usr/bin/env python3
"""Build IPS patches for Push the Ball.

    python3 tools/make_ips.py ptb.nes [--out build/patches]

Writes, for each patch below, one IPS file for the original OneBus ROM and
one for the MMC3 conversion (build it first with tools/convert_mmc3.py; the
patch is skipped if that ROM is missing).  An IPS file holds only the
changed bytes, so the patches can be shared without the game.

Patches
-------
choose_opponent
    The game has three opponents (object types 8, 9 and 10, chosen by
    $05D2) but only reaches the second and third by winning.  This patch
    lets you start against any of them: hold Left (second opponent) or
    Right (third) when a game starts (power-on, reset, or after a lost
    match); hold nothing for the first.  Winning still moves on to the next
    opponent as before.

    How: sub-state $44 (play_substate_table entry 4, $D845) starts with
    JSR $DA9A, which clears $05D2 among other things.  That JSR is pointed
    at new code in the unused zero fill of bank 0F ($FF00), which calls
    $DA9A and then stores the choice in $05D2.  On the OneBus ROM the new
    opcodes are stored scrambled (bits 5/6 swapped) like the rest of the
    program.
"""
import argparse
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import m6502  # noqa: E402
import miniasm  # noqa: E402

ONEBUS_SHA1 = '99443e0c5ea14358dad635cfe4a120b98aee2777'
BANK = 0x2000


def file_offset(bank, addr, base):
    return 0x10 + bank * BANK + addr - base


def scramble_code(blob):
    """Swap bits 5/6 of every opcode in a straight run of instructions."""
    out = bytearray(blob)
    i = 0
    while i < len(out):
        op = out[i]
        out[i] = m6502.swap56(op)
        i += m6502.length(op)
    return bytes(out)


PATCHES = {
    'choose_opponent': {
        'code_at': (15, 0xFF00, 0xE000),
        'code': """
choose_opponent:
    jsr $DA9A           ; what sub-state $44 did first: clear the play state
    ldy #$00
    lda $36             ; pad1_held
    and #$02            ; Left
    beq no_left
    ldy #$01
no_left:
    lda $36
    and #$01            ; Right
    beq no_right
    ldy #$02
no_right:
    sty $05D2           ; opponent index read by the spawner at $DB09
    rts
""",
        'hooks': [((14, 0xD845, 0xC000), 'jsr choose_opponent')],
    },
}


def ips(changes):
    """changes: list of (file offset, bytes)."""
    out = bytearray(b'PATCH')
    for off, data in sorted(changes):
        for i in range(0, len(data), 0xFFFF):
            chunk = data[i:i + 0xFFFF]
            o = off + i
            out += bytes([o >> 16 & 0xFF, o >> 8 & 0xFF, o & 0xFF, len(chunk) >> 8, len(chunk) & 0xFF]) + chunk
    return bytes(out + b'EOF')


def apply_ips(rom, patch):
    rom = bytearray(rom)
    p = 5
    while patch[p:p + 3] != b'EOF':
        o = patch[p] << 16 | patch[p + 1] << 8 | patch[p + 2]
        n = patch[p + 3] << 8 | patch[p + 4]
        rom[o:o + n] = patch[p + 5:p + 5 + n]
        p += 5 + n
    return bytes(rom)


def build(name, spec, rom, scrambled):
    bank, addr, base = spec['code_at']
    blob, syms = miniasm.assemble(spec['code'], addr)
    o = file_offset(bank, addr, base)
    if any(rom[o:o + len(blob)]):
        raise SystemExit('%s: target area $%04X is not empty' % (name, addr))
    changes = [(o, scramble_code(blob) if scrambled else blob)]
    for (hb, ha, hbase), text in spec['hooks']:
        code, _ = miniasm.assemble(text, ha, syms)
        ho = file_offset(hb, ha, hbase)
        old = rom[ho]
        expect = code[0]
        if (m6502.swap56(old) if scrambled else old) != expect:
            raise SystemExit('%s: unexpected instruction at $%04X' % (name, ha))
        changes.append((ho, scramble_code(code) if scrambled else code))
    return ips(changes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('rom')
    ap.add_argument('--mmc3', default=os.path.join(ROOT, 'build', 'ptb_mmc3.nes'))
    ap.add_argument('--out', default=os.path.join(ROOT, 'build', 'patches'))
    a = ap.parse_args()
    rom = open(a.rom, 'rb').read()
    if hashlib.sha1(rom).hexdigest() != ONEBUS_SHA1:
        raise SystemExit('unexpected input ROM; expected SHA-1 %s' % ONEBUS_SHA1)
    os.makedirs(a.out, exist_ok=True)
    targets = [('onebus', rom, True)]
    if os.path.exists(a.mmc3):
        targets.append(('mmc3', open(a.mmc3, 'rb').read(), False))
    for name, spec in PATCHES.items():
        for kind, base_rom, scrambled in targets:
            p = build(name, spec, base_rom, scrambled)
            path = os.path.join(a.out, '%s_%s.ips' % (name, kind))
            open(path, 'wb').write(p)
            patched = apply_ips(base_rom, p)
            print('%s: %d bytes, patched ROM SHA-1 %s' % (path, len(p), hashlib.sha1(patched).hexdigest()))


if __name__ == '__main__':
    main()
