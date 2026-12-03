"""Stage 1: full system RTL simulation of both SoCs with the real firmware, checked against the Mac reference."""
import sys, subprocess, struct, zlib, os
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent / 'host'))
from relay import *
os.chdir(ROOT)
def hexfile(path, data):
    open(path, 'w').write(''.join('%02x\n' % b for b in data) or '00\n')
def frames_of(path):
    data = bytes(int(l, 16) for l in open(path) if l.strip())
    out = []; bad = 0
    for raw in data.split(b'\0'):
        if not raw: continue
        d = cobs_dec(raw)
        if len(d) < 7 or struct.unpack('<I', d[-4:])[0] != zlib.crc32(d[:-4]): bad += 1; continue
        out.append((d[0], d[1], d[2], d[3:-4]))
    return out, bad, len(data)
def run(name, client, img_id, mode, ntiles, ref_img, upload, ms):
    start = frame(T_CTRL, 7, 0, b'S' + bytes([img_id, mode, ntiles]) + struct.pack('<I', 2000000))
    up = b''.join(frame(T_CTRL, 1 + (i % 200), 0, b'U' + struct.pack('<H', off) + upload[off:off + 96]) for i, off in enumerate(range(0, len(upload), 96)))
    stim_ice = up + (start if client == 'ice' else b''); stim_cu = start if client == 'cu' else b''
    hexfile('build/stim_ice.hex', stim_ice); hexfile('build/stim_cu.hex', stim_cu)
    out = subprocess.run(['build/obj_sim/Vtb', f'+ncu={len(stim_cu)}', f'+nice={len(stim_ice)}', f'+ms={ms}'], capture_output=True, text=True)
    print(name, '|', out.stdout.strip().splitlines()[-2] if out.stdout.strip() else out.stderr[-300:])
    fc, bad_c, nb_c = frames_of('build/sim_cu_tx.hex'); fi, bad_i, nb_i = frames_of('build/sim_ice_tx.hex')
    logs = [f[3] for f in (fc if client == 'cu' else fi) if f[0] & 15 == T_LOG]
    acks = [f for f in fi if f[0] & 15 == T_CTRLACK]
    tiles = [struct.unpack('<BBBHIIIIB', p[1:23]) for p in logs if p[:1] == b'T']
    summ = [struct.unpack('<BBBBBIIIB', p[1:19]) for p in logs if p[:1] == b'R']
    hello = [p[1:].decode() for p in logs if p[:1] == b'H']
    ok = bad_c == 0 and bad_i == 0 and len(tiles) == ntiles and len(summ) >= 1
    for (n, lvl, fl, nb, dt, crc, sse, tend, margin) in tiles:
        rn, rec, rsse = ref_encode(tile_of(ref_img, n), lvl)
        good = (fl & 9) == 9 and rn == nb and zlib.crc32(rec) == crc and rsse == sse
        ok &= good
        print(f'   tile {n} level {lvl} bytes {nb} (ref {rn}) dt {dt} us sse {sse} (ref {rsse}) crc {"match" if zlib.crc32(rec) == crc else "MISMATCH"} flags {fl:04b}')
    print(f'   frames with valid hardware CRC-32: cu {len(fc)} ice {len(fi)}; bad frames cu {bad_c} ice {bad_i}; upload acks {sum(1 for a in acks if a[3][:2] == b"U" + bytes([1]))}; hello "{hello[0].strip() if hello else None}"')
    if summ: print(f'   summary done={summ[0][0]} missed={summ[0][1]} crc_bad={summ[0][2]} fail={summ[0][3]} retx={summ[0][4]} total_us={summ[0][5]} a_us={summ[0][7]} board={summ[0][8]}')
    if client == 'ice':
        allfb = [tuple(map(int, l.split())) for l in open('build/sim_fb.txt')]
        fb = [(a, d) for s_, a, d in allfb if s_ == 0]; col = {a: d for s_, a, d in allfb if s_ == 1}
        img = {}
        for a, d in fb: img[a] = d
        exp = {}
        for (n, lvl, *_r) in tiles:
            _, rec, _ = ref_encode(tile_of(ref_img, n), lvl)
            for y in range(16):
                for x in range(16): exp[((n >> 3) * 16 + y) * 128 + (n & 7) * 16 + x] = rec[y * 16 + x]
        fbok = img == exp
        print(f'   framebuffer writes {len(fb)}, contents match decoded tiles: {fbok}'); ok &= fbok
        from edge_model import edge_rgb
        copy = bytearray(PRELOAD)
        for a, d in exp.items(): copy[a] = d
        want = edge_rgb(bytes(copy)); edok = len(col) == 16384 and all(col.get(a) == want[a] for a in range(16384))
        print(f'   HSV edge stage wrote {len(col)} colour pixels, all match the reference model: {edok}'); ok &= edok
    print('   RESULT', 'PASS' if ok else 'FAIL'); return ok
photo = open(ROOT / 'images' / 'photo1.gray', 'rb').read()
# external RAM of the simulated iCEBreaker: empty store, a photo standing in for the last decoded image, the edge stage tables
import edge_model
PRELOAD = open(ROOT / 'images' / 'photo3.gray', 'rb').read()
ext = bytes(16384) + PRELOAD + edge_model.tables_blob(); ext += bytes(65536 - len(ext))
open('build/ext_init.hex', 'w').write(''.join('%08x\n' % int.from_bytes(ext[i:i + 4], 'little') for i in range(0, 65536, 4)))
subprocess.run('verilator --binary --timing -j 4 -O2 -DSIM -Wno-fatal -Wno-lint -Wno-style --top-module tb --Mdir build/obj_sim sim/tb.sv rtl/soc_core.v rtl/edge_hsv.v rtl/picorv32.v > build/verilator.log 2>&1', shell=True, check=True)
subprocess.run([sys.executable, 'host/make_flash_img.py', 'images/photo2.gray', 'build/cu_flash_img.bin'], check=True)
open('build/flash_img.hex', 'w').write(''.join('%02x\n' % b for b in open('build/cu_flash_img.bin', 'rb').read()))
a = run('cu client, iCEBreaker serves uploaded photo, adaptive', 'cu', 200, 0, 4, photo, photo[:2048], 330)
b = run('iCEBreaker client, Cu serves synthetic card, fixed L1', 'ice', 3, 2, 4, synth_image(3), b'', 400)
c = run('iCEBreaker client, Cu serves synthetic card, lossless', 'ice', 5, 1, 3, synth_image(5), b'', 370)
photo2 = open(ROOT / 'images' / 'photo2.gray', 'rb').read()
d = run('iCEBreaker client, Cu serves photo2 from its SPI flash model, fixed L1', 'ice', 200, 2, 4, photo2, b'', 410)
hp, vp, gmax, _ = edge_model.edge_hsv(PRELOAD)
vp = bytes(edge_model.value(edge_model.mag(*edge_model.gradients(PRELOAD, x, y)), 4096) for y in range(128) for x in range(128))   # no full run yet: gain at its reset value
e = run('Cu client fetches the image the iCEBreaker holds as decoded (id 201), lossless', 'cu', 201, 1, 3, PRELOAD, b'', 330)
f = run('Cu client fetches the H plane of the edge stage (id 202), lossless', 'cu', 202, 1, 4, hp, b'', 330)
g = run('Cu client fetches the V plane of the edge stage (id 203), lossless', 'cu', 203, 1, 4, vp, b'', 330)
sys.exit(0 if a and b and c and d and e and f and g else 1)
