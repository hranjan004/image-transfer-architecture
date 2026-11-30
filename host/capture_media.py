"""Records three real adaptive sessions on the boards (iCEBreaker client, Cu test card) for the README visuals."""
from boards import *
r, lat = open_boards()
card = synth_image(3); out = []
for name, rate, drop in (('clean link', 0, 0.0), ('6,000 B/s cap', 6000, 0.0), ('4,000 B/s cap', 4000, 0.0), ('10% frame loss', 0, 0.10)):
    r.rate, r.drop = rate, drop
    res, shown, tiles = r.session(1, 3, 0, 64, 4000, card); r.rate = r.drop = 0
    show(name, res); out.append(dict(name=name, res=res, tiles=tiles))
json.dump(out, open(ROOT / 'docs' / 'media' / 'sessions.json', 'w'))
print(r.ping(0)['fw_rev'], r.ping(1)['fw_rev'])
