# Converting Push the Ball to an MMC3 NES cartridge

`tools/convert_mmc3.py` turns your Push the Ball dump into an iNES ROM for a
stock NES/Famicom with an MMC3 board (mapper 4: 128 KiB PRG, 16 KiB CHR-ROM,
8 KiB PRG-RAM).

```
python3 tools/convert_mmc3.py ptb.nes --report     # writes build/ptb_mmc3.nes
```

The converted ROM is made on your machine from your dump. Like the rest of
`build/`, it is never committed.

## Why MMC3 (and not UNROM or MMC1)

| Needed by the game | OneBus | MMC3 | MMC1 | UNROM |
|---|---|---|---|---|
| 8 KiB PRG banks at `$8000` and `$A000`, `$C000-$FFFF` fixed | yes | yes (mode 0) | no (16 KiB/32 KiB) | no (16 KiB) |
| CHR: 2×2 KiB + 4×1 KiB banks, switched every frame per object | yes | yes, same split | 2×4 KiB only | none (8 KiB CHR-RAM) |
| 8 KiB RAM at `$6000` (object slots) | yes | yes | yes | no |
| scanline IRQ (present, unused) | yes | yes | no | no |

The sprite engine streams each object's graphics into the four 1 KiB sprite
slots every frame (`load_cel_chr`, `write_chr_banks`). With MMC1's 4 KiB banks
or UNROM's CHR-RAM, that engine would have to be rewritten. On UNROM, all the
graphics a scene needs would also have to fit in 8 KiB of CHR-RAM at once,
and the game would need cartridge RAM it doesn't have. MMC3 matches the
OneBus layout closely, so the program runs unchanged apart from the register
writes.

## What the converter changes

All of it is computed from the input ROM and `annotations/ptb.txt`.

1. **Opcodes.** Every instruction the disassembly finds (about 7600) gets
   its opcode byte unscrambled, because a stock 2A03 does not unscramble.
2. **Bank registers.**
   * `set_prg_8000` / `set_prg_a000` write MMC3 R6 / R7.
   * `write_chr_banks` writes R0-R5. MMC3's R0/R1 take 2 KiB banks in 1 KiB
     units, exactly like `$2016`/`$2017`.
   * The last value written to `$8000` is kept in `$07F0`, a byte the game
     never uses. The NMI saves it on entry (`$07F1`) and restores it on exit,
     so an NMI between the main program's `$8000` and `$8001` writes does not
     redirect them.
   * The PRG mode stays 0, so `$C000-$FFFF` are the same two fixed banks.
3. **Mirroring and IRQ.** `$4106` becomes `$A000`. `$4101`/`$4102`/`$4103`
   become `$C000`/`$C001`/`$E000`. The indexed `$4103,x` (off/on) becomes
   `$E000,x` (`$E000` off, `$E001` on).
4. **Reset.** A short `mmc3_init` enables PRG-RAM (`$A001 = $80`) before the
   game clears it, turns the IRQ off and sets bank mode 0. The `$410B`
   write is removed.
5. **Background graphics.** The playfield uses at most three colours besides
   black in every 16×16 area. Each background colour gets one fixed slot
   (1-3), the areas share four NES palettes, and the attribute bytes of both
   nametables in bank 04 are rewritten. Every playfield tile is re-encoded
   as a 4-colour tile. No colours are lost.
6. **Sprite graphics.** All sprites are 8×16. The converter collects every
   sprite tile pair used by the 57 cels and sorts them by who uses them:
   one of the three opponents (object types 8, 9, 10), or everything else
   (paddles, puck, text, glass cracks). Only one opponent is ever on the
   table, so the four NES sprite palettes are split:
   * palettes 0-1 are shared and the same in every match;
   * palettes 2-3 are chosen separately for each opponent.

   The opponents stand in front of the black doorway, so their black
   pixels are left transparent and the black backdrop shows through. That
   frees a palette slot in every opponent sprite. (`--opaque-black` turns
   this off.)

   Palettes are picked by alternating two steps: give each pair the
   palette that draws it best, then re-pick each palette's colours for the
   pairs using it. The palette number goes into the attribute byte of
   each sprite entry in the cel data. Pairs that still have more colours
   than their palette get the nearest colour.
7. **Palette upload.** The game still builds its 128-byte VT palette at
   `$0400`. `upload_palette` is replaced by a loop that sends 32 bytes to
   `$3F00`, each taken from the VT entry the converter chose for that NES
   slot. There is one such 32-entry map per opponent, picked by
   `opponent_index` (`$05D2`), with `$07F2` as the loop counter. Palette
   changes made by the game still show.
8. **Removed writes.** `$2010` (video mode), `$2018`/`$201A` (outer CHR bank)
   and `$4034` (DMA target) writes become NOPs. On a NES, `$2010-$201F` mirror
   the PPU registers, so these writes would land on `$2000`, `$2002`, `$2004`
   and so on.

New code (about 200 bytes) goes in the zero-filled area at `$FA00` in bank
0F. The converter checks that the area is empty, and re-scans the patched
program to confirm that no reachable instruction still touches a
OneBus-only register.

## How it was checked

The original and the converted ROM were run side by side for 20,000 frames
with the same random controller input, and their CPU RAM was compared every
1,000 frames. Apart from the stack page and the two new bytes at
`$07F0`/`$07F1`, the only differences were the palette bits (0-1) of sprite
attribute bytes in the OAM buffer, which the conversion changes on purpose.
Screenshots of the converted game match the original's layout exactly. The
background colours are identical; sprite colours are close.

## Known limits

* Sprite colours are approximated where a sprite uses more than three
  colours. The `--report` output shows how many tile pairs that affects. In
  a match the three opponents come out pixel-exact. The only differences
  left on screen are in the shared objects: the paddle's light blue
  (`$31` shown as `$3C`) and a shade of the puck (`$28` shown as `$38`).
* Where an opponent sprite overlaps something other than black, its black
  outline pixels show that instead.
* Tiles the game writes into the playfield while it runs (name sign, score)
  take the palette of the area they land in. The converter does not check
  that they fit; in the test runs the name sign and score looked right.
* The converter assumes each object's sprite tiles start on a 1 KiB slot
  boundary (the low bits of `$6410` are 0). Every object seen running sets
  `$6410` to `$01` or `$81`.
