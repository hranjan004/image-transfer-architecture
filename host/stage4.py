"""Stage 4: impairment sweeps, role swap, a long mixed run and clock drift, on the two real boards."""
import sys, time, statistics
from boards import *
r, lat = open_boards(log=str(ROOT / 'logs' / 'stage4_frames.jsonl'))
out = open(ROOT / 'logs' / 'stage4_results.jsonl', 'w')
photo = open(ROOT / 'images' / 'photo1.gray', 'rb').read(); card = synth_image(3)
r.upload(1, photo)
clock = []
def tick():
    for p in (0, 1):
        best = None
        for _ in range(5):
            t0 = time.monotonic(); i = r.ping(p); t1 = time.monotonic()
            if best is None or t1 - t0 < best[0]: best = (t1 - t0, (t0 + t1) / 2, i['board_us'])
        clock.append((p, best[1], best[2], best[0]))
def run(tag, client, img, mode, dl, ref, rate=0, drop=0.0, delay=0.0):
    r.rate, r.drop, r.delay = rate, drop, delay
    try: res, shown, _ = r.session(client, img, mode, 64, dl, ref)
    except TimeoutError as e:
        print(tag, 'CONTROL TIMEOUT', e, flush=True); r.rate = r.drop = r.delay = 0; time.sleep(1); r.pump(0.5); r.events.clear(); return None
    finally: r.rate = r.drop = r.delay = 0
    res['group'] = tag.split('|')[0].strip(); show(tag, res, out); return res
tick()
print('--- A: bandwidth cap sweep, Cu client, photo from the iCEBreaker, deadline 4000 ms', flush=True)
for rate in (0, 12000, 8000, 6000, 5000, 4000):
    for mode, name in ((0, 'adaptive'), (1, 'fixed L0'), (3, 'fixed L2'), (5, 'fixed L4')):
        run(f'A rate | {rate or "unlimited":>9} B/s {name}', 0, 200, mode, 4000, photo, rate=rate)
tick()
print('--- B: frame loss sweep, deadline 6000 ms', flush=True)
for drop in (0.02, 0.05, 0.10, 0.20):
    for mode, name in ((0, 'adaptive'), (1, 'fixed L0')):
        run(f'B loss | {int(drop * 100):2d}% {name}', 0, 200, mode, 6000, photo, drop=drop)
print('--- C: added one way delay, deadline 5000 ms', flush=True)
for d in (0.005, 0.020):
    for mode, name in ((0, 'adaptive'), (1, 'fixed L0')):
        run(f'C delay | {int(d * 1000):2d} ms {name}', 0, 200, mode, 5000, photo, delay=d)
print('--- D: roles swapped, iCEBreaker client, test card from the Cu', flush=True)
run('D swap | unlimited adaptive', 1, 3, 0, 4000, card)
run('D swap | 6000 B/s adaptive', 1, 3, 0, 4000, card, rate=6000)
run('D swap | 6000 B/s fixed L0', 1, 3, 1, 4000, card, rate=6000)
run('D swap | 10% loss adaptive', 1, 3, 0, 6000, card, drop=0.10)
tick()
print('--- E: long run, 60 adaptive images, link conditions change every 4 images', flush=True)
sched = [(0, 0.0), (8000, 0.0), (5000, 0.0), (12000, 0.05), (6000, 0.0), (0, 0.10), (4500, 0.0), (0, 0.02)]
t_long = time.monotonic(); ok = 0; mism = 0; ps = []; shown_total = 0
for k in range(60):
    rate, drop = sched[(k // 4) % len(sched)]
    client, img, ref = (0, 200, photo) if (k // 4) % 2 == 0 else (1, 3, card)
    res = run(f'E long | #{k:02d} {"cu " if client == 0 else "ice"} {rate or "unlim":>5} B/s {int(drop * 100):2d}% loss', client, img, 0, 4000, ref, rate=rate, drop=drop)
    if res:
        ok += 1; mism += res['mac_decode_crc_match'] != res['tiles_logged']; shown_total += res['shown_tiles']
        if res['psnr_db'] != float('inf'): ps.append(res['psnr_db'])
    if k % 10 == 9: tick()
tick()
print(f'long run: {ok}/60 sessions completed in {time.monotonic() - t_long:.0f} s, tiles shown {shown_total}/{60 * 64}, sessions with decode mismatch {mism}, median PSNR of lossy sessions {statistics.median(ps) if ps else None}', flush=True)
# clock rate of each board against the Mac clock (least squares slope), and against each other
def slope(p):
    pts = [(t, u) for q, t, u, _ in clock if q == p]
    u0 = pts[0][1]; xs = [t - pts[0][0] for t, _ in pts]; ys = [((u - u0) & 0xffffffff) / 1e6 for _, u in pts]
    mx, my = statistics.mean(xs), statistics.mean(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs), xs[-1], len(pts)
sc, span, n = slope(0); si, _, _ = slope(1)
drift = dict(span_s=round(span, 1), samples=n, cu_vs_mac_ppm=round((sc - 1) * 1e6, 1), ice_vs_mac_ppm=round((si - 1) * 1e6, 1), cu_vs_ice_ppm=round((sc - si) * 1e6, 1))
print('clock drift', drift, flush=True)
fin = dict(group='final', ping_cu=r.ping(0), ping_ice=r.ping(1), drift=drift)
print(fin, flush=True); out.write(json.dumps(fin) + '\n')
