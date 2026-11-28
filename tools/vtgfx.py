"""VT03 16-colour tile helpers.

In the 16-colour mode the game turns on ($2010 = $06), a tile is 32 bytes:
the first 16 are an ordinary 2-bit tile (planes 0 and 1), the next 16 hold
planes 2 and 3 in the same layout.  A 1 KiB CHR bank number N therefore
selects 64 tiles = 2 KiB of ROM starting at N * $800 (with no outer bank
bits set, which is how this game runs).

The 4-bit pixel p and the 2-bit palette number a select palette RAM entry
(p >> 2) << 5 | sprite << 4 | a << 2 | (p & 3); colour 0 of each group of
four is transparent for pixels whose low and high pairs are both 0.  With
$2010 bit 7 clear (as in this game) the entries are ordinary NES colour
numbers.
"""


def tile16(rom, offset):
    """8x8 list of 4-bit pixels for the 32-byte tile at offset."""
    t = rom[offset:offset + 32]
    rows = []
    for y in range(8):
        p0, p1, p2, p3 = t[y], t[y + 8], t[16 + y], t[24 + y]
        rows.append([((p0 >> (7 - x)) & 1) | (((p1 >> (7 - x)) & 1) << 1) |
                     (((p2 >> (7 - x)) & 1) << 2) | (((p3 >> (7 - x)) & 1) << 3)
                     for x in range(8)])
    return rows


def chr_tile_offset(banks1k, ppu_tile):
    """ROM offset of PPU pattern tile number ppu_tile (0-511) given the eight
    1 KiB bank numbers for PPU $0000-$1FFF."""
    bank = banks1k[ppu_tile >> 6]
    return bank * 0x800 + (ppu_tile & 63) * 32


def pal_index(pixel, attr, sprite):
    return (pixel >> 2) << 5 | (0x10 if sprite else 0) | attr << 2 | (pixel & 3)


def encode2(rows):
    """16-byte NES tile from 8x8 2-bit pixels."""
    lo = bytearray(8)
    hi = bytearray(8)
    for y in range(8):
        for x in range(8):
            v = rows[y][x]
            lo[y] |= (v & 1) << (7 - x)
            hi[y] |= ((v >> 1) & 1) << (7 - x)
    return bytes(lo + hi)
