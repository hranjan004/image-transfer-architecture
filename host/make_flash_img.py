"""Builds the Cu flash image: magic, padding to 256 bytes, then the 64 tiles in tile order."""
import sys
from relay import tile_of
img = open(sys.argv[1], 'rb').read(); assert len(img) == 16384
out = b'T16IMG01' + bytes(248) + b''.join(tile_of(img, n) for n in range(64))
open(sys.argv[2], 'wb').write(out); print('flash image bytes', len(out))
