"""HSV edge stage on the iCEBreaker. The Cu serves the photo held in its SPI flash, the iCEBreaker decodes it
and its hardware edge stage colours the result. The checksum the board reports is compared with the reference
model run on the same decoded image. Usage: stage8.py photo1|photo2|photo3 (the photo currently in the Cu flash)."""
import sys
from boards import *
from edge_model import edge_rgb, checksum
name = sys.argv[1]; ref = open(ROOT / 'images' / f'{name}.gray', 'rb').read()
r, lat = open_boards()
assert r.ping(0)['fw_rev'] == 6 and r.ping(1)['fw_rev'] == 6
out = open(ROOT / 'logs' / 'stage8_results.jsonl', 'a'); bad = 0
for mode, lvl in ((2, 'L1'), (3, 'L2'), (4, 'L3'), (5, 'L4'), (0, 'adaptive'), (1, 'lossless')):
    res, shown, _ = r.session(1, 200, mode, 64, 30000, ref)
    rgb = edge_rgb(bytes(shown)); want = checksum(rgb); got = r.ping(1)['edge_sum']
    ok = want == got and res['shown_tiles'] == 64; bad += not ok
    lit = sum(1 for v in rgb if v) * 100 / 16384
    print(f"{name} {lvl:9s} tiles {res['shown_tiles']}/64 psnr {res['psnr_db']:6.2f} board checksum {got:08x} model {want:08x} {'MATCH' if ok else 'MISMATCH'} coloured pixels {lit:.1f}% total {res['summary']['total_us'] / 1000:.0f} ms", flush=True)
    out.write(json.dumps(dict(photo=name, level=lvl, psnr_db=res['psnr_db'], shown_tiles=res['shown_tiles'], board_sum=f'{got:08x}', model_sum=f'{want:08x}', match=ok, lit_pct=round(lit, 1), total_ms=res['summary']['total_us'] / 1000)) + '\n')
    open(ROOT / 'build' / f'edge_{name}_{lvl}.bin', 'wb').write(bytes(shown))
print(name, 'mismatches', bad)
