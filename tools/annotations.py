"""Reader for the annotation files in annotations/.

Format (one item per line, '#' starts a comment line, blank lines ignored):

    bank NN $XXXX [name]       start a ROM bank section: 8 KiB bank NN (hex)
                               runs at CPU address $XXXX
    code  $XXXX [name]         an instruction starts here (seeds tracing)
    label $XXXX name           name an address (code or data)
    bytes $XXXX[-$YYYY] [name] data, emitted as .byte (YYYY inclusive)
    words $XXXX-$YYYY [name]   data, 16-bit little-endian values
    addrs $XXXX-$YYYY [name]   table of 16-bit pointers; targets get labels
    codeptrs $XXXX-$YYYY [name] like addrs, and every target is code
    rts_ptrs $XXXX-$YYYY [name] pointer table for an RTS jump (target-1);
                               every target+1 is code
    lohi  $XXXX $YYYY N [name] [code]  split pointer tables: N low bytes at
                               XXXX, N high bytes at YYYY; 'code' marks
                               every target as code
    gfx   $XXXX-$YYYY [name]   graphics data (emitted as .byte, 16 per line)
    noreturn $XXXX             a routine that never returns to its caller
                               (e.g. it pops the return address); tracing
                               stops after a JSR to it
    ptr   $XXXX $TARGET        the 16-bit operand of the instruction at XXXX,
                               or the word at XXXX, refers to TARGET (used
                               when the bank of a banked target matters)
    hi    $XXXX sym            immediate operand at XXXX is >sym
    lo    $XXXX sym            immediate operand at XXXX is <sym
    ; $XXXX text               comment shown above the line at XXXX
    ;; $XXXX text              comment shown at the end of the line at XXXX

Global section (before any 'bank' line):

    ram $XXXX name [; comment]  name a RAM / register address
    window $8000 NN             which bank to assume for references from the
                                fixed banks into a switchable window

Names are checked to be unique when the source is generated.
"""
import re

_NUM = r'\$([0-9A-Fa-f]+)'


class Annotations:
    def __init__(self):
        self.ram = {}            # addr -> name
        self.ram_comments = {}   # addr -> text
        self.windows = {}        # cpu window base -> bank
        self.banks = {}          # bank -> dict
        self.order = []

    def bank(self, b):
        return self.banks[b]


def _new_bank(base, name):
    return {
        'base': base, 'name': name,
        'code': {}, 'labels': {}, 'data': [], 'ptr': {}, 'hilo': {},
        'pre': {}, 'eol': {}, 'noreturn': set(),
    }


def parse(path):
    a = Annotations()
    cur = None
    for lineno, raw in enumerate(open(path, encoding='utf-8'), 1):
        line = raw.rstrip('\n')
        s = line.strip()
        if not s or s.startswith('#'):
            continue
        try:
            if s.startswith(';;') or s.startswith(';'):
                kind = ';;' if s.startswith(';;') else ';'
                rest = s[len(kind):].strip()
                m = re.match(_NUM + r'\s?(.*)$', rest)
                addr = int(m.group(1), 16)
                text = m.group(2)
                tgt = cur['eol'] if kind == ';;' else cur['pre']
                if kind == ';':
                    tgt.setdefault(addr, []).append(text)
                else:
                    tgt[addr] = (tgt[addr] + ' ' + text) if addr in tgt else text
                continue
            comment = ''
            if ' ; ' in s:
                s, comment = s.split(' ; ', 1)
            f = s.split()
            k = f[0]
            if k == 'bank':
                b = int(f[1], 16)
                base = int(f[2].lstrip('$'), 16)
                cur = _new_bank(base, f[3] if len(f) > 3 else None)
                if b in a.banks:
                    raise ValueError('bank %02X defined twice' % b)
                a.banks[b] = cur
                a.order.append(b)
            elif k == 'ram':
                addr = int(f[1].lstrip('$'), 16)
                a.ram[addr] = f[2]
                if comment:
                    a.ram_comments[addr] = comment
            elif k == 'window':
                a.windows[int(f[1].lstrip('$'), 16)] = int(f[2], 16)
            elif k in ('code', 'label'):
                addr = int(f[1].lstrip('$'), 16)
                name = f[2] if len(f) > 2 else None
                if k == 'code':
                    cur['code'][addr] = name
                if name:
                    cur['labels'][addr] = name
                if comment:
                    cur['pre'].setdefault(addr, []).append(comment)
            elif k in ('bytes', 'words', 'addrs', 'codeptrs', 'rts_ptrs', 'gfx'):
                rng = f[1].split('-')
                lo = int(rng[0].lstrip('$'), 16)
                hi = int(rng[1].lstrip('$'), 16) if len(rng) > 1 else lo
                name = f[2] if len(f) > 2 else None
                cur['data'].append((lo, hi, k, name))
                if name:
                    cur['labels'][lo] = name
                if comment:
                    cur['pre'].setdefault(lo, []).append(comment)
            elif k == 'lohi':
                lo = int(f[1].lstrip('$'), 16)
                hi = int(f[2].lstrip('$'), 16)
                n = int(f[3])
                rest = f[4:]
                is_code = 'code' in rest
                names = [x for x in rest if x != 'code']
                cur['data'].append((lo, lo + n - 1, 'lotab', (hi, is_code)))
                cur['data'].append((hi, hi + n - 1, 'hitab', (lo, is_code)))
                if names:
                    cur['labels'][lo] = names[0] + '_lo'
                    cur['labels'][hi] = names[0] + '_hi'
                if comment:
                    cur['pre'].setdefault(lo, []).append(comment)
            elif k == 'noreturn':
                cur['noreturn'].add(int(f[1].lstrip('$'), 16))
                if len(f) > 2:
                    cur['labels'][int(f[1].lstrip('$'), 16)] = f[2]
            elif k == 'ptr':
                cur['ptr'][int(f[1].lstrip('$'), 16)] = f[2]
            elif k in ('hi', 'lo'):
                cur['hilo'][int(f[1].lstrip('$'), 16)] = (k, f[2])
            else:
                raise ValueError('unknown keyword %r' % k)
        except (IndexError, ValueError, AttributeError, TypeError) as e:
            raise SystemExit('%s:%d: %s\n  %s' % (path, lineno, e, line))
    return a
