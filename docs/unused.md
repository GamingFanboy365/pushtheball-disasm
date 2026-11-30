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

The object step records refer to cels `$00-$1B` and `$22-$36`. These are in
the cel table but no step record uses them:

| Cel | Contents |
|---|---|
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

## Sounds never played

The game requests only `$01`, `$11`, `$12`, `$14`, `$15` and `$FE` (see
[sound.md](sound.md)), so these are never heard:
* song `$28` (request `$00`): 640 frames on both pulse channels, looping;
* effects `$06` (request `$10`) and `$09` (request `$13`);
* the drum sounds `$01-$05`: the drum channel would start them, but neither
  song has a drum part.

## Hardware features set up but never used

* Scanline IRQ: `arm_scanline_irq` only arms it when `irq_enable` (`$47`) is
  non-zero, and nothing writes `$47`. `irq_split` (mid-frame scroll and
  PPU control from `$1C-$23`) therefore never runs.
* `state_aux_2E` is cleared on every state change and never read.

## Routines nothing calls

These decode cleanly, end in `RTS`/`JMP`, and have no caller. They are
listed as `code` lines under "not referenced anywhere in this ROM" in the
annotation file. They include:

* a small byte stack at `$0600` with pointer `$0D` (`soft_stack_reset`,
  `soft_push_x`/`_y`, `soft_pop_x`/`_y`);
* `copy_bytes` (`$E0D9`), `wait_vblank_end` (`$E146`), `blank_palette_now`;
* arithmetic: `mul8`, `mul16_signed`, `div32_by16`, `word_to_5_digits`,
  `add_word_to_0514_entry` and `insert_into_top6_list` (a sorted list of six
  words, possibly a high-score table);
* state helpers (`next_game_state`, `next_game_substate`, `set_state_aux`,
  `next_state_aux_group`, `inc_state_aux`);
* **a platformer-style object engine.** It has:
  * probe points around an object's hitbox (`obj_point_*`);
  * a background collision map of 16×16 metatiles with 8-pixel quadrant
    attributes (`bg_attr_at_point`, `tile_attr_at_point`);
  * floor and slope snapping (`obj_floor_snap` and its table, `obj_snap_y_*`);
  * wall stops (`obj_stop_at_wall_tile`, `obj_x_edge_stop`);
  * d-pad facing (`dpad_to_facing_request`, `obj_apply_facing`) and walking
    (`obj_walk_right_if_held`);
  * a jump cut when A is released (`obj_limit_vel_y_by_a`);
  * scroll-follow gating (`obj_calc_scroll_step`, `gate_obj_step_x`/`_y`,
    `nudge_scroll_step`).

  Its zero-page variables are used nowhere else. It looks like a shared
  engine the game was built on;
* extra spawners and collision passes for slots 10 and 14-15, which this game
  never uses (`spawn_slot_10`, `spawn_from_slot_14`, `spawn_slots_14_15`,
  `collide_0_with_slots_from_14`, `collide_1to8_with_10`,
  `collide_0_with_14to15`);
* sound: `snd_mute_unused`, and code at `$8CB0` that reads two variables only
  the `$EE` music command sets.

Several of these contain bugs that never matter, because they are never run.
* `collide_0_with_slots_from_14` and `spawn_from_slot_14` start and stop at
  the same index, so they would loop through all 256 values.
* `dpad_to_facing_request` writes the wrong bits back to the pad state.
* `obj_vel_from_two_angles` and `obj_load_velocity_indexed` are missing their
  table base.

## Data not fully checked

Banks 05-0A, 0C and 0D hold the screen-position lookup tables. Whether every
entry is reachable has not been checked.
