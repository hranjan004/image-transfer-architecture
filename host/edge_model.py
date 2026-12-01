"""Bit exact model of rtl/edge_hsv.v: 3x3 Sobel with edge replication, octant arctangent approximation
(hue in 96 steps of 3.75 degrees), sigmoid value table, HSV to 12 bit RGB with full saturation."""
import math
SIG = [int(15 / (1 + math.exp(-((i * 32 + 16) - 176) / 40)) + 0.5) for i in range(64)]
BASE = [1, 3, 5, 6, 8, 9, 10, 12]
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
def hue96(gx, gy):
    ax, ay = abs(gx), abs(gy); mx, mn = max(ax, ay), min(ax, ay)
    k = sum(1 for t in range(1, 8) if (mn << 3) >= t * mx)
    th = BASE[k] if ax >= ay else 24 - BASE[k]
    if gx < 0: th = 48 - th
    if gy < 0: th = (96 - th) % 96
    return th
def pixel(gx, gy):
    h = hue96(gx, gy); v = SIG[(abs(gx) + abs(gy)) >> 5]; s, f = h >> 4, h & 15
    q = (v * (16 - f)) >> 4; t = (v * f) >> 4
    r, g, b = [(v, t, 0), (q, v, 0), (0, v, t), (0, q, v), (t, 0, v), (v, 0, q)][s]
    return (r << 8) | (g << 4) | b
def edge_rgb(img): return [pixel(*gradients(img, x, y)) for y in range(128) for x in range(128)]
def checksum(rgb):
    a = 0
    for v in rgb: a = (((a << 1) | (a >> 31)) & 0xffffffff) ^ v
    return a
def verilog_sig(): return '\n'.join(f"      6'd{i}: sig = 4'd{v};" for i, v in enumerate(SIG))
if __name__ == '__main__':
    # accuracy of the arctangent approximation against the exact angle, over all gradient pairs on a grid
    err = []
    for gx in range(-1020, 1021, 12):
        for gy in range(-1020, 1021, 12):
            if gx == 0 and gy == 0: continue
            exact = math.degrees(math.atan2(gy, gx)) % 360; d = abs(hue96(gx, gy) * 3.75 - exact); err.append(min(d, 360 - d))
    print(f'hue error against atan2: mean {sum(err) / len(err):.2f} degrees, max {max(err):.2f} degrees over {len(err)} gradient pairs')
    print('sigmoid table', SIG[:14], '... then 15')
