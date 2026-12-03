"""Records the lossless loop for the README animation: the iCEBreaker fetches the photo in the Cu flash, then the
Cu fetches back the decoded image, the H plane and the V plane. Saves the per tile log of each session."""
from boards import *
import edge_model as em
r, lat = open_boards(); ref = open(ROOT / 'images' / 'photo2.gray', 'rb').read(); out = []
h, v, gmax, gain = em.edge_hsv(ref)
for name, client, img_id, want in (('photo', 1, 200, ref), ('back', 0, 201, ref), ('H', 0, 202, h), ('V', 0, 203, v)):
    res, shown, tiles = r.session(client, img_id, 1, 64, 30000, want)
    assert bytes(shown) == want and res['mac_decode_crc_match'] == 64, name
    out.append(dict(name=name, total_ms=res['summary']['total_us'] / 1000, bpp=res['bpp'], tiles=tiles)); print(name, res['shown_tiles'], res['summary']['total_us'] / 1000, flush=True)
p = r.ping(1); assert p['edge_sum'] == em.checksum(h, v)
json.dump(dict(photo='photo2', edge_sum=f"{p['edge_sum']:08x}", edge_max=p['edge_max'], edge_gain=p['edge_gain'], sessions=out), open(ROOT / 'docs' / 'media' / 'loop_sessions.json', 'w'))
