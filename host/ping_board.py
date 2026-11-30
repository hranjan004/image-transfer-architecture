import sys, time, statistics
from relay import *
path = sys.argv[1]; lat = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
s, latres = open_serial(path, 1000000, lat)
r = Relay([s.fileno(), s.fileno()], ['a', 'a'])
print('latency ioctl:', latres)
info = r.ping(0); print(info)
rt = []
for i in range(30):
    t0 = time.monotonic(); r.ctrl(0, b'P'); rt.append((time.monotonic() - t0) * 1000)
print(f'ping round trip ms: min {min(rt):.2f} median {statistics.median(rt):.2f} max {max(rt):.2f}')
