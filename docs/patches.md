# IPS patches

`tools/make_ips.py` builds small IPS patches from your ROM. An IPS file holds
only the bytes a patch changes, so a patch can be shared without the game.
Apply it with any IPS patcher (Lunar IPS, Floating IPS, ...) to the matching
ROM.

```
python3 tools/convert_mmc3.py ptb.nes        # only needed for the MMC3 patch
python3 tools/make_ips.py ptb.nes            # writes build/patches/*.ips
```

| Patch | For | What it does |
|---|---|---|
| `choose_opponent_onebus.ips` | your original dump | pick the opponent a game starts with |
| `choose_opponent_mmc3.ips` | the MMC3 conversion | the same, for the converted ROM |

## choose_opponent

The game has three opponents, met in order by winning: Nerual (robot),
Lexan and Skip. This patch lets a game start with any of them. Hold the
button while a game starts: at power-on, at reset, or after a lost match.

| Hold | Opponent |
|---|---|
| nothing | Nerual |
| Left | Lexan |
| Right | Skip |

Winning still moves on to the next opponent, and the name sign follows,
because the game's own code reads the same `opponent_index` (`$05D2`).

How it works: sub-state `$44` starts with `JSR $DA9A`, which clears the
play variables including `opponent_index`. The patch points that JSR at
about 30 bytes of new code in the unused zero fill at `$FF00` of bank 0F.
The new code calls `$DA9A`, then stores 0, 1 or 2 in `$05D2` from the held
direction. On the OneBus ROM, the new code's opcode bytes are stored with
bits 5 and 6 swapped like every other opcode on that cartridge. The MMC3
patch stores them plainly.

Checked by applying both patches and starting a game with each choice: the
sign showed Nerual, Lexan and Skip, and the matching opponent sat at the
far end of the table.
