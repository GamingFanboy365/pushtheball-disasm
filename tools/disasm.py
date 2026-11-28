#!/usr/bin/env python3
"""Generate ca65 source for a OneBus ROM from the annotation file.

    python3 tools/disasm.py ROM ANNOTATIONS OUTDIR

The ROM is read only to produce the output in OUTDIR (build/ by default),
which is never committed.  Code is found by tracing from the vectors and
from the entry points in the annotation file; everything else is data.

Opcode bytes in the ROM are scrambled (bits 5 and 6 swapped, see
m6502.swap56); the source shows the real instructions and the build
scrambles them again (tools/scramble.py).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import m6502  # noqa: E402
import annotations  # noqa: E402

BANK = 0x2000
FIXED_FROM = 0xC000


class Rom:
    def __init__(self, data):
        if data[:4] != b'NES\x1a':
            raise SystemExit('not an iNES file')
        self.header = data[:16]
        prg = data[4] * 0x4000
        self.prg = data[16:16 + prg]
        self.rest = data[16 + prg:]
        self.nbanks = len(self.prg) // BANK


def hexw(v):
    return '$%04X' % v


def hexb(v):
    return '$%02X' % v


class Disassembler:
    def __init__(self, rom, ann, scrambled=True):
        self.rom = rom
        self.ann = ann
        self.scrambled = scrambled
        n = rom.nbanks
        for b in range(n):
            if b not in ann.banks:
                base = 0xE000 if b == n - 1 else 0xC000 if b == n - 2 else 0x8000
                ann.banks[b] = annotations._new_bank(base, None)
        self.fixed = [b for b in range(n) if ann.banks[b]['base'] >= FIXED_FROM]
        # per bank: offset -> 'op' | 'arg' | 'data'
        self.kind = {b: [None] * BANK for b in range(n)}
        self.insn = {b: {} for b in range(n)}    # offset -> (mn, mode, value)
        self.labels = {b: {} for b in range(n)}  # cpu addr -> name
        self.refs = {b: {} for b in range(n)}    # offset -> (bank, addr)
        self.datakind = {b: {} for b in range(n)}
        self.conflicts = []

    # -- address helpers --------------------------------------------------
    def base(self, b):
        return self.ann.banks[b]['base']

    def byte(self, b, off):
        return self.rom.prg[b * BANK + off]

    def resolve(self, from_bank, addr):
        """Which bank holds CPU address addr as seen from from_bank."""
        if addr < 0x8000:
            return None
        for b in self.fixed:
            if self.base(b) <= addr < self.base(b) + BANK:
                return b
        fb = self.base(from_bank)
        if fb <= addr < fb + BANK:
            return from_bank
        w = addr & 0xE000
        if w in self.ann.windows:
            return self.ann.windows[w]
        return None

    # -- tracing ---------------------------------------------------------
    def opcode(self, b, off):
        raw = self.byte(b, off)
        return m6502.swap56(raw) if self.scrambled else raw

    def trace(self):
        work = []
        n = self.rom.nbanks
        last = n - 1
        for vec in (0x1FFA, 0x1FFC, 0x1FFE):
            t = self.byte(last, vec) | self.byte(last, vec + 1) << 8
            tb = self.resolve(last, t)
            if tb is not None:
                work.append((tb, t, 'vec'))
        for b in range(n):
            bk = self.ann.banks[b]
            for addr in bk['code']:
                work.append((b, addr, 'ann'))
            for (lo, hi, k, extra) in bk['data']:
                self.mark_data(b, lo, hi, k, extra, work)
        while work:
            b, addr, why = work.pop()
            self.trace_from(b, addr, work)

    def mark_data(self, b, lo, hi, k, extra, work):
        base = self.base(b)
        for a in range(lo, hi + 1):
            off = a - base
            if not 0 <= off < BANK:
                raise SystemExit('bank %02X: data $%04X outside bank' % (b, a))
            if self.kind[b][off] not in (None, 'data'):
                self.conflicts.append((b, a, 'data over code'))
            self.kind[b][off] = 'data'
        self.datakind[b][lo - base] = (k, hi - base, extra)
        if k in ('addrs', 'codeptrs', 'rts_ptrs'):
            for a in range(lo, hi + 1, 2):
                off = a - base
                t = self.byte(b, off) | self.byte(b, off + 1) << 8
                t2 = t + 1 if k == 'rts_ptrs' else t
                tb = self.resolve(b, t2)
                if tb is not None:
                    self.refs[b][off] = (tb, t)
                    if k in ('codeptrs', 'rts_ptrs'):
                        work.append((tb, t2, 'ptr'))
        elif k == 'lotab':
            hi_addr, is_code = extra
            for i in range(hi - lo + 1):
                t = self.byte(b, lo - base + i) | self.byte(b, hi_addr - base + i) << 8
                tb = self.resolve(b, t)
                if tb is not None:
                    self.refs[b][lo - base + i] = (tb, t)
                    self.refs[b][hi_addr - base + i] = (tb, t)
                    if is_code:
                        work.append((tb, t, 'ptr'))

    def trace_from(self, b, addr, work):
        base = self.base(b)
        while True:
            off = addr - base
            if not 0 <= off < BANK:
                return
            k = self.kind[b][off]
            if k == 'op':
                return
            if k is not None:
                self.conflicts.append((b, addr, 'jump into %s' % k))
                return
            op = self.opcode(b, off)
            if op not in m6502.OPS:
                self.conflicts.append((b, addr, 'bad opcode %02X' % op))
                return
            mn, mode = m6502.OPS[op]
            n = m6502.MODES[mode][0]
            if off + n >= BANK:
                self.conflicts.append((b, addr, 'insn crosses bank end'))
                return
            if any(self.kind[b][off + i] is not None for i in range(1, n + 1)):
                self.conflicts.append((b, addr, 'operand overlaps'))
                return
            self.kind[b][off] = 'op'
            for i in range(1, n + 1):
                self.kind[b][off + i] = 'arg'
            if n == 1:
                v = self.byte(b, off + 1)
            elif n == 2:
                v = self.byte(b, off + 1) | self.byte(b, off + 2) << 8
            else:
                v = None
            if mode == 'rel':
                v = (addr + 2 + ((v ^ 0x80) - 0x80)) & 0xFFFF
            self.insn[b][off] = (mn, mode, v)
            # references
            if mode in ('abs', 'abx', 'aby', 'ind', 'rel'):
                ptr = self.ann.banks[b]['ptr'].get(addr)
                tb = self.resolve(b, v) if ptr is None else None
                if ptr is not None:
                    self.refs[b][off] = ('sym', ptr)
                elif tb is not None:
                    self.refs[b][off] = (tb, v)
                if mn in ('jsr', 'jmp') and mode == 'abs' or mode == 'rel':
                    if tb is not None:
                        work.append((tb, v, mn))
            if mn in m6502.ENDS_FLOW or mn == 'jmp':
                return
            if mn == 'jsr' and self.refs[b].get(off) and self.refs[b][off][0] != 'sym':
                tb, t = self.refs[b][off]
                if t in self.ann.banks[tb]['noreturn']:
                    return
            addr += 1 + n

    # -- naming ----------------------------------------------------------
    def name_labels(self):
        n = self.rom.nbanks
        taken = {}
        # annotated code entries without a name still get a label
        for b in range(n):
            for addr, name in self.ann.banks[b]['code'].items():
                if name is None and addr not in self.ann.banks[b]['labels']:
                    self.ann.banks[b]['labels'][addr] = (
                        'sub_%04X' % addr if b in self.fixed else 'sub_%02X_%04X' % (b, addr))
        # annotated names first
        for b in range(n):
            for addr, name in self.ann.banks[b]['labels'].items():
                if name in taken:
                    raise SystemExit('duplicate label %s' % name)
                taken[name] = (b, addr)
                self.labels[b][addr] = name
        for name in self.ann.ram.values():
            if name in taken:
                raise SystemExit('duplicate label %s' % name)
            taken[name] = None
        callers = {}
        for b in range(n):
            for off, (mn, mode, v) in self.insn[b].items():
                r = self.refs[b].get(off)
                if r and r[0] != 'sym':
                    callers.setdefault(r, set()).add(mn)
            for off, r in self.refs[b].items():
                if self.kind[b][off] == 'data':
                    callers.setdefault(r, set()).add('data')
        for (tb, t), mns in callers.items():
            if t in self.labels[tb]:
                continue
            off = t - self.base(tb)
            if not 0 <= off < BANK:
                continue
            if self.kind[tb][off] == 'arg' or self.inside_word(tb, off):
                continue  # inside an instruction or word: referenced by number
            if self.kind[tb][off] == 'op':
                prefix = 'sub' if 'jsr' in mns else 'loc'
            else:
                prefix = 'dat'
            if tb in self.fixed:
                name = '%s_%04X' % (prefix, t)
            else:
                name = '%s_%02X_%04X' % (prefix, tb, t)
            self.labels[tb][t] = name

    def inside_word(self, b, off):
        for lo, (k, end, extra) in self.datakind[b].items():
            if k in ('addrs', 'codeptrs', 'rts_ptrs', 'words') and lo < off <= end:
                return (off - lo) & 1 == 1
        return False

    def label_target(self, b, addr):
        """A label expression for (bank, addr), or None."""
        if addr in self.labels[b]:
            return self.labels[b][addr]
        # inside an instruction or data item: use nearest label + offset
        for d in (1, 2):
            if addr - d in self.labels[b] and \
                    self.kind[b][addr - d - self.base(b)] == 'op':
                return '%s+%d' % (self.labels[b][addr - d], d)
        return None

    def operand(self, b, off, mn, mode, v):
        r = self.refs[b].get(off)
        # a branch into another bank's segment cannot use a label: ca65
        # cannot compute a relative distance between two segments
        if r and not (mode == 'rel' and r[0] != b):
            if r[0] == 'sym':
                return r[1]
            tb, t = r
            name = self.label_target(tb, t)
            if name:
                return name
        if v is None:
            return None
        if mode == 'rel':
            d = v - (self.base(b) + off)
            if d >= 0x8000:
                d -= 0x10000
            elif d < -0x8000:
                d += 0x10000
            return '*%+d' % d
        if mode == 'imm':
            hl = self.ann.banks[b]['hilo'].get(self.base(b) + off)
            if hl:
                return ('<' if hl[0] == 'lo' else '>') + '(' + hl[1] + ')'
            return hexb(v)
        if mode in ('zp', 'zpx', 'zpy', 'izx', 'izy'):
            return self.ann.ram.get(v, hexb(v))
        name = self.ann.ram.get(v)
        if name is None:
            name = hexw(v)
        if v < 0x100 and mode in ('abs', 'abx', 'aby'):
            return 'a:' + name
        return name

    # -- output ----------------------------------------------------------
    def emit_bank(self, b):
        base = self.base(b)
        bk = self.ann.banks[b]
        out = []
        out.append('; ROM bank %02X (file offset $%05X), runs at $%04X'
                   % (b, 0x10 + b * BANK, base))
        out.append('.segment "BANK_%02X"' % b)
        out.append('')
        off = 0
        pending = []

        def flush():
            if pending:
                # group by 8
                for i in range(0, len(pending), 8):
                    out.append('    .byte ' + ','.join(hexb(x) for x in pending[i:i + 8]))
                pending.clear()

        while off < BANK:
            addr = base + off
            pre = bk['pre'].get(addr)
            lab = self.labels[b].get(addr)
            dk = self.datakind[b].get(off)
            if pre or lab or dk or self.kind[b][off] == 'op':
                flush()
            if pre:
                if lab or self.kind[b][off] == 'op':
                    out.append('')
                for c in pre:
                    out.append('; ' + c)
            if lab:
                out.append('%s:' % lab)
            eol = bk['eol'].get(addr)
            tail = ('  ; ' + eol) if eol else ''
            if self.kind[b][off] == 'op':
                mn, mode, v = self.insn[b][off]
                n = m6502.MODES[mode][0]
                opnd = self.operand(b, off, mn, mode, v)
                text = m6502.MODES[mode][1].format(m=mn, v=opnd)
                out.append('    %-30s; $%04X%s' % (text, addr, tail))
                # a label that points inside this instruction (code that
                # jumps into the middle of an instruction) is defined
                # relative to the PC after it
                for d in range(1, n + 1):
                    if addr + d in self.labels[b]:
                        out.append('%s = * - %d' % (self.labels[b][addr + d], n + 1 - d))
                off += 1 + n
                r = self.refs[b].get(off - 1 - n)
                stop = mn == 'jsr' and r and r[0] != 'sym' and \
                    r[1] in self.ann.banks[r[0]]['noreturn']
                if mn in m6502.ENDS_FLOW or mn == 'jmp' or stop:
                    out.append('')
                continue
            if dk:
                k, end, extra = dk
                off = self.emit_data(b, off, k, end, extra, out, tail)
                continue
            run = 1
            v = self.byte(b, off)
            while off + run < BANK and self.kind[b][off + run] is None and \
                    self.byte(b, off + run) == v and \
                    (base + off + run) not in self.labels[b] and \
                    (base + off + run) not in bk['pre'] and \
                    (base + off + run) not in bk['eol'] and \
                    (off + run) not in self.datakind[b]:
                run += 1
            if run >= 16 and not eol:
                flush()
                out.append('    .res %d, %s' % (run, hexb(v)))
                off += run
                continue
            pending.append(v)
            if eol:
                flush()
                out[-1] += tail
            off += 1
        flush()
        return out

    def emit_data(self, b, off, k, end, extra, out, tail):
        base = self.base(b)
        first = True

        def t():
            nonlocal first
            if first:
                first = False
                return tail
            return ''

        if k in ('addrs', 'codeptrs', 'rts_ptrs', 'words'):
            while off <= end:
                if off != base and first is False and (base + off) in self.labels[b]:
                    out.append('%s:' % self.labels[b][base + off])
                v = self.byte(b, off) | self.byte(b, off + 1) << 8
                r = self.refs[b].get(off)
                s = None
                if r:
                    s = self.label_target(r[0], r[1])
                ptr = self.ann.banks[b]['ptr'].get(base + off)
                if ptr:
                    s = ptr
                if s is None:
                    s = hexw(v)
                out.append('    .word %s%s' % (s, t()))
                off += 2
            return off
        if k in ('lotab', 'hitab'):
            vals = []
            while off <= end:
                r = self.refs[b].get(off)
                s = self.label_target(r[0], r[1]) if r else None
                if s:
                    vals.append(('<' if k == 'lotab' else '>') + s)
                else:
                    vals.append(hexb(self.byte(b, off)))
                off += 1
            for i in range(0, len(vals), 4):
                out.append('    .byte ' + ','.join(vals[i:i + 4]) + t())
            return off
        width = 16 if k == 'gfx' else 8
        line = []
        start = off
        while off <= end:
            if off != start and (base + off) in self.labels[b]:
                if line:
                    out.append('    .byte ' + ','.join(line) + t())
                    line = []
                out.append('%s:' % self.labels[b][base + off])
            line.append(hexb(self.byte(b, off)))
            off += 1
            if len(line) == width:
                out.append('    .byte ' + ','.join(line) + t())
                line = []
        if line:
            out.append('    .byte ' + ','.join(line) + t())
        return off


def write_outputs(rom, ann, outdir, scrambled=True):
    d = Disassembler(rom, ann, scrambled)
    d.trace()
    d.name_labels()
    os.makedirs(outdir, exist_ok=True)
    n = rom.nbanks
    # header: copied from the ROM at build time (generated, not committed)
    with open(os.path.join(outdir, 'header.s'), 'w') as f:
        f.write('; iNES header of the input ROM\n.segment "HEADER"\n')
        f.write('    .byte ' + ','.join(hexb(x) for x in rom.header) + '\n')
    with open(os.path.join(outdir, 'ram.inc'), 'w') as f:
        f.write('; RAM and register names (from the annotation file)\n')
        for addr in sorted(ann.ram):
            c = ann.ram_comments.get(addr)
            f.write('%s = %s%s\n' % (ann.ram[addr], hexb(addr) if addr < 0x100 else hexw(addr),
                                      ('  ; ' + c) if c else ''))
    files = []
    for b in range(n):
        name = 'bank%02X.s' % b
        files.append(name)
        with open(os.path.join(outdir, name), 'w') as f:
            f.write('\n'.join(d.emit_bank(b)) + '\n')
    with open(os.path.join(outdir, 'main.s'), 'w') as f:
        f.write('; generated by tools/disasm.py\n.setcpu "6502"\n.include "ram.inc"\n'
                '.include "header.s"\n')
        for name in files:
            f.write('.include "%s"\n' % name)
        if rom.rest:
            f.write('.segment "TRAILER"\n    .incbin "trailer.bin"\n')
    if rom.rest:
        open(os.path.join(outdir, 'trailer.bin'), 'wb').write(rom.rest)
    with open(os.path.join(outdir, 'link.cfg'), 'w') as f:
        f.write('MEMORY {\n    HDR: start=0, size=16, fill=yes, file=%O;\n')
        for b in range(n):
            f.write('    B%02X: start=$%04X, size=$2000, fill=yes, file=%%O;\n' % (b, d.base(b)))
        if rom.rest:
            f.write('    TRL: start=0, size=$%X, file=%%O;\n' % len(rom.rest))
        f.write('}\nSEGMENTS {\n    HEADER: load=HDR;\n')
        for b in range(n):
            f.write('    BANK_%02X: load=B%02X;\n' % (b, b))
        if rom.rest:
            f.write('    TRAILER: load=TRL;\n')
        f.write('}\n')
    return d


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    rom = Rom(open(sys.argv[1], 'rb').read())
    ann = annotations.parse(sys.argv[2])
    d = write_outputs(rom, ann, sys.argv[3])
    for b, a, why in d.conflicts:
        print('warning: bank %02X $%04X: %s' % (b, a, why), file=sys.stderr)


if __name__ == '__main__':
    main()
