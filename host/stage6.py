"""Both boards store a real photo. iCEBreaker: photo1 in SPRAM. Cu: photo2 in SPI flash. Sweeps in both directions."""
from boards import *
r, lat = open_boards(log=str(ROOT / 'logs' / 'stage6_frames.jsonl'))
out = open(ROOT / 'logs' / 'stage6_results.jsonl', 'w')
p1 = open(ROOT / 'images' / 'photo1.gray', 'rb').read(); p2 = open(ROOT / 'images' / 'photo2.gray', 'rb').read()
r.upload(1, p1); print(r.ping(0)); print(r.ping(1), flush=True)
DIR = (('Cu <- iCEBreaker photo1', 0, p1), ('iCEBreaker <- Cu photo2', 1, p2))
def run(tag, client, mode, dl, ref, rate=0, drop=0.0):
    r.rate, r.drop = rate, drop
    try: res, shown, _ = r.session(client, 200, mode, 64, dl, ref)
    finally: r.rate = r.drop = 0
    res['group'] = tag.split('|')[0].strip(); show(tag, res, out); return res
bad = 0
for name, c, ref in DIR:
    for lvl in range(5): bad += run(f'clean | {name} fixed L{lvl}', c, lvl + 1, 30000, ref)['mac_decode_crc_match'] != 64
for rate in (0, 12000, 8000, 6000, 4000):
    for name, c, ref in DIR:
        for mode, mn in ((0, 'adaptive'), (1, 'L0'), (3, 'L2'), (5, 'L4')):
            res = run(f'rate | {name} {rate or "unlimited"} B/s {mn}', c, mode, 4000, ref, rate=rate); bad += res['mac_decode_crc_match'] != res['tiles_logged']
for drop in (0.10, 0.20):
    for name, c, ref in DIR:
        res = run(f'loss | {name} {int(drop * 100)}% adaptive', c, 0, 6000, ref, drop=drop); bad += res['mac_decode_crc_match'] != res['tiles_logged']
res = run('hdmi | iCEBreaker decodes Cu photo2 lossless, left on screen', 1, 1, 30000, p2)
print('sessions with a board/Mac mismatch:', bad); print(r.ping(0)); print(r.ping(1))
