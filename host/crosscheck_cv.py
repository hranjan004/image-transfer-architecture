"""Compares the H and V planes fetched from the iCEBreaker with the formulas evaluated in floating point by
OpenCV and numpy: Sobel with replicated borders, H = 179 * (atan2(Gy, Gx) + pi) / (2 * pi), and
V = 255 * sigmoid(8 * (mag / max - 0.5)). This path shares no code with the relay or with the edge model."""
import sys, numpy as np, cv2
from pathlib import Path
X = Path(__file__).resolve().parent.parent / 'build' / 'xfer'; bad = 0
rd = lambda f: np.frombuffer((X / f).read_bytes(), np.uint8).reshape(128, 128)
for p in ('photo1', 'photo2', 'photo3'):
    img = rd(f'{p}_A_ice_decoded.gray').astype(np.float64); H = rd(f'{p}_C_board_H.gray').astype(np.float64); V = rd(f'{p}_C_board_V.gray').astype(np.float64)
    gx = cv2.Sobel(img, cv2.CV_64F, 1, 0, ksize=3, borderType=cv2.BORDER_REPLICATE); gy = cv2.Sobel(img, cv2.CV_64F, 0, 1, ksize=3, borderType=cv2.BORDER_REPLICATE)
    mag = np.hypot(gx, gy); eh = 179 * (np.arctan2(gy, gx) + np.pi) / (2 * np.pi); ev = 255 / (1 + np.exp(-8 * (mag / mag.max() - 0.5)))
    dh = np.abs(H - eh); dh = np.minimum(dh, 179 - dh); edge = mag >= 8; dv = np.abs(V - ev)
    same = ((H % 179) == (np.rint(eh) % 179))[edge].mean() * 100
    print(f'  {p} against OpenCV: hue equal to the rounded exact value on {same:.1f}% of edge pixels, mean error {dh[edge].mean():.3f}, max {dh[edge].max():.2f} hue units; value mean error {dv.mean():.2f}, max {dv.max():.1f} levels of 255; strongest edge {mag.max():.1f}')
    bad += dh[edge].max() > 1.5 or dv.max() > 4
    hsv = np.dstack((H.astype(np.uint8), np.full((128, 128), 255, np.uint8), V.astype(np.uint8))); cv2.imwrite(str(X / f'{p}_hsv.png'), cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR))
sys.exit(1 if bad else 0)
