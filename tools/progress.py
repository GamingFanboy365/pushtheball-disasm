#!/usr/bin/env python3
"""Measure how much of the game is identified and write it into README.md.

    python3 tools/progress.py [ROM] [--write]

Counts, from the traced disassembly and the annotation file:
  - code bytes found vs bytes in the code banks that are not fill
  - subroutines (JSR targets and annotated entry points) with a real name
  - jump/branch targets with a real name
  - data blocks described in the annotation file
  - RAM / register addresses used by the code that have a name
The figures go between the PROGRESS markers in README.md with --write.
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import annotations  # noqa: E402
import disasm  # noqa: E402

AUTO = re.compile(r'^(sub|loc|dat)_[0-9A-F_]+$')


def measure(rom_path, ann_path):
    rom = disasm.Rom(open(rom_path, 'rb').read())
    ann = annotations.parse(ann_path)
    d = disasm.Disassembler(rom, ann)
    d.trace()
    d.name_labels()
    code_banks = [b for b in range(rom.nbanks) if any(k == 'op' for k in d.kind[b])]
    code = sum(1 for b in code_banks for k in d.kind[b] if k in ('op', 'arg'))
    data = sum(1 for b in code_banks for k in d.kind[b] if k == 'data')
    subs, named_subs, locs, named_locs = set(), 0, set(), 0
    used_ram = set()
    for b in range(rom.nbanks):
        for off, (mn, mode, v) in d.insn[b].items():
            r = d.refs[b].get(off)
            if r and r[0] != 'sym':
                (subs if mn == 'jsr' else locs).add(r)
            elif v is not None and mode not in ('imm', 'rel', 'imp', 'acc') and v < 0x8000:
                used_ram.add(v)
        for addr in ann.banks[b]['code']:
            subs.add((b, addr))
    locs -= subs
    for (b, a) in subs:
        n = d.labels[b].get(a)
        named_subs += bool(n and not AUTO.match(n))
    for (b, a) in locs:
        n = d.labels[b].get(a)
        named_locs += bool(n and not AUTO.match(n))
    blocks = sum(len(ann.banks[b]['data']) for b in ann.banks)
    named_ram = sum(1 for a in used_ram if a in ann.ram)
    return {
        'code': code, 'data': data,
        'subs': len(subs), 'named_subs': named_subs,
        'locs': len(locs), 'named_locs': named_locs,
        'blocks': blocks,
        'ram': len(used_ram), 'named_ram': named_ram,
        'warnings': len(d.conflicts),
    }


def table(m):
    pct = lambda a, b: '%d%%' % (100 * a // b) if b else '-'
    rows = [
        ('Subroutines named', '%d / %d' % (m['named_subs'], m['subs']), pct(m['named_subs'], m['subs'])),
        ('Jump/branch targets named', '%d / %d' % (m['named_locs'], m['locs']), pct(m['named_locs'], m['locs'])),
        ('RAM/register addresses named', '%d / %d' % (m['named_ram'], m['ram']), pct(m['named_ram'], m['ram'])),
        ('Data blocks described', str(m['blocks']), ''),
        ('Code bytes traced (banks 04, 0E, 0F)', str(m['code']), ''),
        ('Tracing warnings', str(m['warnings']), ''),
    ]
    out = ['| Measure | Count | |', '|---|---|---|']
    out += ['| %s | %s | %s |' % r for r in rows]
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('rom', nargs='?', default=os.path.join(ROOT, 'ptb.nes'))
    ap.add_argument('--ann', default=os.path.join(ROOT, 'annotations', 'ptb.txt'))
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args()
    t = table(measure(a.rom, a.ann))
    print(t)
    if a.write:
        p = os.path.join(ROOT, 'README.md')
        s = open(p).read()
        s = re.sub(r'(<!-- PROGRESS START -->\n).*?(<!-- PROGRESS END -->)',
                   lambda m: m.group(1) + t + '\n' + m.group(2), s, flags=re.S)
        open(p, 'w').write(s)


if __name__ == '__main__':
    main()
