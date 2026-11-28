#!/usr/bin/env python3
"""Generate the source from your ROM, reassemble it and check the result.

    python3 tools/build.py [ROM] [--out build]

ROM defaults to ptb.nes in the repository root (git-ignored).  Writes the
generated source to build/src/, the reassembled ROM to build/ptb.nes, and
fails unless the result is byte-identical to the input.
"""
import argparse
import hashlib
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import annotations  # noqa: E402
import disasm  # noqa: E402
import scramble  # noqa: E402
from m6502 import swap56  # noqa: E402

KNOWN = {
    '99443e0c5ea14358dad635cfe4a120b98aee2777': 'Push the Ball (OneBus, 128 KiB, NES 2.0 header)',
}


def run(cmd, cwd):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        sys.stderr.write(r.stdout + r.stderr)
        raise SystemExit('failed: ' + ' '.join(cmd))
    return r


def build(rom_path, out, ann_path, scrambled=True, quiet=False):
    data = open(rom_path, 'rb').read()
    sha = hashlib.sha1(data).hexdigest()
    if not quiet:
        print('input   %s  %s' % (sha, KNOWN.get(sha, 'unknown ROM')))
    src = os.path.join(out, 'src')
    rom = disasm.Rom(data)
    ann = annotations.parse(ann_path)
    d = disasm.write_outputs(rom, ann, src, scrambled)
    run(['ca65', '-g', 'main.s', '-o', 'main.o'], src)
    run(['ld65', '-C', 'link.cfg', '-o', 'plain.nes', '--dbgfile', 'main.dbg', 'main.o'], src)
    plain = bytearray(open(os.path.join(src, 'plain.nes'), 'rb').read())
    final = bytearray(plain)
    if scrambled:
        for o in scramble.opcode_offsets(os.path.join(src, 'main.dbg')):
            final[o] = swap56(final[o])
    outrom = os.path.join(out, 'ptb.nes')
    open(outrom, 'wb').write(final)
    if bytes(final) != data:
        diff = [i for i in range(min(len(final), len(data))) if final[i] != data[i]]
        sys.stderr.write('MISMATCH: %d bytes differ, first at file offset $%X (sizes %d/%d)\n'
                         % (len(diff), diff[0] if diff else -1, len(final), len(data)))
        return False, d
    if not quiet:
        print('output  %s  byte-identical' % hashlib.sha1(final).hexdigest())
        if d.conflicts:
            print('%d tracing warnings (python3 tools/disasm.py for the list)' % len(d.conflicts))
    return True, d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('rom', nargs='?', default=os.path.join(ROOT, 'ptb.nes'))
    ap.add_argument('--out', default=os.path.join(ROOT, 'build'))
    ap.add_argument('--ann', default=os.path.join(ROOT, 'annotations', 'ptb.txt'))
    a = ap.parse_args()
    if not os.path.exists(a.rom):
        raise SystemExit('ROM not found: %s (copy your dump there or pass its path)' % a.rom)
    ok, _ = build(a.rom, a.out, a.ann)
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
