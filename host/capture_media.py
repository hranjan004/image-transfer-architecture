"""Records real adaptive sessions on the boards, in both directions, for the README visuals."""
from boards import *
r, lat = open_boards()
p1 = open(ROOT / 'images' / 'photo1.gray', 'rb').read(); p2 = open(ROOT / 'images' / 'photo2.gray', 'rb').read()
r.upload(1, p1); out = []
for name, client, img, ref, rate, drop in (
        ('iCEBreaker fetches from Cu, clean link', 1, 'photo2', p2, 0, 0.0), ('iCEBreaker fetches from Cu, 6,000 B/s cap', 1, 'photo2', p2, 6000, 0.0),
        ('Cu fetches from iCEBreaker, 4,000 B/s cap', 0, 'photo1', p1, 4000, 0.0), ('Cu fetches from iCEBreaker, 10% frame loss', 0, 'photo1', p1, 0, 0.10)):
    r.rate, r.drop = rate, drop
    res, shown, tiles = r.session(client, 200, 0, 64, 4000, ref); r.rate = r.drop = 0
    show(name, res); out.append(dict(name=name, img=img, res=res, tiles=tiles))
res, shown, tiles = r.session(1, 200, 1, 64, 30000, p2); show('HDMI: iCEBreaker decodes the Cu photo lossless', res)
json.dump(out, open(ROOT / 'docs' / 'media' / 'sessions.json', 'w'))
