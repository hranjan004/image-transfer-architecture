"""Stage 0: two native nodes (same firmware source) joined through the relay over ptys."""
import sys, json, time
from relay import *
ma, pa = open_native(1); mb, pb = open_native(2)
r = Relay([ma, mb], ['cu', 'ice'], log=str(ROOT / 'logs' / 'native_frames.jsonl'))
out = open(ROOT / 'logs' / 'native_results.jsonl', 'w')
def show(tag, res):
    s = res['summary'] or {}
    print(f"{tag:34s} shown={res['shown_tiles']:2d}/{res['ntiles']} psnr={res['psnr_db']:7.2f} ssim={res['ssim']} bpp={res['bpp']} lvl={res['mean_level']} sw={res['switches']} "
          f"t={s.get('total_us', 0) / 1000:7.1f}ms retx={s.get('retx')} crc_bad={s.get('crc_bad')} macCRC={res['mac_decode_crc_match']}/{res['tiles_logged']} drop={res['relay']['dropped']}")
    res['tag'] = tag; out.write(json.dumps(res) + '\n'); out.flush()
try:
    print(r.ping(0)); print(r.ping(1))
    photo = open(ROOT / 'images' / 'photo1.gray', 'rb').read()
    r.upload(1, photo)
    synth = synth_image(3)
    fails = 0
    for lvl in range(5):                       # fixed levels, clean link, both directions
        res, _, _ = r.session(0, 200, lvl + 1, 64, 20000, photo); show(f'cu<-ice photo fixed L{lvl}', res); fails += res['mac_decode_crc_match'] != 64
        res, _, _ = r.session(1, 3, lvl + 1, 64, 20000, synth); show(f'ice<-cu synth fixed L{lvl}', res); fails += res['mac_decode_crc_match'] != 64
    r.rate = 20000                              # 20 kB/s link
    for dl in (6000, 3000, 2000, 1200, 700):
        res, _, _ = r.session(0, 200, 0, 64, dl, photo); show(f'adaptive 20kB/s deadline {dl}ms', res)
    for lvl in (0, 2, 4):
        res, _, _ = r.session(0, 200, lvl + 1, 64, 2000, photo); show(f'fixed L{lvl} 20kB/s deadline 2000ms', res)
    r.rate = 0; r.drop = 0.05; r.delay = 0.005
    res, shown, _ = r.session(0, 200, 0, 64, 6000, photo); show('adaptive 5% loss 5ms delay 6000ms', res); fails += res['mac_decode_crc_match'] != res['tiles_logged']
    r.drop = 0.2
    res, shown, _ = r.session(0, 200, 0, 64, 8000, photo); show('adaptive 20% loss 5ms delay 8000ms', res); fails += res['mac_decode_crc_match'] != res['tiles_logged']
    save_pgm(str(ROOT / 'logs' / 'native_last.pgm'), shown)
    print('bit exact failures:', fails)
finally:
    pa.kill(); pb.kill()
