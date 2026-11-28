"""6502 opcode table and helpers (documented opcodes only).

Also holds the opcode scrambling used by the Push the Ball cartridge: while
the CPU's opcode decryption is on, every *opcode* byte (not operands) is
stored with bits 5 and 6 exchanged.  Swapping them twice gives the original
byte back, so the same function encodes and decodes.
"""

# mode: (operand bytes, ca65 format)
MODES = {
    'imp': (0, '{m}'),
    'acc': (0, '{m} a'),
    'imm': (1, '{m} #{v}'),
    'zp':  (1, '{m} {v}'),
    'zpx': (1, '{m} {v},x'),
    'zpy': (1, '{m} {v},y'),
    'abs': (2, '{m} {v}'),
    'abx': (2, '{m} {v},x'),
    'aby': (2, '{m} {v},y'),
    'ind': (2, '{m} ({v})'),
    'izx': (1, '{m} ({v},x)'),
    'izy': (1, '{m} ({v}),y'),
    'rel': (1, '{m} {v}'),
}

_TABLE = """
00 brk imp|01 ora izx|05 ora zp|06 asl zp|08 php imp|09 ora imm|0a asl acc|0d ora abs|0e asl abs
10 bpl rel|11 ora izy|15 ora zpx|16 asl zpx|18 clc imp|19 ora aby|1d ora abx|1e asl abx
20 jsr abs|21 and izx|24 bit zp|25 and zp|26 rol zp|28 plp imp|29 and imm|2a rol acc|2c bit abs|2d and abs|2e rol abs
30 bmi rel|31 and izy|35 and zpx|36 rol zpx|38 sec imp|39 and aby|3d and abx|3e rol abx
40 rti imp|41 eor izx|45 eor zp|46 lsr zp|48 pha imp|49 eor imm|4a lsr acc|4c jmp abs|4d eor abs|4e lsr abs
50 bvc rel|51 eor izy|55 eor zpx|56 lsr zpx|58 cli imp|59 eor aby|5d eor abx|5e lsr abx
60 rts imp|61 adc izx|65 adc zp|66 ror zp|68 pla imp|69 adc imm|6a ror acc|6c jmp ind|6d adc abs|6e ror abs
70 bvs rel|71 adc izy|75 adc zpx|76 ror zpx|78 sei imp|79 adc aby|7d adc abx|7e ror abx
81 sta izx|84 sty zp|85 sta zp|86 stx zp|88 dey imp|8a txa imp|8c sty abs|8d sta abs|8e stx abs
90 bcc rel|91 sta izy|94 sty zpx|95 sta zpx|96 stx zpy|98 tya imp|99 sta aby|9a txs imp|9d sta abx
a0 ldy imm|a1 lda izx|a2 ldx imm|a4 ldy zp|a5 lda zp|a6 ldx zp|a8 tay imp|a9 lda imm|aa tax imp|ac ldy abs|ad lda abs|ae ldx abs
b0 bcs rel|b1 lda izy|b4 ldy zpx|b5 lda zpx|b6 ldx zpy|b8 clv imp|b9 lda aby|ba tsx imp|bc ldy abx|bd lda abx|be ldx aby
c0 cpy imm|c1 cmp izx|c4 cpy zp|c5 cmp zp|c6 dec zp|c8 iny imp|c9 cmp imm|ca dex imp|cc cpy abs|cd cmp abs|ce dec abs
d0 bne rel|d1 cmp izy|d5 cmp zpx|d6 dec zpx|d8 cld imp|d9 cmp aby|dd cmp abx|de dec abx
e0 cpx imm|e1 sbc izx|e4 cpx zp|e5 sbc zp|e6 inc zp|e8 inx imp|e9 sbc imm|ea nop imp|ec cpx abs|ed sbc abs|ee inc abs
f0 beq rel|f1 sbc izy|f5 sbc zpx|f6 inc zpx|f8 sed imp|f9 sbc aby|fd sbc abx|fe inc abx
"""

OPS = {}
for _item in _TABLE.replace('\n', '|').split('|'):
    _item = _item.strip()
    if _item:
        _code, _mn, _mode = _item.split()
        OPS[int(_code, 16)] = (_mn, _mode)

BRANCHES = {'bpl', 'bmi', 'bvc', 'bvs', 'bcc', 'bcs', 'bne', 'beq'}
ENDS_FLOW = {'rts', 'rti', 'brk'}  # plus jmp


def swap56(b):
    """Exchange bits 5 and 6 of a byte (its own inverse)."""
    return (b & 0x9F) | ((b & 0x40) >> 1) | ((b & 0x20) << 1)


def length(op):
    return 1 + MODES[OPS[op][1]][0]
