#!/usr/bin/env python3
"""Scramble the opcode bytes of a linked ROM, as the cartridge stores them.

    python3 tools/scramble.py ROM DBGFILE OUT

The source holds plain 6502.  The cartridge keeps every opcode byte with
bits 5 and 6 exchanged (the CPU swaps them back when it fetches an opcode),
so after linking, each instruction's first byte is swapped.  Instructions
are found in ld65's debug file: a span with no 'type' is an instruction,
while .byte/.word data carries a type.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m6502 import swap56  # noqa: E402


def parse_dbg(path):
    segs, spans, typed = {}, [], set()
    for line in open(path):
        kind, _, rest = line.rstrip('\n').partition('\t')
        f = {}
        for item in rest.split(','):
            k, _, v = item.partition('=')
            f[k] = v
        if kind == 'seg' and 'ooffs' in f:
            segs[int(f['id'])] = int(f['ooffs'])
        elif kind == 'span':
            spans.append(f)
        elif kind == 'line':
            pass
    return segs, spans


def opcode_offsets(dbg):
    segs, spans = parse_dbg(dbg)
    # A span covering a whole scope (or a .include) also has no type; keep
    # only spans referenced by a line record whose span list has one entry.
    line_spans = set()
    for line in open(dbg):
        if line.startswith('line\t'):
            for item in line.rstrip('\n').split('\t', 1)[1].split(','):
                if item.startswith('span='):
                    ids = item[5:].split('+')
                    if len(ids) == 1:
                        line_spans.add(int(ids[0]))
    offs = []
    for sp in spans:
        if 'type' in sp:
            continue
        sid = int(sp['id'])
        if sid not in line_spans:
            continue
        seg = int(sp['seg'])
        if seg not in segs:
            continue
        offs.append(segs[seg] + int(sp['start']))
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
