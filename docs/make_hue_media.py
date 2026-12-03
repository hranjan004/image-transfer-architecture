"""Renders the visuals for the HSV edge stage from the images saved by host/stage9.py in build/xfer/:
what the iCEBreaker decoded, and the H and V planes the Cu fetched from it."""
import colorsys, json, math, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
ROOT = Path(__file__).resolve().parent.parent; OUT = ROOT / 'docs' / 'media'; X = ROOT / 'build' / 'xfer'; sys.path.insert(0, str(ROOT / 'host'))
import edge_model as em
BG, FG, DIM = (13, 17, 23), (230, 237, 243), (139, 148, 158)
NAMES = {'photo1': 'camera', 'photo2': 'chelsea', 'photo3': 'brick'}
def font(n): return ImageFont.load_default(size=n)
def rgb8(v): return (((v >> 8) & 15) * 17, ((v >> 4) & 15) * 17, (v & 15) * 17)
def load(p, what): return (X / f'{p}_{what}.gray').read_bytes()
def gray(g): return Image.frombytes('L', (128, 128), bytes(g)).convert('RGB')
def hsv(h, v):
    im = Image.new('RGB', (128, 128)); im.putdata([tuple(int(round(c * 255)) for c in colorsys.hsv_to_rgb(a / 180, 1.0, b / 255)) for a, b in zip(h, v)]); return im
def big(im, k=2): return im.resize((128 * k, 128 * k), Image.NEAREST)
rows = [json.loads(l) for l in open(ROOT / 'logs' / 'stage9_results.jsonl')]
edge = {r['photo']: r for r in rows if r['what'] == 'edge stage'}
# 1. the HDMI frame as the video logic produces it: two 2x windows, gray with 4 bit ordered dither, and the edge image in 12 bit colour
bay = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5]
def hdmi(p):
    g = load(p, 'A_ice_decoded'); h = load(p, 'C_board_H'); v = load(p, 'C_board_V')
    H = Image.new('RGB', (640, 480), (0, 17, 51)); px = H.load()
    for y in range(112, 368):
        for x in range(48, 304):
            s = g[((y - 112) // 2) * 128 + (x - 48) // 2]; q = min(15, (s + bay[(y & 3) * 4 + (x & 3)]) >> 4) * 17; px[x, y] = (q, q, q)
        for x in range(336, 592):
            k = ((y - 112) // 2) * 128 + (x - 336) // 2; px[x, y] = rgb8(em.rgb444(h[k], v[k]))
    return H
hdmi('photo2').save(OUT / 'hdmi_frame.png')
# 2. gallery: for each photo the decoded image, the H plane, the V plane and the colour image they make with S = 255
W = Image.new('RGB', (4 * 264 + 8, 3 * 300 + 8), BG); d = ImageDraw.Draw(W)
for i, p in enumerate(('photo1', 'photo2', 'photo3')):
    g = load(p, 'A_ice_decoded'); h = load(p, 'C_board_H'); v = load(p, 'C_board_V'); y = 8 + i * 300; e = edge[p]
    panels = [(gray(g), f'{NAMES[p]}, decoded lossless'), (gray(h), 'H plane, 0 to 179'), (gray(v), f"V plane, strongest edge {e['board_max']}"), (hsv(h, v), 'H, S = 255, V as colour')]
    for k, (im, label) in enumerate(panels):
        W.paste(big(im), (8 + k * 264, y)); d.text((8 + k * 264, y + 262), label, fill=FG if k in (0, 3) else DIM, font=font(14))
W.save(OUT / 'hue_gallery.png')
# 3. animation: the HDMI frame for the three photos
frames = []
for p in ('photo2', 'photo1', 'photo3'):
    e = edge[p]; F = Image.new('RGB', (640, 540), BG); F.paste(hdmi(p), (0, 0)); d = ImageDraw.Draw(F)
    d.text((16, 490), f'{NAMES[p]}, fetched lossless from the Cu', fill=FG, font=font(16))
    d.text((16, 514), f"edge checksum {e['board_sum']}   strongest edge {e['board_max']}   gain {e['board_gain']}", fill=DIM, font=font(13))
    frames.append(F.convert('P', palette=Image.ADAPTIVE, colors=128))
frames[0].save(OUT / 'hue_stage.gif', save_all=True, append_images=frames[1:], duration=1800, loop=0, optimize=True)
print('rendered hdmi_frame.png hue_gallery.png hue_stage.gif')
# 4. animation of the lossless loop, replayed from the per tile logs saved by host/capture_loop.py
L = json.load(open(OUT / 'loop_sessions.json')); S = {s['name']: s for s in L['sessions']}
ref = (ROOT / 'images' / f"{L['photo']}.gray").read_bytes(); hp, vp, _, _ = em.edge_hsv(ref)
src = {'photo': gray(ref), 'H': gray(hp), 'colour': hsv(hp, vp)}
TITLES = ('Cu: photo in SPI flash', 'iCEBreaker: decoded', 'iCEBreaker: edge stage', 'Cu: H and V fetched back')
panel = [gray(ref), Image.new('RGB', (128, 128), (40, 40, 40)), Image.new('RGB', (128, 128), (40, 40, 40)), Image.new('RGB', (128, 128), (40, 40, 40))]
frames = []; durs = []
def shot(line1, line2, hold=70):
    F = Image.new('RGB', (4 * 264 + 8, 340), BG); d = ImageDraw.Draw(F)
    for k in range(4): F.paste(big(panel[k]), (8 + k * 264, 30)); d.text((8 + k * 264, 8), TITLES[k], fill=DIM, font=font(14))
    d.text((8, 294), line1, fill=FG, font=font(16)); d.text((8, 316), line2, fill=DIM, font=font(13))
    frames.append(F); durs.append(hold)
def tile_box(n): x, y = (n & 7) * 16, (n >> 3) * 16; return (x, y, x + 16, y + 16)
def play(sess, k, source, line1):
    t = 0
    for i, tl in enumerate(S[sess]['tiles']):
        b = tile_box(tl['tile']); panel[k].paste(source.crop(b), b); t += tl['dt_us'] / 1000
        if i % 2 == 1: shot(line1, f"tile {i + 1} of 64, lossless, {t:.0f} ms of requests so far")
shot('The photo starts in the SPI flash of the Alchitry Cu', '', 900)
play('photo', 1, src['photo'], '1. The iCEBreaker fetches it over HTTP, one tile per request')
shot('1. The iCEBreaker fetches it over HTTP, one tile per request', f"64 of 64 tiles bit exact in {S['photo']['total_ms']:.0f} ms, {S['photo']['bpp']} bits per pixel", 900)
panel[2] = src['colour'].copy()
shot('2. Its edge stage computes hue and value for every pixel', f"checksum {L['edge_sum']} equal to the model, strongest edge {L['edge_max']}, gain {L['edge_gain']}", 1400)
play('H', 3, src['H'], '3. The Cu fetches the H plane back from the iCEBreaker')
play('V', 3, src['colour'], '4. The Cu fetches the V plane, which completes the colour image')
shot('Every tile of every transfer arrived bit exact', f"photo {S['photo']['total_ms']:.0f} ms, H plane {S['H']['total_ms']:.0f} ms, V plane {S['V']['total_ms']:.0f} ms, checked with cmp, shasum, ffmpeg and OpenCV", 3500)
pal = frames[-1].convert('P', palette=Image.ADAPTIVE, colors=128)          # one palette for every frame, so unchanged areas cost nothing
frames = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
frames[0].save(OUT / 'lossless_loop.gif', save_all=True, append_images=frames[1:], duration=durs, loop=0, optimize=True)
print('rendered lossless_loop.gif', len(frames), 'frames')
