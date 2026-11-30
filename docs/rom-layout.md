# ROM layout

The ROM is 128 KiB, sixteen 8 KiB banks (file offset = `$10 + bank * $2000`).
"Window" is where the code maps the bank when it uses it.

| Bank | Window | Contents (as far as verified) |
|---|---|---|
| 00-03 | PPU only | 16-colour tile graphics: 1 KiB CHR banks 0-15 (2 KiB of ROM each). CHR banks 0-11 hold sprite cels, 12-15 the playfield tiles |
| 04 | `$8000` | `nametable_0` (`$8000`, the playfield) and `nametable_1` (`$8400`, the opponent names and tally tiles), then the sound driver and its tables (see [sound.md](sound.md)); entry `sound_update` (`$9824`), called from the NMI |
| 05-0A | `$8000` | screen-X lookup tables for the table's perspective: `proj_x_table_lookup` maps bank 5 + y/128 and reads a word at `$8000 + ((y>>3)&15)*$200 + (|x|>>2)*2` |
| 0B | `$8000` | animation cels: table at `$8A00` (57 cels), cel records, sprite palettes |
| 0C | `$8000`, `$A000` | screen-Y lookup table (`proj_y_table_lookup` maps bank `$0C` + y/512 at `$8000`); also kept at `$A000` (`$4108 = $1C`), where nothing in the traced code reads it |
| 0D | `$8000` | screen-Y lookup table for y of 512 and above |
| 0E | `$C000` (fixed) | screen header and palette (`$C000`), game states, object type tables (`$C900`), object update routines, gameplay code; music data and DMC samples from `$DC24` |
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
| 20 | 4 per sprite | Y offset, X offset (added to the object's screen position), tile (added to the slot base), attribute (EORed with `obj_move_flags` bits 5 and 0: priority and palette bit 0) |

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
| 4 | 4 | starting velocity: Y fraction, Y whole, X fraction, X whole (loaded on a step change unless `obj_flags` bit 5 is set) |
| 8 | n | cel list, up to the update routine that follows (`$FF` = draw nothing). Some update routines pick the cel index themselves (the puck and the player's paddle by depth), so the list can be longer than the cel count |

The update routines usually start right after their record.
