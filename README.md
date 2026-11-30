# Push the Ball disassembly

A disassembly of **Push the Ball**, a table air-hockey game for a V.R.
Technology OneBus (VT02/VT03-family) famiclone, plus tools that rebuild it
byte for byte and convert it to a stock NES MMC3 cartridge.

Everything in this repository is original work released under CC0 (see
`LICENSE`): tools, annotations, documentation and tests. **The game itself is
not here.** You supply your own dump; the tools generate the assembly source
from it into `build/`, which is git-ignored and never published.

## Quick start

Requirements: Python 3.8+ and cc65 (`ca65`, `ld65`).

```
cp /path/to/your/dump.nes ptb.nes                 # git-ignored
python3 tools/build.py                            # source in build/src/, ROM in build/ptb.nes
python3 tools/convert_mmc3.py ptb.nes --report    # NES MMC3 version in build/ptb_mmc3.nes
python3 tools/extract_assets.py ptb.nes           # tiles, screens, metasprites, palettes in build/assets/
python3 tools/make_ips.py ptb.nes                 # IPS patches in build/patches/
python3 tools/music_listing.py ptb.nes            # songs and effects as note listings
python3 tools/selftest.py                         # no ROM needed
```

`tools/build.py` refuses to finish unless the rebuilt ROM is identical to
your dump. The expected dump is a 131,088-byte NES 2.0 file with SHA-1
`99443e0c5ea14358dad635cfe4a120b98aee2777` (mapper 256, submapper 15, VT03
console type).

## How it works

* `annotations/ptb.txt` is the disassembly's knowledge: names and comments
  for routines, RAM and registers, and where data tables are. Only what has
  been checked against the code goes in.
* `tools/disasm.py` traces the code from the vectors and the annotated entry
  points and writes ca65 source, one file per 8 KiB bank.
* The cartridge stores every opcode with bits 5 and 6 swapped. The source
  shows the real instructions, and `tools/scramble.py` swaps the opcode bytes
  back after linking.
* `tools/selftest.py` runs the same generate → assemble → scramble round trip
  on random synthetic ROMs, so CI can test the tools without the game.

## Documentation

* [docs/onebus-vt03.md](docs/onebus-vt03.md): the OneBus hardware as this game
  uses it (scrambled opcodes, banking, 16-colour tiles, palette DMA,
  multicart leftovers)
* [docs/rom-layout.md](docs/rom-layout.md): bank map, cel and object data
  formats
* [docs/shufflepuck-comparison.md](docs/shufflepuck-comparison.md): what Push
  the Ball shares with the Famicom Shufflepuck Café and what differs, on
  screen and in hardware
* [docs/sound.md](docs/sound.md): the sound driver, its channels and the
  music/effect data format
* [docs/unused.md](docs/unused.md): unused and cut content (the opponent
  select screen, states that are never entered, cels no object uses,
  multicart leftovers, routines nothing calls)
* [docs/patches.md](docs/patches.md): IPS patches, e.g. choosing the
  opponent
* [wiki/](wiki/): MediaWiki articles, general and technical, on the game
  and its unused content
* [docs/mmc3-conversion.md](docs/mmc3-conversion.md): the OneBus → MMC3
  conversion, why MMC3 rather than UNROM/MMC1, and how it was checked

## Progress

Measured by `python3 tools/progress.py --write` (not estimated):

<!-- PROGRESS START -->
| Measure | Count | |
|---|---|---|
| Subroutines named | 263 / 263 | 100% |
| Jump/branch targets named | 31 / 538 | 5% |
| RAM/register addresses named | 220 / 458 | 48% |
| Data blocks described | 126 |  |
| Code bytes traced (banks 04, 0E, 0F) | 16320 |  |
| Tracing warnings | 0 |  |
<!-- PROGRESS END -->

## TODO

* Name the remaining jump/branch targets inside routines.
* Check the 7-goals-to-win observation from play against the tally code,
  which counts 15 per side.
* Compare the puck physics and opponent behaviour with Shufflepuck Café.
