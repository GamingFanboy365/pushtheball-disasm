# ROM layout

The ROM is 128 KiB, sixteen 8 KiB banks (file offset = `$10 + bank * $2000`).
"Window" is where the code maps the bank when it uses it.

| Bank | Window | Contents (as far as verified) |
|---|---|---|
| 00-03 | PPU only | 16-colour tile graphics: 1 KiB CHR banks 0-15 (2 KiB of ROM each). CHR banks 0-11 hold sprite cels, 12-15 the playfield tiles |
| 04 | `$8000` | `nametable_0` (`$8000`, the playfield) and `nametable_1` (`$8400`, holds the opponent name list), then the sound driver: handler tables at `$8812`, pitch table at `$882E`, code from about `$8B6F`, entry `sound_update` (`$9824`), called from the NMI |
| 05-0A | `$8000` | read by object update code; contents not identified yet |
| 0B | `$8000` | animation cels: table at `$8A00` (57 cels), cel records, sprite palettes |
| 0C | `$A000` | mapped at `$A000` all the time (`$4108 = $1C`); data, not yet identified |
| 0D | `$8000` | read during play; not identified yet |
| 0E | `$C000` (fixed) | screen header and palette (`$C000`), game states, object type tables (`$C900`), object update routines, gameplay code |
| 0F | `$E000` (fixed) | launcher remnant, engine: NMI/IRQ, banking, VRAM queue, input, object system, sprite drawing; reset stub at `$FFD4`; `$FA00-$FFD3` is unused zero fill |

## Cel record (bank 0B)

Reached through `$8A00 + 2 * cel` (`$8B00` for cels 128 and up).

| Offset | Size | Meaning |
|---|---|---|
| 0 | 2 | first tile number; / 64 gives the 1 KiB CHR bank loaded into the object's sprite slots |
| 2 | 8 | four sprite palette pointers (0 = none); palette N goes to sprite palette N |
| 10 | 8 | hitbox: up, left, down, right extents, then four more bytes stored to `$63A0-$63D0` |
| 18 | 1 | not read by the drawing code |
| 19 | 1 | number of sprites |
| 20 | 4 per sprite | Y offset, X offset (added to the object's screen position), tile (added to the slot base), attribute (flip bits are EORed in) |

## Object type tables (bank 0E)

`obj_type_table` (`$C900`) gives one pointer per type (14 types). From there,
a group table (indexed by the high nibble of `obj_anim`) leads to an animation
table (low nibble), then to a step table (`obj_step`), and finally to a step
record:

| Offset | Size | Meaning |
|---|---|---|
| 0 | 2 | update routine, called every frame through `obj_run_update` |
| 2 | 1 | frames per cel |
| 3 | 1 | number of cels |
| 4 | 4 | skipped |
| 8 | n | cel numbers (`$FF` = draw nothing) |

The update routines usually start right after their record.
