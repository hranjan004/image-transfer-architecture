"""Mac relay, link emulator and ground truth for the two board HTTP image link.
Forwards COBS frames between the two nodes, can drop, delay and rate limit them, consumes the
LOG and CTRL-ACK frames the boards address to the Mac, and recomputes every result independently
with the same C codec (build/libcodec.dylib)."""
import os, sys, time, zlib, json, struct, select, random, ctypes, subprocess, fcntl, math, pty, tty
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parent.parent
T_DATA, T_ACK, T_LOG, T_CTRL, T_CTRLACK = 1, 3, 4, 5, 6
lib = ctypes.CDLL(str(ROOT / 'build' / 'libcodec.dylib'))
lib.synth_pixel.restype = ctypes.c_uint8

def cobs_enc(d):
    out = bytearray(); i = 0
    while i <= len(d):
        j = i
        while j < len(d) and d[j]: j += 1
        out.append(j - i + 1); out += d[i:j]; i = j + 1
    return bytes(out) + b'\0'
def cobs_dec(r):
    out = bytearray(); i = 0; n = len(r)
    while i < n:
        code = r[i]; i += 1
        out += r[i:i + code - 1]; i += code - 1
        if i < n and code < 255: out.append(0)
    return bytes(out)
def frame(typ, seq, ack, payload=b''):
    b = bytes([typ, seq, ack]) + payload
    return cobs_enc(b + struct.pack('<I', zlib.crc32(b)))

def synth_image(i):
    return bytes(lib.synth_pixel(i, x, y) for y in range(128) for x in range(128))
def tile_of(img, n):
    tx, ty = n & 7, n >> 3
    return b''.join(img[(ty * 16 + y) * 128 + tx * 16:(ty * 16 + y) * 128 + tx * 16 + 16] for y in range(16))
def ref_encode(pix, level):
    out = ctypes.create_string_buffer(300); rec = ctypes.create_string_buffer(256); sse = ctypes.c_uint32()
    n = lib.tile_encode(pix, level, out, rec, ctypes.byref(sse))
    return n, rec.raw, sse.value
def psnr(a, b):
    mse = float(np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2))
    return float('inf') if mse == 0 else 10 * math.log10(65025 / mse)
def ssim(a, b):
    a = a.astype(np.float64); b = b.astype(np.float64)
    g = np.exp(-((np.arange(11) - 5) ** 2) / (2 * 1.5 ** 2)); g /= g.sum()
    def f(x):
        x = np.apply_along_axis(lambda r: np.convolve(r, g, 'valid'), 1, x)
        return np.apply_along_axis(lambda c: np.convolve(c, g, 'valid'), 0, x)
    ma, mb = f(a), f(b); va = f(a * a) - ma * ma; vb = f(b * b) - mb * mb; cab = f(a * b) - ma * mb
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    return float(np.mean(((2 * ma * mb + c1) * (2 * cab + c2)) / ((ma * ma + mb * mb + c1) * (va + vb + c2))))

class Relay:
    def __init__(self, fds, names, log=None):
        self.fds, self.names = fds, names
        self.buf = [bytearray(), bytearray()]
        self.q = [[], []]                      # pending forwards per destination: (release_time, bytes)
        self.free = [0.0, 0.0]
        self.drop = 0.0; self.delay = 0.0; self.rate = 0.0   # probability, seconds one way, bytes per second (0 = off)
        self.rng = random.Random(1)
        self.events = []
        self.stat = dict(fwd=[0, 0], fwd_bytes=[0, 0], dropped=0, bad=0, garbage=0)
        self.log = open(log, 'w') if log else None
        self.t0 = time.monotonic()
    def _handle(self, src, raw):
        now = time.monotonic()
        try: d = cobs_dec(raw)
        except Exception: d = b''
        if len(d) < 7 or struct.unpack('<I', d[-4:])[0] != zlib.crc32(d[:-4]):
            self.stat['bad'] += 1; return
        typ, seq, ack, pay = d[0], d[1], d[2], d[3:-4]
        base = typ & 15
        if base in (T_LOG, T_CTRLACK):
            self.events.append((src, base, seq, pay, now)); return
        if base not in (T_DATA, T_ACK): self.stat['garbage'] += 1; return
        dropped = self.drop > 0 and self.rng.random() < self.drop
        if self.log: self.log.write(json.dumps(dict(t=round(now - self.t0, 6), src=self.names[src], type=typ, seq=seq, ack=ack, len=len(pay), dropped=dropped)) + '\n')
        if dropped: self.stat['dropped'] += 1; return
        dst = 1 - src; wire = raw + b'\0'
        rel = now + self.delay
        if self.rate > 0:
            rel = max(rel, self.free[dst]); self.free[dst] = rel + len(wire) / self.rate
        self.q[dst].append((rel, wire)); self.stat['fwd'][src] += 1; self.stat['fwd_bytes'][src] += len(wire)
    def pump(self, dur):
        end = time.monotonic() + dur
        while True:
            now = time.monotonic()
            for dst in (0, 1):
                while self.q[dst] and self.q[dst][0][0] <= now:
                    os.write(self.fds[dst], self.q[dst].pop(0)[1])
            nxt = min([q[0][0] for q in self.q if q] + [end])
            to = max(0.0, min(nxt, end) - now)
            r, _, _ = select.select(self.fds, [], [], to)
            for fd in r:
                i = self.fds.index(fd)
                try: data = os.read(fd, 4096)
                except (BlockingIOError, OSError): data = b''
                for byte in data:
                    if byte == 0:
                        if self.buf[i]: self._handle(i, bytes(self.buf[i]))
                        self.buf[i] = bytearray()
                    else: self.buf[i].append(byte)
            if time.monotonic() >= end and not r: return
    def wait(self, pred, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for k, e in enumerate(self.events):
                if pred(e): return self.events.pop(k)
            self.pump(0.002)
        return None
    def ctrl(self, port, payload, timeout=0.5, tries=6):
        for _ in range(tries):
            tok = self.rng.randrange(1, 255)
            os.write(self.fds[port], frame(T_CTRL, tok, 0, payload))
            e = self.wait(lambda e: e[0] == port and e[1] == T_CTRLACK and e[2] == tok, timeout)
            if e: return e[3]
        raise TimeoutError(f'no CTRL ack from {self.names[port]} for {payload[:1]!r}')
    def ping(self, port):
        t0 = time.monotonic(); p = self.ctrl(port, b'P'); t1 = time.monotonic()
        bid, ram, store, hz, us, crcerr, ovr, retx = struct.unpack('<BIIIIIII', p[1:30])
        return dict(port=self.names[port], fw_rev=p[30] if len(p) > 30 else 1, edge_sum=struct.unpack('<I', p[31:35])[0] if len(p) >= 35 else None, edge_max=struct.unpack('<I', p[35:39])[0] & 0x7ff if len(p) >= 39 else None, edge_gain=struct.unpack('<I', p[35:39])[0] >> 16 if len(p) >= 39 else None, board=bid, ram=ram, store=store, clk_hz=hz, board_us=us, crc_errors=crcerr, overruns=ovr, retx=retx, mac_rtt_ms=round((t1 - t0) * 1000, 3))
    def upload(self, port, img):
        for off in range(0, 16384, 96):
            a = self.ctrl(port, b'U' + struct.pack('<H', off) + img[off:off + 96])
            if a[1] != 1: raise RuntimeError('upload refused (board has no image store)')
    def load(self, port, off, data):
        """Writes bytes into the board's external RAM (the edge stage tables live above the two images)."""
        for k in range(0, len(data), 96):
            if self.ctrl(port, b'U' + struct.pack('<H', off + k) + data[k:k + 96])[1] != 1: raise RuntimeError('load refused')
    def view(self, port, img):
        for off in range(0, 16384, 96): self.ctrl(port, b'V' + struct.pack('<H', off) + bytes(img[off:off + 96]), timeout=1.0)
    def session(self, client, img_id, mode, ntiles, deadline_ms, ref_img, timeout=None):
        for p in (0, 1): self.ctrl(p, b'X')
        self.events.clear()
        for k in self.stat: self.stat[k] = [0, 0] if isinstance(self.stat[k], list) else 0
        t0 = time.monotonic()
        self.ctrl(client, b'S' + bytes([img_id, mode, ntiles]) + struct.pack('<I', deadline_ms * 1000))
        tiles, hello, summary = [], None, None
        end = time.monotonic() + (timeout or deadline_ms / 1000 + 8)
        while time.monotonic() < end and summary is None:
            e = self.wait(lambda e: e[0] == client and e[1] == T_LOG, 0.05)
            if not e: continue
            p = e[3]
            if p[:1] == b'H': hello = p[1:].decode('ascii', 'replace').strip()
            elif p[:1] == b'T':
                n, lvl, fl, nb, dt, crc, sse, tend, margin = struct.unpack('<BBBHIIIIB', p[1:23])
                tiles.append(dict(tile=n, level=lvl, ok=bool(fl & 1), retx=bool(fl & 2), late=bool(fl & 4), crc_match_server=bool(fl & 8), bytes=nb, dt_us=dt, crc=crc, sse=sse, t_end_us=tend, margin=margin))
            elif p[:1] == b'R':
                done, miss, crc_bad, fails, retx, total_us, sse_sum, a_us, bid = struct.unpack('<BBBBBIIIB', p[1:19])
                summary = dict(done=done, missed=miss, crc_bad=crc_bad, http_fail=fails, retx=retx, total_us=total_us, sse_sum=sse_sum, a_us=a_us, client_board=bid)
        wall = time.monotonic() - t0
        self.wait(lambda e: False, 0.05); self.events.clear()
        # independent reconstruction on the Mac
        shown = np.full((128, 128), 128, np.uint8); ref_ok = 0; size_ok = 0; sse_ok = 0; shown_tiles = 0; nbytes = 0
        for t in tiles:
            if not t['ok']: continue
            n, rec, sse = ref_encode(tile_of(ref_img, t['tile']), t['level'])
            t['ref_bytes'] = n; t['ref_crc_ok'] = zlib.crc32(rec) == t['crc']
            ref_ok += t['ref_crc_ok']; size_ok += n == t['bytes']; sse_ok += sse == t['sse']
            if not t['late']:
                tx, ty = t['tile'] & 7, t['tile'] >> 3
                shown[ty * 16:ty * 16 + 16, tx * 16:tx * 16 + 16] = np.frombuffer(rec, np.uint8).reshape(16, 16); shown_tiles += 1; nbytes += t['bytes']
        ref = np.frombuffer(ref_img, np.uint8).reshape(128, 128)
        region = slice(0, (ntiles + 7) // 8 * 16)
        ok_t = [t for t in tiles if t['ok']]
        res = dict(client=self.names[client], img=img_id, mode=mode, ntiles=ntiles, deadline_ms=deadline_ms, drop=self.drop, delay_ms=self.delay * 1000, rate_Bps=self.rate,
                   hello=hello, summary=summary, tiles_logged=len(tiles), shown_tiles=shown_tiles, mac_decode_crc_match=ref_ok, mac_size_match=size_ok, mac_sse_match=sse_ok,
                   psnr_db=round(psnr(ref[region], shown[region]), 3) if ntiles == 64 else round(psnr(ref[region, :], shown[region, :]), 3),
                   ssim=round(ssim(ref, shown), 4) if ntiles == 64 else None, payload_bytes=nbytes, bpp=round(nbytes * 8 / (shown_tiles * 256), 3) if shown_tiles else None,
                   mean_level=round(sum(t['level'] for t in ok_t) / len(ok_t), 3) if ok_t else None, levels=''.join(str(t['level']) for t in tiles),
                   switches=sum(1 for a, b in zip(tiles, tiles[1:]) if a['level'] != b['level']),
                   mean_tile_ms=round(sum(t['dt_us'] for t in ok_t) / len(ok_t) / 1000, 3) if ok_t else None,
                   goodput_Bps=round(nbytes / (summary['total_us'] / 1e6)) if summary and summary['total_us'] else None,
                   wall_s=round(wall, 3), relay=json.loads(json.dumps(self.stat)))
        return res, shown, tiles

def set_latency(fd, usec):
    IOSSDATALAT = 0x80085400
    try: fcntl.ioctl(fd, IOSSDATALAT, struct.pack('L', usec)); return True
    except OSError as e: return f'failed: {e}'
def open_serial(path, baud=1000000, latency_us=1):   # the Apple FTDI driver takes this value in milliseconds and keeps only the low byte
    import serial
    s = serial.Serial(path, baud, timeout=0, write_timeout=1)
    lat = set_latency(s.fileno(), latency_us)
    s.reset_input_buffer()
    return s, lat
def open_native(board, fbpath=None):
    m, sl = pty.openpty(); tty.setraw(m); tty.setraw(sl)
    os.set_blocking(m, False)
    args = [str(ROOT / 'build' / 'node'), os.ttyname(sl), str(board)] + ([fbpath] if fbpath else [])
    return m, subprocess.Popen(args)
def save_pgm(path, arr):
    with open(path, 'wb') as f: f.write(b'P5\n128 128\n255\n' + arr.tobytes())
