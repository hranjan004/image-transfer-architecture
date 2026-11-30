"""Renders the README visuals from recorded sessions and result logs. Every image is a pixel
reconstruction from logged data and the reference codec, not a camera photo."""
import ctypes, json, math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
ROOT = Path(__file__).resolve().parent.parent; OUT = ROOT / 'docs' / 'media'
lib = ctypes.CDLL(str(ROOT / 'build' / 'libcodec.dylib')); lib.synth_pixel.restype = ctypes.c_uint8
BG, FG, DIM = (13, 17, 23), (230, 237, 243), (139, 148, 158)
LEVEL = [(63, 185, 80), (163, 201, 58), (227, 179, 65), (240, 136, 62), (248, 81, 73)]
def font(n): return ImageFont.load_default(size=n)
def card(i): return bytes(lib.synth_pixel(i, x, y) for y in range(128) for x in range(128))
def tile_of(img, n):
    tx, ty = n & 7, n >> 3
    return b''.join(img[(ty * 16 + y) * 128 + tx * 16:(ty * 16 + y) * 128 + tx * 16 + 16] for y in range(16))
def enc(pix, level):
    out = ctypes.create_string_buffer(300); rec = ctypes.create_string_buffer(256); sse = ctypes.c_uint32()
    n = lib.tile_encode(pix, level, out, rec, ctypes.byref(sse)); return n, rec.raw, sse.value
img = card(3)
# 1. quality ladder
W = Image.new('RGB', (5 * 272 + 16, 340), BG); d = ImageDraw.Draw(W)
for L in range(5):
    im = Image.new('L', (128, 128)); nb = 0; sse = 0
    for t in range(64):
        n, rec, e = enc(tile_of(img, t), L); nb += n; sse += e
        im.paste(Image.frombytes('L', (16, 16), rec), ((t & 7) * 16, (t >> 3) * 16))
    x = 16 + L * 272; W.paste(im.resize((256, 256), Image.NEAREST).convert('RGB'), (x, 16))
    ps = 'lossless' if sse == 0 else f'{10 * math.log10(65025 / (sse / 16384)):.1f} dB'
    d.text((x, 280), f'Level {L}', fill=LEVEL[L], font=font(18)); d.text((x, 304), f'{nb * 8 / 16384:.2f} bits per pixel, {ps}', fill=FG, font=font(14))
W.save(OUT / 'quality_ladder.png')
# 2. transfer animations from real sessions
sess = json.load(open(OUT / 'sessions.json'))
def anim(s, path):
    frames = []; cur = Image.new('L', (128, 128), 40); tiles = s['tiles']; res = s['res']
    def frame(i, t):
        f = Image.new('RGB', (384, 384 + 76), BG); f.paste(cur.resize((384, 384), Image.NEAREST).convert('RGB'), (0, 0)); dd = ImageDraw.Draw(f)
        dd.text((8, 390), s['name'], fill=FG, font=font(16))
        dd.text((8, 412), f"tile {i + 1} of 64, level {t['level']}, {t['dt_us'] / 1000:.0f} ms" if t else f"{res['shown_tiles']} of 64 tiles, PSNR {res['psnr_db']:.1f} dB, {res['summary']['total_us'] / 1000:.0f} ms", fill=DIM, font=font(14))
        for k, tt in enumerate(tiles[:i + 1]): dd.rectangle((8 + k * 5.75, 438, 8 + k * 5.75 + 4, 452), fill=LEVEL[tt['level']])
        return f
    for i, t in enumerate(tiles):
        if t['ok'] and not t['late']:
            _, rec, _ = enc(tile_of(img, t['tile']), t['level']); cur.paste(Image.frombytes('L', (16, 16), rec), ((t['tile'] & 7) * 16, (t['tile'] >> 3) * 16))
        frames.append(frame(i, t))
    frames.append(frame(len(tiles) - 1, None))
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=[60] * (len(frames) - 1) + [2500], loop=0, optimize=True)
for s, name in zip(sess, ('transfer_clean.gif', 'transfer_6000.gif', 'transfer_4000.gif', 'transfer_loss10.gif')): anim(s, OUT / name)
# 3. the HDMI frame as the video logic produces it (4 bit ordered dither, 3x scale, 640x480)
bay = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5]
tiles = sess[0]['tiles']; fb = bytearray(16384)
for t in tiles:
    _, rec, _ = enc(tile_of(img, t['tile']), t['level'])
    for y in range(16):
        o = ((t['tile'] >> 3) * 16 + y) * 128 + (t['tile'] & 7) * 16; fb[o:o + 16] = rec[y * 16:y * 16 + 16]
H = Image.new('RGB', (640, 480), (0, 17, 51)); px = H.load()
for y in range(48, 432):
    for x in range(128, 512):
        v = fb[((y - 48) // 3) * 128 + (x - 128) // 3]; g = min(15, (v + bay[(y & 3) * 4 + (x & 3)]) >> 4) * 17; px[x, y] = (g, g, g)
H.save(OUT / 'hdmi_frame.png')
# 4. results chart: PSNR against link cap, adaptive and fixed levels, Cu fetching from the iCEBreaker
rows = [json.loads(l) for l in open(ROOT / 'logs' / 'stage7_results.jsonl')]
caps = ['unlimited', '12000', '8000', '6000', '4000']; series = [('adaptive', (88, 166, 255)), ('L0', LEVEL[0]), ('L2', LEVEL[2]), ('L4', LEVEL[4])]
C = Image.new('RGB', (900, 420), BG); d = ImageDraw.Draw(C)
d.text((20, 14), 'PSNR of the displayed image against link cap (4 s deadline, Cu fetching, missing tiles shown as gray)', fill=FG, font=font(14))
for gy in range(0, 61, 10):
    y = 360 - gy * 5; d.line((60, y, 880, y), fill=(48, 54, 61)); d.text((24, y - 8), f'{gy}', fill=DIM, font=font(12))
d.text((24, 44), 'dB', fill=DIM, font=font(12))
for ci, cap in enumerate(caps):
    for si, (sn, col) in enumerate(series):
        r = next(r for r in rows if r['group'] == 'rate' and 'Cu <- iCEBreaker' in r['tag'] and f' {cap} B/s {sn}' in r['tag'])
        v = min(r['psnr_db'], 60); x = 80 + ci * 160 + si * 34
        d.rectangle((x, 360 - v * 5, x + 28, 360), fill=col)
        d.text((x + 2, 360 - v * 5 - 16), 'inf' if r['psnr_db'] == float('inf') else f'{v:.0f}', fill=FG, font=font(11))
        if r['shown_tiles'] < 64: d.text((x + 2, 344), f"{r['shown_tiles']}", fill=BG, font=font(11))
    d.text((80 + ci * 160, 368), 'no cap' if cap == 'unlimited' else f'{int(cap):,} B/s', fill=FG, font=font(13))
for si, (sn, col) in enumerate(series):
    d.rectangle((80 + si * 150, 396, 94 + si * 150, 410), fill=col); d.text((100 + si * 150, 395), 'adaptive controller' if sn == 'adaptive' else f'fixed level {sn[1]}', fill=FG, font=font(13))
d.text((700, 395), 'number in bar = tiles shown if under 64', fill=DIM, font=font(11))
C.save(OUT / 'psnr_vs_cap.png')
print('media written:', sorted(p.name for p in OUT.iterdir()))
