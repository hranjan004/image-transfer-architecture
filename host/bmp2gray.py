import sys, struct
def load(path):
    d = open(path, 'rb').read()
    off, = struct.unpack_from('<I', d, 10); w, h = struct.unpack_from('<ii', d, 18); bpp, = struct.unpack_from('<H', d, 28)
    flip = h > 0; h = abs(h); bs = bpp // 8; stride = (w * bs + 3) & ~3
    out = bytearray(128 * 128)
    x0 = (w - 128) // 2; y0 = (h - 128) // 2
    for y in range(128):
        sy = y + y0; row = (h - 1 - sy) if flip else sy
        for x in range(128):
            p = off + row * stride + (x + x0) * bs
            b, g, r = d[p], d[p + 1], d[p + 2]
            out[y * 128 + x] = (77 * r + 150 * g + 29 * b) >> 8
    return bytes(out)
if __name__ == '__main__':
    open(sys.argv[2], 'wb').write(load(sys.argv[1]))
