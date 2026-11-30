#!/usr/bin/env python3
"""Write readable listings of Push the Ball's music and sound effects.

    python3 tools/music_listing.py ptb.nes [--out build/assets/music]

For every sound in the driver's header table (bank 04, $8B11) this writes
sound_NN.txt with one section per channel:

    frame  bytes     event
    -----  --------  -----------------------------
        0  D2 ..     instrument: length unit 2, ...
        0  45        A4   len 12
       12  C1        rest len 4
           FB        loop start
           FE 02     loop back (2 passes)

Pitch names are worked out from the period the driver would send to the
APU (the game's own pitch table, octave shift and transpose), assuming the
NTSC CPU clock, so the octave numbers follow scientific pitch (A4 = 440 Hz).
Loops are listed once; the summary at the end of each channel gives its
length in frames for one pass, which is the same for every channel of a
song when the parse is right.  The format follows docs/sound.md.
"""
import argparse
import hashlib
import math
import os

INPUT_SHA1 = '99443e0c5ea14358dad635cfe4a120b98aee2777'
BANK = 0x2000
NOTE = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
CHANNEL = {0: 'pulse 1', 1: 'pulse 2', 2: 'triangle', 3: 'drums', 4: 'pulse 1 effects', 5: 'noise'}
CPU = 1789773.0
ROM_BANK_OF = {0x8000: 4, 0xC000: 14, 0xE000: 15}


class Rom:
    def __init__(self, data):
        self.prg = data[16:]

    def b(self, addr):
        """Byte at a CPU address as the sound driver sees it (bank 04 at
        $8000, banks 0E/0F fixed)."""
        if addr >= 0xE000:
            return self.prg[15 * BANK + addr - 0xE000]
        if addr >= 0xC000:
            return self.prg[14 * BANK + addr - 0xC000]
        if 0x8000 <= addr < 0xA000:
            return self.prg[4 * BANK + addr - 0x8000]
        raise ValueError('address $%04X outside the sound banks' % addr)

    def w(self, addr):
        return self.b(addr) | self.b(addr + 1) << 8


def pitch_name(period, triangle):
    f = CPU / ((32 if triangle else 16) * (period + 1))
    n = 12 * math.log2(f / 440.0) + 57      # 57 = A4 counted from C0
    k = int(round(n))
    cents = int(round((n - k) * 100))
    name = '%s%d' % (NOTE[k % 12], k // 12)
    return name + (' (%+d c)' % cents if abs(cents) >= 15 else '')


def list_channel(rom, ch, ptr):
    out = []
    pitch_tab = [rom.w(0x882E + 2 * i) for i in range(36)]
    sfx = ch == 4 or rom.b(ptr) < 0x10
    state = {'len_unit': 1, 'octave': 0, 'transpose': 0, 'in_call': False}
    frame = 0
    p = ptr
    seen = set()
    loops = []
    steps = 0

    def emit(addr, n, text, t=None):
        bytes_ = ' '.join('%02X' % rom.b(addr + i) for i in range(n))
        out.append('%6s  $%04X  %-12s %s' % ('' if t is None else t, addr, bytes_, text))

    while steps < 4000:
        steps += 1
        op = rom.b(p)
        if op == 0xFF:
            emit(p, 1, 'end')
            break
        if op == 0xFB:
            emit(p, 1, 'loop start')
            loops.append(frame)
            p += 1
            continue
        if op == 0xFC:
            emit(p, 1, 'clear call flag')
            p += 1
            continue
        if op == 0xFD:
            if state['in_call']:
                emit(p, 1, 'return')
                state['in_call'] = False
                p = state['ret']
            else:
                tgt = rom.w(p + 1)
                emit(p, 3, 'call $%04X' % tgt)
                state['in_call'] = True
                state['ret'] = p + 3
                p = tgt
            continue
        if op == 0xFE:
            n = rom.b(p + 1)
            if n == 0xFF:
                tgt = rom.w(p + 2)
                emit(p, 4, 'jump $%04X%s' % (tgt, ' (repeat forever)' if tgt <= p else ''))
                if tgt <= p or tgt in seen:
                    break
                p = tgt
                continue
            start = loops[-1] if loops else 0
            emit(p, 2, 'loop back to start, %d passes in all (%d frames per pass)' % (n, frame - start))
            if loops:
                loops.pop()
            p += 2
            continue
        if 0xF0 <= op <= 0xFA and not sfx:   # in effect streams these are notes
            emit(p, 1, 'volume -%d' % (op & 0x0F))
            p += 1
            continue
        seen.add(p)
        if sfx:
            if op < 0x10 and op != 0:
                state['len_unit'] = op & 0x0F
                if ch in (0, 1, 4):
                    emit(p, 3, 'effect setup: length unit %d, duty/volume $%02X, sweep $%02X'
                         % (op & 0x0F, rom.b(p + 1), rom.b(p + 2)))
                    p += 3
                elif ch == 2:
                    emit(p, 2, 'effect setup: length unit %d, linear counter $%02X' % (op & 0x0F, rom.b(p + 1)))
                    p += 2
                else:
                    n = 2 if rom.b(p + 1) == 0 else 1
                    emit(p, n, 'effect setup: length unit %d' % (op & 0x0F))
                    p += n
                continue
            dur = state['len_unit']
            if ch in (0, 1, 4):
                if op == 0:
                    emit(p, 1, 'silence', frame)
                    p += 1
                else:
                    period = (op & 0x0F) << 8 | rom.b(p + 1)
                    emit(p, 2, 'volume %2d  %s' % (op >> 4, pitch_name(period, False)), frame)
                    p += 2
            elif ch == 2:
                period = (op & 0x0F) << 8 | rom.b(p + 1)
                emit(p, 2, '%s' % pitch_name(period, True), frame)
                p += 2
            else:
                emit(p, 1, 'noise volume %d, period %d' % (op >> 4, op & 0x0F), frame)
                p += 1
                if ch == 5 and rom.b(p) == 0x10:
                    p += 1
            frame += dur
            continue
        hi = op & 0xF0
        if ch == 3:
            if hi < 0xC0:
                dur = state['len_unit'] * ((op & 0x0F) + 1)
                emit(p, 1, 'drum %X   len %d' % (op >> 4, dur), frame)
                frame += dur
                p += 1
            elif hi == 0xC0:
                dur = state['len_unit'] * ((op & 0x0F) + 1)
                emit(p, 1, 'rest     len %d' % dur, frame)
                frame += dur
                p += 1
            elif hi == 0xD0:
                state['len_unit'] = op & 0x0F
                emit(p, 1, 'length unit %d, sample mode off' % (op & 0x0F))
                p += 1
            else:
                emit(p, 1, 'sample mode on')
                p += 1
            continue
        if hi < 0xC0:
            dur = state['len_unit'] * ((op & 0x0F) + 1)
            note = (op >> 4) + state['transpose']
            idx = 12 + note
            period = pitch_tab[idx] if 0 <= idx < 36 else 0
            period >>= max(0, 5 - state['octave'])
            emit(p, 1, '%-14s len %d' % (pitch_name(period, ch == 2), dur), frame)
            frame += dur
            p += 1
        elif hi == 0xC0:
            dur = state['len_unit'] * ((op & 0x0F) + 1)
            emit(p, 1, '%-14s len %d' % ('rest', dur), frame)
            frame += dur
            p += 1
        elif hi == 0xD0:
            state['len_unit'] = op & 0x0F
            if ch == 2:
                emit(p, 2, 'instrument: length unit %d, linear counter $%02X' % (op & 0x0F, rom.b(p + 1)))
                p += 2
            else:
                emit(p, 4, 'instrument: length unit %d, duty/volume $%02X, envelope $%02X, fade/release $%02X'
                     % (op & 0x0F, rom.b(p + 1), rom.b(p + 2), rom.b(p + 3)))
                p += 4
        elif op <= 0xE5:
            state['octave'] = op & 0x0F
            emit(p, 1, 'octave %d' % (op & 0x0F))
            p += 1
        else:
            x = rom.b(p + 1)
            if op == 0xE6:
                state['len_unit'] = x
                emit(p, 2, 'length unit %d' % x)
            elif op == 0xE7:
                emit(p, 2, 'volume envelope $%02X' % x)
            elif op == 0xE8:
                emit(p, 2, 'release $%02X' % x)
            elif op == 0xE9:
                emit(p, 2, 'duty $%02X' % x)
            elif op == 0xEA:
                # the operand is in semitones; the driver stores it doubled
                # (a word index into the pitch table), bit 7 meaning down
                state['transpose'] = -(x & 0x7F) if x & 0x80 else x
                emit(p, 2, 'transpose %+d' % state['transpose'])
            elif op == 0xEB:
                if x == 0:
                    emit(p, 2, 'pitch envelope off')
                else:
                    emit(p, 3, 'pitch envelope $%02X, scale $%02X' % (x, rom.b(p + 2)))
                    p += 1
            elif op == 0xEC:
                emit(p, 2, 'echo $%02X' % x)
            elif op in (0xED, 0xEF):
                emit(p, 2, 'detune $%02X' % x)
            else:
                emit(p, 2, 'command $EE $%02X' % x)
            p += 2
    out.append('       length: %d frames (%.2f s at 60 Hz) to the end or the repeat point' % (frame, frame / 60.0988))
    return out, frame


def write_listings(data, out):
    """Write sound_NN.txt and index.txt for every sound; return the count."""
    rom = Rom(data)
    os.makedirs(out, exist_ok=True)
    req = {}
    for r in range(0x30):
        req.setdefault(rom.b(0x8AE1 + r), []).append(r)
    index = ['sound  requests        channels  frames per channel (one pass, to the end or the repeat point)']
    for snd in range(0x2F):
        hdr = rom.w(0x8B11 + 2 * snd)
        if not hdr:
            continue
        count = rom.b(hdr) + 1
        lines = ['sound $%02X  header $%04X  requested by %s' % (
            snd, hdr, ', '.join('$%02X' % r for r in req.get(snd, [])) or 'no request')]
        lengths = []
        for i in range(count):
            ch = rom.b(hdr + 1 + 3 * i)
            ptr = rom.w(hdr + 2 + 3 * i)
            lines.append('')
            lines.append('channel %d (%s), data at $%04X' % (ch, CHANNEL.get(ch, '?'), ptr))
            lines.append(' frame  addr   bytes        event')
            body, frames = list_channel(rom, ch, ptr)
            lines += body
            lengths.append('%d:%d' % (ch, frames))
        open(os.path.join(out, 'sound_%02X.txt' % snd), 'w').write('\n'.join(lines) + '\n')
        index.append('$%02X    %-15s %-9d %s' % (snd, ' '.join('$%02X' % r for r in req.get(snd, [])) or '-',
                                              count, ' '.join(lengths)))
    open(os.path.join(out, 'index.txt'), 'w').write('\n'.join(index) + '\n')
    return len(index) - 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('rom')
    ap.add_argument('--out', default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                  'build', 'assets', 'music'))
    ap.add_argument('--any-rom', action='store_true')
    a = ap.parse_args()
    data = open(a.rom, 'rb').read()
    if hashlib.sha1(data).hexdigest() != INPUT_SHA1 and not a.any_rom:
        raise SystemExit('unexpected input ROM; expected SHA-1 %s' % INPUT_SHA1)
    n = write_listings(data, a.out)
    print('wrote %d sound listings to %s' % (n, a.out))


if __name__ == '__main__':
    main()
