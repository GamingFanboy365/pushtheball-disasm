# Push the Ball compared with Shufflepuck Café (Famicom)

Push the Ball is a table air-hockey game that copies the presentation of the
Famicom Shufflepuck Café (Japanese release). This page compares the two from
what each ROM does when run, and from the code. It is not a disassembly of
Shufflepuck Café; that game is only described as far as was needed for the
comparison.

Reference dumps:

| Game | SHA-1 (whole file) | Board |
|---|---|---|
| Push the Ball | `99443e0c5ea14358dad635cfe4a120b98aee2777` | OneBus (VT03 mode), 128 KiB, NES 2.0 header mapper 256.15 |
| Shufflepuck Café (Japan) | `234d4a1d6ac469608b39508709bdfd74e6f999fd` | UNROM-type (mapper 2), 128 KiB PRG, 8 KiB CHR-RAM |

## Same

* **The table screen.** The playfield is laid out almost exactly like
  Shufflepuck Café's:
  * the name sign at the top left (opponent above, player below);
  * the dark doorway and the opponent behind the far end of the table;
  * the wall lamps, the shelves of bottles, the green box and the two
    goblets on the right;
  * the plant on the left and the blue-and-gold chevron pillars at the
    front corners;
  * the gridded table seen from the player's end, with the flat rectangular
    paddle in front and the puck between.

  Push the Ball's version is redrawn with 16-colour tiles, so its shading is
  finer, but the placement matches tile for tile.
* **The name sign** reads `<opponent>` over a second line in both. In
  Shufflepuck Café the second line is "Visitor". In Push the Ball it is
  "Visine", stored in the playfield nametable itself.
* **A robot opponent.** Push the Ball's only opponent is a blue robot.
  Shufflepuck Café's café screen also shows a blue robot among the patrons.
* **Hardware size.** Both are 128 KiB of program ROM with no CHR ROM: the
  Famicom game uploads its tiles to CHR-RAM, and the OneBus game reads them
  from the shared ROM.

## Different

| | Shufflepuck Café | Push the Ball |
|---|---|---|
| Start-up | story text over a starfield, title screen (© 1990 Pony Canyon, © 1988 Broderbund) | straight into a match; no title, no text |
| Choosing an opponent | café screen with a pointer; a portrait screen before the match | none: one opponent. The second nametable holds a list of three names ("Nerual", "Lexan", "Skip"), and the per-opponent tables (`play_variant_handlers`, `play_variant_bank`) have three entries, but all three are the same and the index (`$0500`) is never changed |
| Other opponents | several, each with portrait and table graphics | sprite cels for two more opponents are in the ROM next to the robot's: a blonde woman with a tiara and a red top (drawn like Shufflepuck Café's opponent "Bejin", which the Famicom game shows in its name sign) and a red hooded figure. Object types 8, 9 and 10 animate the robot, the woman and the hooded figure; only the robot appeared in every test run |
| Menus | ASCII menu text: TOURNAMENT, CONTINUE, RESTART, PASSWORD; paddle, blocker and robot control; new opponent; paddle size, speed, friction, reflection, idle/serve/return speed, block | none; Start pauses |
| End of game | (not examined) | a game-over object jumps to the multicart launcher, which restarts the game |
| Code | original 6502, plain opcodes | written from scratch: no byte runs are shared with Shufflepuck Café (no common sequence of 32 bytes or more anywhere in the two ROMs) |

## Under the hood

| | Shufflepuck Café | Push the Ball |
|---|---|---|
| CPU | standard 2A03 | OneBus CPU with **opcode scrambling** (bits 5/6 of every opcode swapped in ROM) |
| PRG banking | 16 KiB at `$8000`, last 16 KiB fixed; switched with `lda #n / tay / sta $8000,y`. Every bank starts with the bytes `00 01 02 ... 07`, so the write hits a ROM byte that holds the same value (no bus conflict), followed by an ASCII tag `BANK0` ... `BANK7` | 8 KiB at `$8000` and `$A000`, `$C000-$FFFF` fixed; `$4107`/`$4108` |
| Graphics | 2-bit tiles uploaded to 8 KiB CHR-RAM | **16-colour** tiles (`$2010 = $06`) read directly from the program ROM through 1 KiB/2 KiB CHR bank registers (`$2012-$2017`), streamed per object for sprites |
| Palette | 32 NES entries written with `$2007` | 128-entry VT palette sent by the VT's DMA-to-`$2007` (`$4034`); still ordinary NES colour numbers |
| Raster effects | (not examined) | MMC3-style scanline IRQ handler present but never enabled |
| Object system | (not examined) | 16 slots of parallel arrays in cartridge RAM, data-driven animation tables (see [rom-layout.md](rom-layout.md)) |

The OneBus banking layout (two switchable 8 KiB PRG windows, two 2 KiB plus
four 1 KiB CHR banks, an MMC3-like IRQ) is why Push the Ball converts to an
MMC3 board almost register for register, and not to Shufflepuck Café's own
UNROM board. See [mmc3-conversion.md](mmc3-conversion.md).

## Not compared yet

* Puck physics, opponent behaviour and scoring rules of the two games.
* Sound and music.
* Whether any of Push the Ball's three listed names appear in Shufflepuck
  Café. The Famicom game draws names with tiles, not ASCII, and its names
  were not decoded here.
