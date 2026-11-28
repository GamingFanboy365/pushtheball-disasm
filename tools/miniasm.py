"""A very small two-pass 6502 assembler for the conversion patches.

Accepts one instruction per line in ca65-like syntax:

    label:
        lda #$06            ; comment
        sta $8000
        lda table,x
        jmp (vec)
        bne label
        .byte $01, $02, sym
        .word sym

Operands may be numbers ($hex, %bin, decimal), symbols, '<sym'/'>sym'
and 'sym+N'.  Zero-page addressing is used when the value fits in a byte
and the mnemonic has a zero-page form; write 'a:' before the operand to
force absolute addressing.
"""
import re

from m6502 import OPS

_OPCODE = {(mn, mode): op for op, (mn, mode) in OPS.items()}


def _num(tok, syms):
    tok = tok.strip()
    lo = hi = False
    if tok.startswith('<'):
        lo, tok = True, tok[1:]
    elif tok.startswith('>'):
        hi, tok = True, tok[1:]
    total = 0
    for part in re.split(r'(?=[+-])', tok):
        part = part.strip()
        if not part:
            continue
        sign = -1 if part.startswith('-') else 1
        part = part.lstrip('+-').strip()
        if part.startswith('$'):
            v = int(part[1:], 16)
        elif part.startswith('%'):
            v = int(part[1:], 2)
        elif part[0].isdigit():
            v = int(part)
        else:
            if part not in syms:
                raise KeyError(part)
            v = syms[part]
        total += sign * v
    if lo:
        total &= 0xFF
    if hi:
        total = (total >> 8) & 0xFF
    return total


def assemble(text, org, syms=None):
    """Return (bytes, symbols).  syms holds outside symbols."""
    syms = dict(syms or {})
    lines = []
    for raw in text.split('\n'):
        s = raw.split(';', 1)[0].strip()
        if not s:
            continue
        while ':' in s.split(' ', 1)[0] and not s.startswith('.'):
            lab, s = s.split(':', 1)
            lines.append(('label', lab.strip()))
            s = s.strip()
        if s:
            lines.append(('stmt', s))
    out = b''
    for pass_ in (1, 2):
        pc = org
        out = bytearray()
        for kind, s in lines:
            if kind == 'label':
                syms[s] = pc
                continue
            parts = s.split(None, 1)
            mn = parts[0].lower()
            arg = parts[1].strip() if len(parts) > 1 else ''
            if mn in ('.byte', '.word'):
                for item in arg.split(','):
                    try:
                        v = _num(item, syms)
                    except KeyError:
                        if pass_ == 2:
                            raise
                        v = 0
                    if mn == '.byte':
                        out.append(v & 0xFF)
                    else:
                        out += bytes([v & 0xFF, (v >> 8) & 0xFF])
                pc = org + len(out)
                continue
            force_abs = False
            if arg.lower() == 'a' or arg == '':
                mode, v = ('acc' if arg else 'imp'), None
                if (mn, mode) not in _OPCODE:
                    mode = 'imp'
            elif arg.startswith('#'):
                mode, v = 'imm', arg[1:]
            elif arg.startswith('('):
                if arg.endswith(',x)'):
                    mode, v = 'izx', arg[1:-3]
                elif arg.endswith('),y'):
                    mode, v = 'izy', arg[1:-3]
                else:
                    mode, v = 'ind', arg[1:-1]
            else:
                idx = ''
                if arg.endswith(',x') or arg.endswith(',y'):
                    idx, arg = arg[-1], arg[:-2]
                if arg.startswith('a:'):
                    force_abs, arg = True, arg[2:]
                v = arg
                mode = {'': 'abs', 'x': 'abx', 'y': 'aby'}[idx]
            val = None
            if v is not None:
                try:
                    val = _num(v, syms)
                except KeyError:
                    if pass_ == 2:
                        raise
                    val = 0xFFFF  # unknown in pass 1: assume absolute
            if (mn, 'rel') in _OPCODE:
                mode = 'rel'
            if mode in ('abs', 'abx', 'aby') and not force_abs and val is not None and val < 0x100:
                zp = {'abs': 'zp', 'abx': 'zpx', 'aby': 'zpy'}[mode]
                if (mn, zp) in _OPCODE:
                    mode = zp
            if (mn, mode) not in _OPCODE:
                raise ValueError('cannot assemble %r' % s)
            out.append(_OPCODE[(mn, mode)])
            if mode == 'rel':
                d = val - (pc + 2)
                if pass_ == 2 and not -128 <= d <= 127:
                    raise ValueError('branch out of range: %r' % s)
                out.append(d & 0xFF)
            elif mode in ('imm', 'zp', 'zpx', 'zpy', 'izx', 'izy'):
                out.append(val & 0xFF)
            elif mode in ('abs', 'abx', 'aby', 'ind'):
                out += bytes([val & 0xFF, (val >> 8) & 0xFF])
            pc = org + len(out)
    return bytes(out), syms
