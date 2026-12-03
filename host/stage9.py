"""Lossless transfers in both directions with the HSV edge stage on the iCEBreaker.
Usage: stage9.py photo1|photo2|photo3 (the photo currently in the Cu flash). For that photo:
  A  the iCEBreaker fetches it from the Cu, decodes it and runs the edge stage
  B  the Cu fetches back the image the iCEBreaker holds as decoded (id 201)
  C  the Cu fetches the H plane (id 202) and the V plane (id 203) the edge stage produced
  D  the photo is uploaded to the iCEBreaker's store and the Cu fetches it (id 200)
Every image is written to build/xfer/ as raw 128x128 gray so that it can be checked with other tools."""
import sys
from boards import *
import edge_model as em
name = sys.argv[1]; ref = open(ROOT / 'images' / f'{name}.gray', 'rb').read()
X = ROOT / 'build' / 'xfer'; X.mkdir(exist_ok=True)
r, lat = open_boards()
assert r.ping(0)['fw_rev'] == 7 and r.ping(1)['fw_rev'] == 7
r.load(1, em.SQRT_AT, em.tables_blob())
out = open(ROOT / 'logs' / 'stage9_results.jsonl', 'a'); bad = 0
def xfer(step, what, client, img_id, want, save):
    global bad
    res, shown, _ = r.session(client, img_id, 1, 64, 30000, want); shown = bytes(shown)
    ok = shown == want and res['shown_tiles'] == 64 and res['mac_decode_crc_match'] == 64
    bad += not ok; (X / f'{name}_{save}.gray').write_bytes(shown)
    s = res['summary']
    print(f"{name} {step} {what:58s} tiles {res['shown_tiles']}/64 crc {res['mac_decode_crc_match']}/64 psnr {res['psnr_db']:>5} ssim {res['ssim']} bpp {res['bpp']} retx {s['retx']} time {s['total_us'] / 1000:6.0f} ms {'BIT EXACT' if ok else 'DIFFERS'}", flush=True)
    out.write(json.dumps(dict(photo=name, step=step, what=what, client=r.names[client], img_id=img_id, tiles=res['shown_tiles'], crc_match=res['mac_decode_crc_match'], psnr_db=res['psnr_db'], ssim=res['ssim'], bpp=res['bpp'], total_ms=s['total_us'] / 1000, bit_exact=ok)) + '\n')
    return shown
dec = xfer('A', 'iCEBreaker fetches the photo from the Cu flash', 1, 200, ref, 'A_ice_decoded')
h, v, gmax, gain = em.edge_hsv(dec); want = em.checksum(h, v); p = r.ping(1)
ok = (p['edge_sum'], p['edge_max'], p['edge_gain']) == (want, gmax, gain); bad += not ok
print(f"{name} A edge stage on the iCEBreaker: checksum {p['edge_sum']:08x} (model {want:08x}) max magnitude {p['edge_max']} (model {gmax}) gain {p['edge_gain']} (model {gain}) {'MATCH' if ok else 'MISMATCH'}", flush=True)
out.write(json.dumps(dict(photo=name, step='A', what='edge stage', board_sum=f"{p['edge_sum']:08x}", model_sum=f'{want:08x}', board_max=p['edge_max'], model_max=gmax, board_gain=p['edge_gain'], model_gain=gain, match=ok)) + '\n')
(X / f'{name}_model_H.gray').write_bytes(h); (X / f'{name}_model_V.gray').write_bytes(v)
xfer('B', 'Cu fetches back what the iCEBreaker decoded', 0, 201, ref, 'B_roundtrip')
xfer('C', 'Cu fetches the H plane from the iCEBreaker', 0, 202, h, 'C_board_H')
xfer('C', 'Cu fetches the V plane from the iCEBreaker', 0, 203, v, 'C_board_V')
r.upload(1, ref)
xfer('D', 'Cu fetches the photo from the iCEBreaker store', 0, 200, ref, 'D_cu_decoded')
print(name, 'failures', bad); sys.exit(1 if bad else 0)
