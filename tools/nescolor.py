"""Approximate RGB values for NES colour numbers."""


HUE_DEG = {1: 225, 2: 250, 3: 275, 4: 300, 5: 335, 6: 5, 7: 25, 8: 55,
           9: 100, 10: 125, 11: 150, 12: 190}


def nes_rgb(c):
    """Rough RGB for NES colour c: an HSV model with hand-set hue angles,
    used only to rank how close two colours look."""
    import colorsys
    hue, lum = c & 0x0F, (c >> 4) & 3
    if hue in (0x0E, 0x0F) or c in (0x0D, 0x1D):
        return (0, 0, 0)
    if hue == 0 or hue == 0x0D:
        v = ([0.40, 0.70, 1.0, 1.0] if hue == 0 else [0, 0, 0.30, 0.65])[lum]
        return (int(255 * v),) * 3
    sat = [1.0, 1.0, 0.70, 0.30][lum]
    val = [0.45, 0.75, 1.0, 1.0][lum]
    r, g, b = colorsys.hsv_to_rgb(HUE_DEG[hue] / 360.0, sat, val)
    return (int(255 * r), int(255 * g), int(255 * b))
