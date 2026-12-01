"""Renders the visuals for the HSV edge stage from the images the iCEBreaker decoded (saved by host/stage8.py)
and the bit exact model of the edge logic. The board's checksum of each edge image matched this model."""
import json, math, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
ROOT = Path(__file__).resolve().parent.parent; OUT = ROOT / 'docs' / 'media'; sys.path.insert(0, str(ROOT / 'host'))
from edge_model import edge_rgb, pixel
BG, FG, DIM = (13, 17, 23), (230, 237, 243), (139, 148, 158)
LEVEL = [(63, 185, 80), (163, 201, 58), (227, 179, 65), (240, 136, 62), (248, 81, 73)]
NAMES = {'photo1': 'camera', 'photo2': 'chelsea', 'photo3': 'brick'}
def font(n): return ImageFont.load_default(size=n)
def rgb8(v): return (((v >> 8) & 15) * 17, ((v >> 4) & 15) * 17, (v & 15) * 17)
def load(photo, lvl): return (ROOT / 'build' / f'edge_{photo}_{lvl}.bin').read_bytes()
def gray(g): return Image.frombytes('L', (128, 128), g).convert('RGB')
def hue(g):
    im = Image.new('RGB', (128, 128)); im.putdata([rgb8(v) for v in edge_rgb(g)]); return im
def big(im, k=2): return im.resize((128 * k, 128 * k), Image.NEAREST)
rows = [json.loads(l) for l in open(ROOT / 'logs' / 'stage8_results.jsonl')]
res = {(r['photo'], r['level']): r for r in rows}
def key(d, cx, cy, r0, r1):
    # colour key: the colour the logic gives a strong edge whose gradient points in each direction
    for a in range(0, 3600, 5):
        t = math.radians(a / 10); c = rgb8(pixel(int(600 * math.cos(t)), int(600 * math.sin(t))))
        d.line((cx + r0 * math.cos(t), cy - r0 * math.sin(t), cx + r1 * math.cos(t), cy - r1 * math.sin(t)), fill=c, width=3)
# 1. the HDMI frame as the video logic produces it: two 2x windows, gray with 4 bit ordered dither, and the edge image
bay = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5]
def hdmi(g):
    H = Image.new('RGB', (640, 480), (0, 17, 51)); px = H.load(); e = edge_rgb(g)
    for y in range(112, 368):
        for x in range(48, 304):
            v = g[((y - 112) // 2) * 128 + (x - 48) // 2]; q = min(15, (v + bay[(y & 3) * 4 + (x & 3)]) >> 4) * 17; px[x, y] = (q, q, q)
        for x in range(336, 592): px[x, y] = rgb8(e[((y - 112) // 2) * 128 + (x - 336) // 2])
    return H
hdmi(load('photo2', 'lossless')).save(OUT / 'hdmi_frame.png')
# 2. gallery: the three sample photos as decoded lossless by the iCEBreaker, with their edge images
W = Image.new('RGB', (3 * 536 + 16, 330), BG); d = ImageDraw.Draw(W)
for i, p in enumerate(('photo1', 'photo2', 'photo3')):
    g = load(p, 'lossless'); x = 16 + i * 536
    W.paste(big(gray(g)), (x, 16)); W.paste(big(hue(g)), (x + 264, 16))
    d.text((x, 282), f'{NAMES[p]}, decoded lossless', fill=FG, font=font(15)); d.text((x, 304), f"edge image checksum {res[(p, 'lossless')]['board_sum']}, board and model agree", fill=DIM, font=font(13))
W.save(OUT / 'hue_gallery.png')
# 3. what compression does to the edges: the camera image at the five levels
W = Image.new('RGB', (5 * 272 + 16, 600), BG); d = ImageDraw.Draw(W)
for L in range(5):
    lvl = 'lossless' if L == 0 else f'L{L}'; g = load('photo1', lvl); x = 16 + L * 272; r = res[('photo1', lvl)]
    W.paste(big(gray(g)), (x, 16)); W.paste(big(hue(g)), (x, 280))
    ps = 'lossless' if L == 0 else f"{r['psnr_db']:.1f} dB"
    d.text((x, 544), f'Level {L}', fill=LEVEL[L], font=font(18)); d.text((x, 568), f"{ps}, {r['lit_pct']:.0f}% of pixels coloured", fill=FG, font=font(14))
W.save(OUT / 'hue_levels.png')
# 4. animation: the HDMI frame for each photo at each level, with the colour key
frames = []
for p in ('photo2', 'photo1', 'photo3'):
    for L in range(5):
        lvl = 'lossless' if L == 0 else f'L{L}'; r = res[(p, lvl)]
        F = Image.new('RGB', (640, 560), BG); F.paste(hdmi(load(p, lvl)), (0, 0)); d = ImageDraw.Draw(F)
        d.text((16, 492), f'{NAMES[p]}  level {L}', fill=LEVEL[L], font=font(18))
        d.text((16, 520), ('lossless' if L == 0 else f"{r['psnr_db']:.1f} dB") + f"   edge checksum {r['board_sum']}", fill=FG, font=font(14))
        key(d, 590, 520, 14, 30); d.text((440, 512), 'edge direction', fill=DIM, font=font(13))
        frames.append(F.convert('P', palette=Image.ADAPTIVE, colors=128))
frames[0].save(OUT / 'hue_stage.gif', save_all=True, append_images=frames[1:], duration=1100, loop=0, optimize=True)
print('rendered', [f.name for f in sorted(OUT.glob('hue_*'))], 'and hdmi_frame.png')
