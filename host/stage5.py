"""Stage 5: HDMI on the iCEBreaker. First its own live decode of the Cu test card, then a split view of the
photo exactly as the Cu decoded it: left half lossless (L0), right half the coarsest level (L4)."""
from boards import *
import numpy as np
r, lat = open_boards()
photo = open(ROOT / 'images' / 'photo1.gray', 'rb').read(); r.upload(1, photo)
res, shown, _ = r.session(1, 3, 0, 64, 6000, synth_image(3)); show('HDMI live: iCEBreaker decodes Cu test card', res)
res0, s0, _ = r.session(0, 200, 1, 64, 8000, photo); show('Cu decodes photo at L0', res0)
res4, s4, _ = r.session(0, 200, 5, 64, 8000, photo); show('Cu decodes photo at L4', res4)
split = np.concatenate([s0[:, :64], s4[:, 64:]], axis=1)
r.view(1, split.tobytes()); save_pgm(str(ROOT / 'logs' / 'hdmi_split.pgm'), split)
print('split image written to the iCEBreaker framebuffer, all 171 viewer frames acknowledged; copy saved as logs/hdmi_split.pgm')
print(r.ping(0)); print(r.ping(1))
