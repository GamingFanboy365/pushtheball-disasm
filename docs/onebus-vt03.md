# The OneBus (VT02/VT03) hardware as Push the Ball uses it

Push the Ball runs on a V.R. Technology "OneBus" famiclone chip, the family that
includes the VT02 and VT03. The chip is an NES CPU and PPU with extra registers.
Program code, graphics and nametable data all share one ROM bus. This page
describes only what this game's code does with the hardware. Everything here
can be checked against the generated source (`build/src/`) and the annotation
file. Hardware behaviour the game never uses is left out.

## One ROM for everything

The cartridge has a single 128 KiB ROM and no CHR ROM. The PPU fetches tiles
from the same ROM through the CHR bank registers, so graphics, nametables,
sound, data and code sit side by side in 8 KiB banks (see
[rom-layout.md](rom-layout.md)).

The cartridge also has 8 KiB of RAM at `$6000-$7FFF`. The game keeps its
object slots there (`obj_*` in the annotations).

## Scrambled opcodes

Every **opcode** byte in the ROM is stored with bits 5 and 6 exchanged. Operand
bytes and data are stored as they are. The CPU swaps the two bits back while
it fetches an opcode. The game never writes the register that would turn this
off, so it is on for the whole program, including the launcher stub the game
copies to `$0100` and runs from RAM.

Evidence in the code: the reset vector points at `$FFD4`. Read with the swap,
those bytes are `sei / lda #$00 / sta $2000 / sta $2001 ...`. Read without
it, they decode as nonsense. Every routine the tracer follows decodes cleanly
the same way.

The build (`tools/build.py`) assembles plain 6502 and then swaps the opcode
bytes again, so the output matches the cartridge exactly.

## PRG banking

| Register | Value / use in this game |
|---|---|
| `$410B` | written `$0A` once at reset: sixteen 8 KiB banks; writes to `$8000-$FFFF` are ignored (the MMC3-compatible register window is off) |
| `$4107` | 8 KiB bank at `$8000`; the game keeps bank×2 in `$30` (`set_prg_8000`) |
| `$4108` | 8 KiB bank at `$A000`; bank×2 in `$31` (`set_prg_a000`); always `$1C` (bank 12) in practice |
| `$C000-$FFFF` | fixed to banks 14 and 15 |
| `$4100`, `$4109`, `$410A` | written only by the launcher stub |

## CHR banking

The PPU pattern space is split like an MMC3 in its normal mode: two 2 KiB
banks at `$0000`/`$0800` and four 1 KiB banks at `$1000-$1C00`.

| Register | PPU range | Shadow |
|---|---|---|
| `$2016` | `$0000-$07FF` (2 KiB, value in 1 KiB units) | `$41` |
| `$2017` | `$0800-$0FFF` | `$42` |
| `$2012`-`$2015` | `$1000`, `$1400`, `$1800`, `$1C00` | `$43`-`$46` |
| `$2018` | outer CHR bits; always written 0 here | `$25` |

`write_chr_banks` copies the six shadows to the registers every frame from the
NMI. The background uses `$0000-$0FFF`. The sprites use `$1000-$1FFF`: every
sprite is 8×16 with an odd tile number. Each animation cel names the 1 KiB
bank its graphics start in, and `load_cel_chr` puts that bank into the
object's sprite slots. Sprite graphics are therefore streamed per object
through the four 1 KiB slots.

## 16-colour tiles (`$2010`)

The screen header and `load_screen` set `$2010 = $06`. Bit 1 switches the
background and bit 2 the sprites to 16-colour tiles (bit 7, the extended
colour mode, stays clear). In that mode:

* a tile is 32 bytes: an ordinary 2-bit tile (planes 0/1, 16 bytes) followed
  by planes 2/3 in the same layout;
* a 1 KiB CHR bank number N covers 64 such tiles, i.e. ROM `N * $800`
  to `N * $800 + $7FF` (this game sets no outer bank bits);
* the 4-bit pixel `p`, the 2-bit palette number `a` and the sprite flag
  select palette entry `(p >> 2) << 5 | sprite << 4 | a << 2 | (p & 3)`.
  Palette RAM is therefore 128 entries. Because bit 7 of `$2010` is clear,
  the entries are ordinary NES colour numbers.

`tools/vtgfx.py` implements this decoding. Rendering the two nametables in
bank 04 with it reproduces the game's screen.

This game uses one 16-colour background palette (attribute 0 everywhere) and
one 16-colour sprite palette (palette bits 0 in every sprite entry). Several
cels carry their own copy of the sprite palette. The copies are identical
except for the last two colours of one of them.

## Palette upload by DMA (`$4034`)

`upload_palette` writes `$0F` to `$4034` and then `$04` to `$4014`. The DMA
therefore copies 128 bytes from `$0400-$047F` to `$2007` instead of to sprite
memory. The NMI writes `0` to `$4034` before its normal sprite DMA from
`$0200`.

Before the DMA the routine reads `$4119`. If bit 3 or 4 is set, it starts the
upload at `$3F00`, otherwise at `$3F01`. The second case is the one every
non-PAL console takes. The start address is one byte late in that case, which
fits a hardware quirk where this DMA lands one entry early.

## Scanline IRQ

`$4101` (reload), `$4102` (clear), `$4103` (off) and `$4104` (on) behave like
the MMC3 IRQ registers. The game has an IRQ handler (`irq_split`) that
rewrites the PPU address, scroll and `$2000`/`$2001` mid-frame. It only arms
the IRQ when `irq_enable` (`$47`) is non-zero, though, and nothing sets `$47`,
so in this ROM the IRQ is always off.

## Mirroring (`$4106`)

`$4106` is written from `mirroring_shadow` (`$1E`); this game always writes 0.

## Things left from a multicart

* `launcher_table` / `launcher_restart` (`$E000-$E0A0`) set the OneBus banking
  from a one-entry table, copy a stub to `$0100` and jump through the reset
  vector. This is how a menu cartridge starts a game. Here it is reached when
  a game-over object finishes, so a finished game restarts itself.
* `boot` reads `$01FD-$01FF` into `$25`, `$48` and `$49`, as if a launcher had
  left settings on the stack. The `reset` code before it clears all RAM, so
  the values are always 0 in this ROM. `$25` is sent to `$2018` every frame;
  `$48` would move the CHR banks of the screen and cels.
* About 50 routines that nothing calls look like a shared library: a byte
  stack at `$0600`, a multiply, memory copies and more. They are marked in the
  annotation file.
