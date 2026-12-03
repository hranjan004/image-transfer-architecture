"""Bit exact model of rtl/edge_hsv.v, the HSV edge stage.

  Gx, Gy  3x3 Sobel on the decoded image, border pixels replicated
  mag     sqrt(Gx^2 + Gy^2) through a 2048 row table (fine rows below 65536, coarse rows above)
  H       179 * (atan2(Gy, Gx) + pi) / (2 * pi), from a 2048 entry octant table after normalising the gradients
  V       255 * sigmoid(8 * (mag / max - 0.5)), from a 512 entry table, with gain = 4096 * 511 / max
  S       255

The three tables are written to the iCEBreaker's SPRAM by the relay. tables_blob() is that memory image."""
import math
SQRT_AT, HUE_AT, VALUE_AT, TILE_AT = 0x8000, 0x9000, 0x9800, 0xA000      # byte offsets in the iCEBreaker's external RAM
def sqrt_table():
    t = [int(round(math.sqrt(r * 64 + 32))) for r in range(1024)] + [int(round(math.sqrt(r * 2048 + 1024))) for r in range(1024)]
    t[0] = 0; return t
def hue_table():      # index {hi[4:0], lo[5:0]}: atan(lo / hi) at the cell centre, in 1/8 hue units
    return [int(round(8 * 179 * math.atan2((i & 63) + 0.5, 32 + (i >> 6) + 0.5) / (2 * math.pi))) for i in range(2048)]
def value_table():
    return [int(255 / (1 + math.exp(-8 * (i / 511 - 0.5)))) for i in range(512)]
SQRT, HUE, VALUE = sqrt_table(), hue_table(), value_table()
def tables_blob():
    """Bytes for external RAM offset 0x8000 onward: sqrt table (16 bit little endian), hue table, value table."""
    b = b''.join(v.to_bytes(2, 'little') for v in SQRT) + bytes(HUE) + bytes(VALUE)
    assert len(b) == VALUE_AT + 512 - SQRT_AT; return b
def clamp(v): return 0 if v < 0 else 127 if v > 127 else v
def gradients(img, x, y):
    gx = gy = 0
    for ky in range(3):
        for kx in range(3):
            p = img[clamp(y + ky - 1) * 128 + clamp(x + kx - 1)]
            if kx == 0: gx -= 2 * p if ky == 1 else p
            if kx == 2: gx += 2 * p if ky == 1 else p
            if ky == 0: gy -= 2 * p if kx == 1 else p
            if ky == 2: gy += 2 * p if kx == 1 else p
    return gx, gy
def mag(gx, gy):
    s = gx * gx + gy * gy
    return SQRT[s >> 6] if s < 65536 else SQRT[1024 + min(s >> 11, 1023)]
def hue(gx, gy):
    ax, ay = abs(gx), abs(gy); msb = max((ax | ay).bit_length() - 1, 0)
    hi, lo = max(ax, ay), min(ax, ay); swap = ay > ax
    if msb >= 5: hi >>= msb - 5; lo >>= msb - 5
    else: hi <<= 5 - msb; lo <<= 5 - msb
    t = HUE[((hi & 31) << 6) | (lo & 63)]
    a = 358 - t if swap else t
    h8 = (a if gy < 0 else 1432 - a) if gx < 0 else (716 - a if gy < 0 else 716 + a)
    return (h8 + 4) >> 3
def gain_for(gmax):
    if gmax <= 0: return 65535
    return min(65535, max(1, (2093056 + (gmax >> 1)) // gmax))          # round(4096 * 511 / max)
def value(m, gain): return VALUE[min((m * gain) >> 12, 511)]
def rgb444(h, v):
    """HSV to the 12 bit colour on the DVI Pmod, S = 255. Hue 0..179 has six sectors of 30."""
    s, f = h // 30, h % 30
    q = ((v * (30 - f) * 8739) >> 18) >> 4; t = ((v * f * 8739) >> 18) >> 4; v >>= 4
    r, g, b = [(v, t, 0), (q, v, 0), (0, v, t), (0, q, v), (t, 0, v), (v, 0, q)][s]
    return (r << 8) | (g << 4) | b
def edge_hsv(img):
    """Returns (H plane, V plane, max magnitude, gain) for a 128x128 image."""
    g = [gradients(img, x, y) for y in range(128) for x in range(128)]
    m = [mag(gx, gy) for gx, gy in g]; gmax = max(m); gain = gain_for(gmax)
    return bytes(hue(gx, gy) for gx, gy in g), bytes(value(k, gain) for k in m), gmax, gain
def edge_rgb(img):
    h, v, _, _ = edge_hsv(img); return [rgb444(a, b) for a, b in zip(h, v)]
def checksum(h, v):
    a = 0
    for x, y in zip(h, v): a = (((a << 1) | (a >> 31)) & 0xffffffff) ^ ((x << 8) | y)
    return a
if __name__ == '__main__':
    err = []; same = n = 0
    for gx in range(-1020, 1021, 3):
        for gy in range(-1020, 1021, 3):
            if gx * gx + gy * gy < 64: continue
            exact = 179 * (math.atan2(gy, gx) + math.pi) / (2 * math.pi); h = hue(gx, gy); d = abs(h - exact); err.append(min(d, 179 - d))
            n += 1; same += h % 179 == round(exact) % 179
    print(f'hue against 179 * (atan2 + pi) / (2 * pi) over {n} gradient pairs: equal to the rounded exact value {100 * same / n:.2f}%, mean error {sum(err) / n:.3f}, max {max(err):.2f} hue units (1 unit = 2 degrees)')
    e = max(abs(mag(gx, gy) - math.hypot(gx, gy)) for gx in range(0, 1021, 5) for gy in range(0, 1021, 5) if gx * gx + gy * gy >= 64)
    print(f'magnitude table: max error {e:.2f} for magnitudes of 8 and above')
    assert all((x * 8739) >> 18 == x // 30 for x in range(0, 7651)); print('division by 30 as (x * 8739) >> 18 is exact for every product used')
