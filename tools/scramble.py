#!/usr/bin/env python3
"""Scramble the opcode bytes of a linked ROM, as the cartridge stores them.

    python3 tools/scramble.py ROM DBGFILE OUT

The source holds plain 6502.  The cartridge keeps every opcode byte with
bits 5 and 6 exchanged (the CPU swaps them back when it fetches an opcode),
so after linking, each instruction's first byte is swapped.  Instructions
are found through ld65's debug file (see opcode_offsets).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m6502 import OPS, swap56  # noqa: E402


MNEMONICS = {mn for mn, _ in OPS.values()}


def _fields(rest):
    f = {}
    for item in rest.split(','):
        k, _, v = item.partition('=')
        f[k] = v
    return f


def opcode_offsets(dbg):
    """File offsets of every instruction's first byte, from ld65's debug file.

    A source line counts as an instruction when it has exactly one span with
    no data type and its text (after an optional label) starts with a 6502
    mnemonic, so .byte/.word/.res lines are never touched."""
    base = os.path.dirname(os.path.abspath(dbg))
    segs, spans, files, lines = {}, {}, {}, []
    for line in open(dbg):
        kind, _, rest = line.rstrip('\n').partition('\t')
        f = _fields(rest)
        if kind == 'seg' and 'ooffs' in f:
            segs[int(f['id'])] = int(f['ooffs'])
        elif kind == 'span':
            spans[int(f['id'])] = f
        elif kind == 'file':
            files[int(f['id'])] = f['name'].strip('"')
        elif kind == 'line' and 'span' in f:
            lines.append(f)
    text = {}
    offs = []
    for f in lines:
        ids = f['span'].split('+')
        if len(ids) != 1 or f.get('type', '0') != '0':
            continue
        sp = spans[int(ids[0])]
        if 'type' in sp or int(sp['seg']) not in segs:
            continue
        fid = int(f['file'])
        if fid not in text:
            text[fid] = open(os.path.join(base, files[fid])).read().split('\n')
        src = text[fid][int(f['line']) - 1].split(';', 1)[0].strip()
        if ':' in src.split(' ', 1)[0]:
            src = src.split(':', 1)[1].strip()
        if src.split(' ', 1)[0].lower() not in MNEMONICS:
            continue
        offs.append(segs[int(sp['seg'])] + int(sp['start']))
    return sorted(set(offs))


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    data = bytearray(open(sys.argv[1], 'rb').read())
    for o in opcode_offsets(sys.argv[2]):
        data[o] = swap56(data[o])
    open(sys.argv[3], 'wb').write(data)


if __name__ == '__main__':
    main()
