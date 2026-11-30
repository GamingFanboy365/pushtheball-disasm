# Sound driver (bank 04)

The NMI maps bank 04 at `$8000` and calls `sound_update` (`$9824`) every
frame. The game asks for a sound by writing a number to `sound_request`
(`$64DF`). `$FF` means nothing is waiting and `$FE` stops everything
(`sound_stop_all`). Any other value goes through `sound_request_map`
(`$8AE1`, 48 entries) to a sound number, and `sound_start` (`$8BB3`) begins
it. `sound_tick` (`$8CD1`) then runs `snd_channel_tick` for every channel.

The game requests `$01`, `$11`, `$12`, `$14`, `$15` and `$FE`; nothing
requests the others.

## The sounds

`python3 tools/music_listing.py ptb.nes` (also run by
`tools/extract_assets.py`) writes every sound as a note listing to
`build/assets/music/`. Lengths are for one pass, up to the end or the
point where the song loops.

| Sound | Request | Channels | Length | Use |
|---|---|---|---|---|
| `$29` | `$01` | pulse 1, pulse 2 | 1280 frames (21.3 s), loops | match music, started when the table screen loads (`$D86A`) |
| `$28` | `$00` | pulse 1, pulse 2 | 640 frames (10.7 s), loops | never requested |
| `$07` | `$11` | effects, noise | short | paddle hits the puck (`$CE7F`, `$D1DF`, `$D77C`) |
| `$08` | `$12` | noise | short | the opponent scores (`$D02E`) |
| `$0A` | `$14` | effects | short | the player scores (`$CFD4`) |
| `$0B` | `$15` | effects | short | pause (`$DB51`) and the unused select cursor |
| `$06` | `$10` | effects, noise | short | never requested |
| `$09` | `$13` | noise | short | never requested |
| `$01`-`$05` | - | noise | short | drum sounds; neither song has a drum part, so never heard |

Neither song uses the triangle or the drum channel. In both, each channel
adds up to the same length per pass, which is a check that the listings
follow the data the way the driver does.

## Channels

| Channel | Use | Registers |
|---|---|---|
| 0 | music, pulse 1 | `$4000-$4003` |
| 1 | music, pulse 2 | `$4004-$4007` |
| 2 | music, triangle | `$4008`, `$400A`, `$400B` |
| 3 | drums: start noise sounds on channel 5 or DMC samples | `$4010-$4013` |
| 4 | sound effects on pulse 1 (takes over from channel 0, which is restored afterwards) | `$4000-$4003` |
| 5 | noise | `$400C`, `$400E`, `$400F` |

Only the standard APU registers `$4000-$4015` are written. The OneBus chip's
extra sound channels are not used.

A sound takes a channel only if its number is at least that of the sound
already playing there. Sounds `$28-$36` (music) first clear every channel.

## Sound headers

`snd_sound_headers` (`$8B11`) has one word per sound (0 = none). A header
starts with a count (channels - 1), followed by one (channel, stream
pointer) triple per channel. The music streams are in bank 0E from `$DC24`.
The DMC samples (`snd_dmc_table`, `$8A54`) also point into `$C000-$DC40`.

## Music streams (channels 0-2)

| Byte | Meaning |
|---|---|
| `$00-$BF` | note: high nibble = pitch 0-11 (C upward), low nibble n = length (n+1) × length unit |
| `$Cn` | rest |
| `$Dn` | instrument, and length unit = n. Pulse: three more bytes (duty/volume, envelope, fade/release); triangle: one (linear counter) |
| `$E0-$E5` | octave |
| `$E6 x` | length unit |
| `$E7 x` | volume envelope |
| `$E8 x` | release point |
| `$E9 x` | duty / alternate duty |
| `$EA x` | transpose (bit 7 = down) |
| `$EB id, x` | pitch envelope (id 0 = off) |
| `$EC n` | echo (0 = off) |
| `$ED x`, `$EF x` | detune |
| `$EE x` | sets a value only unused code reads |
| `$F0-$FA` | volume reduction |
| `$FB` | loop start |
| `$FC` | clear the "in call" flag |
| `$FD addr` | call; a bare `$FD` returns |
| `$FE n` | loop back to `$FB`, n times in all; `$FE $FF addr` jumps |
| `$FF` | end |

Pitches come from `snd_pitch_table` (`$882E`): 36 periods a semitone apart,
shifted right for higher octaves. Note 0 of the base octave is at `$8846`.

## Drum channel (3)

The same layout as music:
* the note's high nibble picks a drum through `snd_drum_map` (`$8800`): noise
  sounds 1-5 on channel 5, or DMC samples;
* `$Dn` sets the length unit and turns sample mode off;
* `$En` turns sample mode on;
* `$F0-$FA` wait and stop the DMC.

## Sound-effect streams (channel 4, and any stream whose first byte is below `$10`)

* `$0n`: setup, length unit = n. Pulse: two bytes for `$4000` and `$4001`
  (`$88` = no sweep). Triangle: one byte for `$4008`.
* Other bytes below `$FB` are notes:
  * pulse: volume in the high nibble, period high bits in the low nibble,
    then a period low byte;
  * noise: volume and noise period.
* `$FB-$FF` work as in music.

## Envelopes

`snd_envelope_ptrs` (`$888A`) holds 49 tables, used both for volume and for
pitch. Each byte holds hold time (high nibble, when the byte is `$10` or
more) and a volume or pitch step (low nibble). `$FB-$FD` mark a loop point,
`$FE n` repeats and `$FF` ends.

## Loose ends

* `snd_paused` (`$647B`) is checked but never written.
* An echo history at `$64D3-$64DE` would overlap `sound_request` (`$64DF`)
  on channel 1. The effect is probably never used there.
* Requests that map to sounds `$2F-$36` would read past the header table.
