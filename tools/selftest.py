#!/usr/bin/env python3
"""ROM-free self-test: build synthetic random ROMs and check that
generate -> assemble -> link -> scramble gives back the exact input.

    python3 tools/selftest.py [--count N] [--seed S]

Each synthetic ROM is 128 KiB of random bytes with a header in the same
layout as the game's.  Its last banks hold random instruction streams
(scrambled like the cartridge's) with calls, jumps and branches between
them, so tracing, labels, overlaps and data fallbacks all get exercised.
Random annotation files are generated alongside.
"""
import argparse
import os
import random
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402
import m6502  # noqa: E402

OPS = sorted(m6502.OPS)


def synth(rng):
    hdr = bytes([0x4E, 0x45, 0x53, 0x1A, 8, 0, 0, 0x0B, 0xF1, 0, 7, 0, 0, 7, 0, 1])
    prg = bytearray(rng.getrandbits(8) for _ in range(0x20000))
    bases = {14: 0xC000, 15: 0xE000, 4: 0x8000, 5: 0xA000}
    entries = []
    for bank, base in bases.items():
        off = rng.randrange(0, 0x400)
        for _ in range(rng.randrange(5, 40)):
            start = off
            entries.append((bank, base + off))
            for _ in range(rng.randrange(1, 40)):
                op = rng.choice(OPS)
                mn, mode = m6502.OPS[op]
                n = m6502.MODES[mode][0]
                if off + 1 + n >= 0x1FF0:
                    break
                prg[bank * 0x2000 + off] = m6502.swap56(op)
                if mn in ('jsr', 'jmp') and mode == 'abs' and rng.random() < 0.8:
                    tb, ta = rng.choice(entries)
                    if tb in (14, 15) or tb == bank:
                        prg[bank * 0x2000 + off + 1] = ta & 0xFF
                        prg[bank * 0x2000 + off + 2] = ta >> 8
                if mode == 'rel' and rng.random() < 0.7:
                    prg[bank * 0x2000 + off + 1] = rng.randrange(0, 40)
                if mode in ('zp', 'zpx', 'zpy', 'izx', 'izy') or \
                        (mode in ('abs', 'abx', 'aby') and rng.random() < 0.1):
                    prg[bank * 0x2000 + off + 1] = rng.randrange(0, 0x100)
                    if mode in ('abs', 'abx', 'aby'):
                        prg[bank * 0x2000 + off + 2] = 0  # absolute form of a zp address
                off += 1 + n
            off += rng.randrange(0, 30)
            if off > 0x1E00:
                break
            del start
    # runs of fill bytes, which the generator writes with .res
    for bank in (4, 14, 15):
        at = bank * 0x2000 + rng.randrange(0x1C00, 0x1D00)
        fill = bytes([rng.choice((0, 0xFF))]) * rng.randrange(16, 200)
        prg[at:at + len(fill)] = fill
    # vectors in the last bank
    for v in (0x1FFA, 0x1FFC, 0x1FFE):
        b, a = rng.choice([e for e in entries if e[0] in (14, 15)])
        prg[15 * 0x2000 + v] = a & 0xFF
        prg[15 * 0x2000 + v + 1] = a >> 8
    ann = ['window $8000 04', '']
    ann.append('ram $0030 zp_test')
    ann.append('ram $2000 PPUCTRL_test')
    for bank, base in sorted(bases.items()):
        ann.append('bank %02X $%04X' % (bank, base))
        for b, a in entries:
            if b == bank and rng.random() < 0.3:
                ann.append('code $%04X' % a)
        lo = base + rng.randrange(0x1E00, 0x1F00)
        ann.append('bytes $%04X-$%04X' % (lo, lo + rng.randrange(0, 40)))
        w = base + 0x1F40
        ann.append('words $%04X-$%04X' % (w, w + 2 * rng.randrange(1, 8) - 1))
        ann.append('; $%04X a comment' % (base + 0x1F80))
    return hdr + bytes(prg), '\n'.join(ann) + '\n'


def check_miniasm(tmp):
    """The conversion patches are assembled by tools/miniasm.py; check it
    against ca65 on every documented opcode."""
    import subprocess
    import miniasm
    lines = ['start:']
    for op, (mn, mode) in sorted(m6502.OPS.items()):
        v = {'imp': '', 'acc': ' a', 'imm': ' #$12', 'zp': ' $34', 'zpx': ' $34,x',
             'zpy': ' $34,y', 'abs': ' $1234', 'abx': ' $1234,x', 'aby': ' $1234,y',
             'ind': ' ($1234)', 'izx': ' ($34,x)', 'izy': ' ($34),y', 'rel': ' b%02X' % op}[mode]
        if mode == 'rel':
            lines.append('b%02X:' % op)
        lines.append('    ' + mn + v)
    lines.append('    .byte $01, <start, >start')
    lines.append('    .word start')
    src = '\n'.join(lines) + '\n'
    mine, _ = miniasm.assemble(src, 0x8000)
    open(os.path.join(tmp, 'm.s'), 'w').write('.segment "CODE"\n' + src)
    open(os.path.join(tmp, 'm.cfg'), 'w').write(
        'MEMORY { M: start=$8000, size=$1000, file=%O; }\nSEGMENTS { CODE: load=M; }\n')
    subprocess.run(['ca65', 'm.s', '-o', 'm.o'], cwd=tmp, check=True)
    subprocess.run(['ld65', '-C', 'm.cfg', '-o', 'm.bin', 'm.o'], cwd=tmp, check=True)
    ref = open(os.path.join(tmp, 'm.bin'), 'rb').read()
    ok = mine == ref
    print('miniasm matches ca65 on %d opcodes: %s' % (len(m6502.OPS), 'ok' if ok else 'FAIL'))
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--count', type=int, default=10)
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    fails = 0
    with tempfile.TemporaryDirectory(prefix='ptb_selftest_') as tmp:
        fails += not check_miniasm(tmp)
        for i in range(a.count):
            rng = random.Random(a.seed * 1000 + i)
            rom, ann = synth(rng)
            rp = os.path.join(tmp, 'r%d.nes' % i)
            ap_ = os.path.join(tmp, 'r%d.txt' % i)
            open(rp, 'wb').write(rom)
            open(ap_, 'w').write(ann)
            ok, d = build.build(rp, os.path.join(tmp, 'b%d' % i), ap_, quiet=True)
            ncode = sum(1 for b in d.kind.values() for k in b if k == 'op')
            print('synthetic ROM %2d: %s (%d instructions traced, %d warnings)'
                  % (i, 'ok' if ok else 'FAIL', ncode, len(d.conflicts)))
            fails += not ok
    if fails:
        raise SystemExit('%d of %d synthetic ROMs did not round-trip' % (fails, a.count))
    print('all %d synthetic ROMs round-trip byte-identically' % a.count)


if __name__ == '__main__':
    main()
