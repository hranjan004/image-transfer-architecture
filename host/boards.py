"""Opens both real boards through the relay. CU = port 0, ICE = port 1."""
import json, time
from relay import *
CU_TTY = '/dev/cu.usbserial-FTA4W6HP1'; ICE_TTY = '/dev/cu.usbserial-ib0K3xH81'
def open_boards(log=None, latency=1):
    sc, lc = open_serial(CU_TTY, 1000000, latency); si, li = open_serial(ICE_TTY, 1000000, latency)
    r = Relay([sc.fileno(), si.fileno()], ['cu', 'ice'], log=log)
    r._ser = (sc, si); r.pump(0.05); r.events.clear()
    for p in (0, 1):
        try: r.ctrl(p, b'X', timeout=1.0)
        except TimeoutError: pass
    try:
        import edge_model as em; r.load(1, em.SQRT_AT, em.tables_blob())      # edge stage tables, lost when the iCEBreaker loses power
    except (TimeoutError, RuntimeError): pass
    return r, (lc, li)
def show(tag, res, out=None):
    s = res['summary'] or {}
    print(f"{tag:44s} shown={res['shown_tiles']:2d}/{res['ntiles']} psnr={res['psnr_db']:6.2f} ssim={res['ssim']} bpp={res['bpp']} lvl={res['mean_level']} sw={res['switches']:2d} "
          f"t={s.get('total_us', 0) / 1000:7.1f}ms tile={res['mean_tile_ms']}ms retx={s.get('retx')} macCRC={res['mac_decode_crc_match']}/{res['tiles_logged']} drop={res['relay']['dropped']}", flush=True)
    res['tag'] = tag
    if out: out.write(json.dumps(res) + '\n'); out.flush()
