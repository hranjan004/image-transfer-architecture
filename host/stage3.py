"""Stage 3: the two real boards through the relay, no impairments."""
import sys
from boards import *
r, lat = open_boards(log=str(ROOT / 'logs' / 'stage3_frames.jsonl'))
out = open(ROOT / 'logs' / 'stage3_results.jsonl', 'w')
print('latency ioctl', lat); pc = r.ping(0); pi = r.ping(1); print(pc); print(pi)
photos = [open(ROOT / 'images' / f'photo{i}.gray', 'rb').read() for i in (1, 2, 3)]
r.upload(1, photos[0]); print('photo1 uploaded to the iCEBreaker image store')
bad = 0
for lvl in range(5):
    res, shown, _ = r.session(0, 200, lvl + 1, 64, 30000, photos[0]); show(f'Cu client <- iCEBreaker photo1 fixed L{lvl}', res, out); bad += res['mac_decode_crc_match'] != 64
for lvl in range(5):
    res, shown, _ = r.session(1, 3, lvl + 1, 64, 30000, synth_image(3)); show(f'iCEBreaker client <- Cu test card fixed L{lvl}', res, out); bad += res['mac_decode_crc_match'] != 64
res, shown, _ = r.session(0, 200, 0, 64, 30000, photos[0]); show('Cu client adaptive, generous deadline', res, out); bad += res['mac_decode_crc_match'] != 64
res, shown, _ = r.session(1, 3, 0, 64, 30000, synth_image(3)); show('iCEBreaker client adaptive, generous deadline', res, out); bad += res['mac_decode_crc_match'] != 64
print(r.ping(0)); print(r.ping(1)); print('sessions with any Mac/board decode mismatch:', bad)
