# Unused and cut content

Everything in the ROM that the game never reaches, or that is only half
there, with how each was checked. "Never called" means no instruction in
the traced program references it, and no pointer table that is followed
contains it.

## Opponent select screen (cut)

| Piece | Address | State |
|---|---|---|
| spawn the cursor (object type 7) | `spawn_select_cursor` `$DA44` | never called |
| cursor update | `obj7` step record → `$CB95` | reachable only through type 7 |
| place the cursor | `select_cursor_place` `$D4A1` | Y = `$1A`, `$60` or `$BA` by `opponent_index` |
| read the pad | `select_cursor_input` `$D4B8` | Left/Right change `opponent_index` (0-2) with sound `$15`; A clears the cursor and sets state `$44` |
| cursor graphic | cel 21 (a right-pointing arrow) | used only by type 7 |

Even if it were spawned, it would not work as it stands: state `$44` begins
with `$DA9A`, which clears `opponent_index`, so the choice would be lost.
The IPS patch `choose_opponent` (see [patches.md](patches.md)) gives the
choice back in a different way.

The three opponents themselves are **not** unused. The game meets them in
order: winning a match spawns PASS (object type 13), which increments
`opponent_index` and reloads the table. After the third win the game
restarts.

## Game states never entered

`game_state` holds a state in the high nibble and a sub-state in the low
nibble.

| State | Handler | Notes |
|---|---|---|
| `$1x` | `$C0FD` | only passes on to state 2 |
| `$2x` | `$C103` | only passes on to state 4 |
| `$3x` | `$C109` | sets state 4; nothing sets state 3 |
| `$5x`, `$6x` | `$C12C`, `$C12D` | a lone `RTS` each; nothing sets them |
| sub-states `$41`, `$42`, `$43`, `$48`, `$49` | `play_substate_table` | no reachable code sets them (`$49` is only set from `$48`); `$41` is a lone `RTS`, `$42`/`$43` clear the objects and go to `$44`, `$48` → `$49` → `$4A` |
| sub-states `$4B`, `$4D` | `$D8AF`, `$D8BC` | entered (after PASS/FAIL are spawned), but only `RTS`: the PASS/FAIL objects do the work |

States 1 to 3 look like where a title or menu used to be: each now only
passes straight on to the next.

## Per-opponent tables that do nothing

`play_variant_handlers` (`$C123`) and `play_variant_bank` (`$C129`) have
three entries each, all the same (`$D812`, `$38`). Their index
`play_variant` (`$0500`) is never written after boot.

## Cels no object uses

The object step records refer to cels `$00-$0D`, `$10-$1B` and `$22-$36`.
These are in the cel table but no step record uses them:

| Cel | Contents |
|---|---|
| 14, 15 | one sprite each, from the puck's set |
| 28-33 | no sprites at all (empty records) |
| 55, 56 | two more poses of Lexan (one with a hand on the table, one waving) |

## Multicart leftovers

* `launcher_table` / `launcher_restart` / `launcher_stub` (`$E000-$E0A0`):
  sets the OneBus outer banks from a one-entry table and jumps through the
  reset vector. It is used, to restart after FAIL or after the third PASS,
  but its bank settings only matter on a multi-game cartridge.
* `boot` reads `$01FD-$01FF` into `vt_chr_outer_shadow`, `boot_param_1FE`
  and `boot_param_1FF`. The reset code clears RAM first, so they are always
  0 here. `boot_param_1FE` would shift the screen's and every cel's CHR
  banks (`load_screen`, `load_cel_chr`); `boot_param_1FF` is never read.

## Hardware features set up but never used

* Scanline IRQ: `arm_scanline_irq` only arms it when `irq_enable` (`$47`) is
  non-zero, and nothing writes `$47`. `irq_split` (mid-frame scroll and
  PPU control from `$1C-$23`) therefore never runs.
* `state_aux_2E` is cleared on every state change and never read.

## Routines nothing calls

These decode cleanly, end in `RTS`/`JMP`, and have no caller. They are
listed as `code` lines under "not referenced anywhere in this ROM" in the
annotation file. They include:

* a small byte stack at `$0600` with pointer `$0D` (`$E0A1-$E0C7`);
* `copy_bytes` (`$E0D9`), `wait_vblank_end` (`$E146`);
* an 8×8 multiply (`$E4A1`) and other arithmetic (`$E4B7-$E61A`);
* state helpers that set or increment `game_state` (`$E20C-$E22D`);
* about 40 more in banks 04, 0E and 0F (sound, object and drawing
  helpers) that have not been named yet.

## Data not yet identified

Banks 05-0A, 0C and 0D are read during play but their contents are not
decoded, so unused parts of them (if any) are not listed here yet.
