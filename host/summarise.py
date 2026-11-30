import json, sys, statistics
rows = [json.loads(l) for l in open(sys.argv[1])]
for g in ('A rate', 'B loss', 'C delay', 'D swap'):
    print('==', g)
    for r in rows:
        if r.get('group') != g: continue
        s = r['summary'] or {}
        p = 'lossless' if r['psnr_db'] == float('inf') else f"{r['psnr_db']:.2f}"
        print(f"  {r['tag'].split('|')[1].strip():28s} shown {r['shown_tiles']:2d}/64  PSNR {p:>8s}  SSIM {r['ssim']:.4f}  mean level {r['mean_level']}  switches {r['switches']:2d}  time {s.get('total_us', 0) / 1000:6.0f} ms  retx {s.get('retx')}  board/Mac CRC {r['mac_decode_crc_match']}/{r['tiles_logged']}")
