// One firmware for both boards: reliable framed link, minimal HTTP/1.1 server and client,
// and the deadline driven per-tile quality controller. Integer only, static buffers.
#include "hal.h"
#include "codec.h"
#define MAXPAY 120
#define WIN 4
#define RXMSG_MAX 420
#define MAXTRIES 40
enum { T_DATA = 1, T_ACK = 3, T_LOG = 4, T_CTRL = 5, T_CTRLACK = 6, F_LAST = 0x10, F_FIRST = 0x20 };

static uint8_t rxraw[140]; static int rxn; static uint8_t rxovf;
static uint8_t rxmsg[RXMSG_MAX]; static int rxlen; static uint8_t rx_done;
static uint8_t tx_seq, rx_expect, ack_val, got_ack, peer_data;
static uint8_t ctrl_buf[132]; static int ctrl_len; static uint8_t ctrl_pending, ctrl_tok;
static uint32_t st_retx, st_crcerr, srtt_us = 60000;

static void *mcpy(void *d, const void *s, int n) { uint8_t *a = d; const uint8_t *b = s; while (n-- > 0) *a++ = *b++; return d; }

static void send_frame(uint8_t type, uint8_t seq, uint8_t ack, const uint8_t *p, int n) {
  uint8_t f[3 + MAXPAY + 4]; int L = 3 + n, i, j, k; uint32_t c;
  f[0] = type; f[1] = seq; f[2] = ack; mcpy(f + 3, p, n);
  c = hal_crc32(f, L);
  f[L] = (uint8_t)c; f[L+1] = (uint8_t)(c >> 8); f[L+2] = (uint8_t)(c >> 16); f[L+3] = (uint8_t)(c >> 24); L += 4;
  for (i = 0; i <= L; i = j + 1) {                       // COBS, every run is shorter than 254
    for (j = i; j < L && f[j]; j++) ;
    hal_putc((uint8_t)(j - i + 1));
    for (k = i; k < j; k++) hal_putc(f[k]);
  }
  hal_putc(0); hal_flush();
}
static void handle_frame(void) {
  int n = rxn, i = 0, o = 0; uint8_t *f = rxraw; uint32_t c;
  while (i < n) { int code = f[i++], k; for (k = 1; k < code && i < n; k++) f[o++] = f[i++]; if (i < n && code < 255) f[o++] = 0; }
  if (o < 7) { st_crcerr++; return; }
  c = hal_crc32(f, o - 4);
  if (f[o-4] != (uint8_t)c || f[o-3] != (uint8_t)(c >> 8) || f[o-2] != (uint8_t)(c >> 16) || f[o-1] != (uint8_t)(c >> 24)) { st_crcerr++; return; }
  o -= 7;                                                 // payload length
  switch (f[0] & 0x0f) {
  case T_ACK: ack_val = f[2]; got_ack = 1; break;
  case T_DATA:
    if (f[1] == rx_expect && !rx_done) {
      if (f[0] & F_FIRST) rxlen = 0;
      if (rxlen + o <= RXMSG_MAX) { mcpy(rxmsg + rxlen, f + 3, o); rxlen += o; rx_expect++; peer_data = 1; if (f[0] & F_LAST) rx_done = 1; }
    }
    send_frame(T_ACK, 0, rx_expect, 0, 0);
    break;
  case T_CTRL: if (!ctrl_pending && o <= (int)sizeof ctrl_buf) { mcpy(ctrl_buf, f + 3, o); ctrl_len = o; ctrl_tok = f[1]; ctrl_pending = 1; } break;
  default: break;
  }
}
static void link_poll(void) {
  int c;
  while ((c = hal_getc()) >= 0) {
    if (c == 0) { if (rxn && !rxovf) handle_frame(); rxn = 0; rxovf = 0; if (ctrl_pending) return; }   // let the main loop act on a control frame
    else if (rxn < (int)sizeof rxraw) rxraw[rxn++] = (uint8_t)c; else rxovf = 1;
  }
}
// Reliable message send, Go-Back-N with a window of WIN frames. The message is hdr followed by body.
static int link_send(const uint8_t *hdr, int hlen, const uint8_t *body, int blen, int *retx_out) {
  int total = hlen + blen, nfr = 0, base = 0, next = 0, tries = 0, retx = 0, fast = 0, t;
  uint8_t s0 = tx_seq; uint32_t rto = 2 * srtt_us + 10000, tsent = 0, tstart = hal_now_us();
  for (t = total; t > 0; t -= MAXPAY) nfr++;
  if (!nfr) nfr = 1;
  peer_data = 0; got_ack = 0;
  while (base < nfr) {
    while (next < nfr && next < base + WIN) {
      uint8_t pay[MAXPAY]; int off = 0, len, i;
      for (i = 0; i < next; i++) off += MAXPAY;
      len = total - off; if (len > MAXPAY) len = MAXPAY;
      for (i = 0; i < len; i++) pay[i] = (off + i < hlen) ? hdr[off + i] : body[off + i - hlen];
      send_frame((uint8_t)(T_DATA | (next == 0 ? F_FIRST : 0) | (next == nfr - 1 ? F_LAST : 0)), (uint8_t)(s0 + next), rx_expect, pay, len);
      if (next == base) tsent = hal_now_us();
      next++;
    }
    link_poll();
    if (got_ack) {
      int a = (uint8_t)(ack_val - s0); got_ack = 0;
      if (a > base && a <= nfr) { base = a; tsent = hal_now_us(); tries = 0; fast = 0; }
      else if (a == base && next > base + 1 && !fast) { next = base; fast = 1; retx++; st_retx++; tsent = hal_now_us(); }   // duplicate ack: resend at once
    }
    if (peer_data) base = nfr;                            // the peer is already answering, so it has everything
    if (base < nfr && hal_now_us() - tsent > rto) {
      if (++tries > MAXTRIES) { tx_seq = (uint8_t)(s0 + nfr); if (retx_out) *retx_out = retx; return -1; }
      next = base; retx++; st_retx++; if (rto < 200000) rto += rto >> 1; tsent = hal_now_us();
    }
    if (ctrl_pending) { tx_seq = (uint8_t)(s0 + nfr); if (retx_out) *retx_out = retx; return -1; }   // the Mac preempts a stuck transfer
    if (base < nfr) hal_idle();
  }
  if (!retx) { uint32_t s = hal_now_us() - tstart; srtt_us += ((int32_t)(s - srtt_us)) >> 2; }
  tx_seq = (uint8_t)(s0 + nfr);
  if (retx_out) *retx_out = retx;
  return 0;
}
static int link_recv(uint32_t timeout_us) {
  uint32_t t0 = hal_now_us();
  for (;;) { link_poll(); if (rx_done) return rxlen; if (ctrl_pending || hal_now_us() - t0 > timeout_us) return -1; hal_idle(); }
}
static void rx_release(void) { rxlen = 0; rx_done = 0; }

// ---- tiny text helpers ----
static char *ps(char *d, const char *s) { while (*s) *d++ = *s++; return d; }
static char *pu(char *d, uint32_t v) {                       // decimal without division: subtract powers of ten
  static const uint32_t p10[10] = {1000000000u, 100000000u, 10000000u, 1000000u, 100000u, 10000u, 1000u, 100u, 10u, 1u};
  int i, started = 0;
  for (i = 0; i < 10; i++) { char c = '0'; while (v >= p10[i]) { v -= p10[i]; c++; } if (c != '0' || started || i == 9) { *d++ = c; started = 1; } }
  return d;
}
static char *ph(char *d, uint32_t v) { int i; for (i = 28; i >= 0; i -= 4) *d++ = "0123456789abcdef"[(v >> i) & 15]; return d; }
static const char *gu(const char *s, const char *e, uint32_t *v) { uint32_t r = 0; while (s < e && *s >= '0' && *s <= '9') { r = (r << 3) + (r << 1) + (uint32_t)(*s++ - '0'); } *v = r; return s; }
static uint32_t ghex(const char *s, const char *e) { uint32_t r = 0; for (; s < e; s++) { char c = *s; uint32_t d; if (c >= '0' && c <= '9') d = (uint32_t)(c - '0'); else if (c >= 'a' && c <= 'f') d = (uint32_t)(c - 'a' + 10); else break; r = (r << 4) | d; } return r; }
static int starts(const char *s, const char *e, const char *p) { while (*p) { if (s >= e || *s != *p) return 0; s++; p++; } return 1; }
static const char *find(const char *s, const char *e, const char *p) { for (; s < e; s++) if (starts(s, e, p)) return s; return 0; }

static uint8_t tile_pix[256], tile_rec[256], tile_buf[TILE_MAXBYTES + 3];
static char hbuf[128];

static int has_img(void) { return hal_img_store() || hal_flash_tile(0, 0); }
static void get_tile(uint32_t id, uint32_t n, uint8_t *pix) {
  uint8_t *st = hal_img_plane(id); const uint8_t *e;
  if (id >= 202 && (e = hal_edge_tile(n)) != 0) mcpy(pix, e + ((id & 1) << 8), 256);       // 202: H plane, 203: V plane of the edge stage
  else if (id >= 128 && st) { int y; const uint8_t *p = st + ((n >> 3) << 11) + ((n & 7) << 4); for (y = 0; y < 16; y++) mcpy(pix + (y << 4), p + (y << 7), 16); }
  else if (id >= 128 && hal_flash_tile(n, pix)) ;            // read straight from SPI flash, one tile at a time
  else synth_tile((int)id, (int)(n & 7), (int)(n >> 3), pix);
}
// ---- HTTP server: answers one request held in rxmsg ----
static void serve(void) {
  const char *s = (const char *)rxmsg, *e = s + rxlen; char *d = hbuf; int blen = 0; uint32_t id, n, q, sse = 0, crc = 0;
  int code = 404; const uint8_t *body = tile_buf;
  if (starts(s, e, "GET /hello ")) {
    char *b = (char *)tile_buf; b = ps(b, "board="); b = pu(b, (uint32_t)hal_board_id()); b = ps(b, " hz="); b = pu(b, hal_clk_hz()); b = ps(b, " ram="); b = pu(b, hal_ram_bytes());
    b = ps(b, " store="); b = pu(b, has_img() ? 16384u : 0u); b = ps(b, " win=4 pay=120 levels=5\n"); blen = (int)(b - (char *)tile_buf); code = 200;
  } else if (starts(s, e, "GET /img/")) {
    s = gu(s + 9, e, &id);
    if (starts(s, e, "/tile/")) { s = gu(s + 6, e, &n); if (starts(s, e, "?q=")) { s = gu(s + 3, e, &q);
      if (n < 64 && q < NLEVELS && (id < 128 || has_img())) { get_tile(id, n, tile_pix); blen = tile_encode(tile_pix, (int)q, tile_buf, tile_rec, &sse); crc = hal_crc32(tile_rec, 256); code = 200; } } }
  } else if (!starts(s, e, "GET ")) code = 400;
  rx_release();
  d = ps(d, "HTTP/1.1 "); d = ps(d, code == 200 ? "200 OK" : code == 400 ? "400 Bad Request" : "404 Not Found");
  d = ps(d, "\r\nContent-Length: "); d = pu(d, (uint32_t)blen);
  if (code == 200 && crc) { d = ps(d, "\r\nX-Tile: "); d = pu(d, n); d = ps(d, "\r\nX-SSE: "); d = pu(d, sse); d = ps(d, "\r\nX-CRC32: "); d = ph(d, crc); }
  d = ps(d, "\r\n\r\n");
  link_send((const uint8_t *)hbuf, (int)(d - hbuf), body, blen, 0);
}
// ---- HTTP client ----
// Sends a GET, waits for the response. Returns body length (body pointer in *body) or -1.
static int http_get(const char *path_a, uint32_t id, const char *path_b, uint32_t n, const char *path_c, uint32_t q, int nargs,
                    const uint8_t **body, uint32_t *sse, uint32_t *crc, int *retx, uint32_t timeout_us) {
  char *d = hbuf; const char *s, *e, *p; uint32_t cl = 0, code = 0;
  d = ps(d, "GET "); d = ps(d, path_a);
  if (nargs) { d = pu(d, id); d = ps(d, path_b); d = pu(d, n); d = ps(d, path_c); d = pu(d, q); }
  d = ps(d, " HTTP/1.1\r\nHost: peer\r\n\r\n");
  if (link_send((const uint8_t *)hbuf, (int)(d - hbuf), 0, 0, retx)) return -1;
again:
  if (link_recv(timeout_us) < 0) return -1;
  s = (const char *)rxmsg; e = s + rxlen;
  if (!starts(s, e, "HTTP/1.1 ")) return -1;
  gu(s + 9, e, &code);
  p = find(s, e, "\r\n\r\n"); if (!p || code != 200) return -1;
  if (nargs) { const char *h = find(s, p, "X-Tile: "); uint32_t tn = 999; if (h) gu(h + 8, p, &tn); if (tn != n) { rx_release(); goto again; } }   // stale answer to an earlier request
  { const char *h = find(s, p, "Content-Length: "); if (h) gu(h + 16, p, &cl); }
  { const char *h = find(s, p, "X-SSE: "); if (h && sse) gu(h + 7, p, sse); }
  { const char *h = find(s, p, "X-CRC32: "); if (h && crc) *crc = ghex(h + 9, p); }
  p += 4;
  if ((uint32_t)(e - p) != cl) return -1;
  *body = (const uint8_t *)p;
  return (int)cl;
}
static void log_frame(const uint8_t *p, int n) { send_frame(T_LOG, 0, 0, p, n); }
static void put32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24); }
static uint32_t get32(const uint8_t *p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24); }

// Running least squares fit of tile time against coded bytes, with exponential forgetting:
//   time = fit_a + bytes * fit_b.   y is kept in units of 16 us so every product fits in 32 bits.
static int32_t f1, fx, fy, fxx, fxy; static uint32_t fit_b = 16 * 10;        // Q4 us per byte, starts at the wire cost
static void fit_add(uint32_t n, uint32_t dt) {
  int32_t y = (int32_t)(dt >> 4), x = (int32_t)n; if (y > 65535) y = 65535;
  f1 += 1 - (f1 >> 3); fx += x - (fx >> 3); fy += y - (fy >> 3); fxx += x * x - (fxx >> 3); fxy += x * y - (fxy >> 3);
}
static uint32_t fit_a(uint32_t fallback) {
  int32_t det, num, a;
  if (f1 < 2) return fallback;
  det = f1 * fxx - fx * fx; num = f1 * fxy - fx * fy;
  if (f1 >= 4 && det > f1 * f1 * 400) fit_b = num > 0 ? (uint32_t)(num / (det >> 8)) : 0;   // enough spread in tile sizes to trust the slope
  a = ((fy << 4) - (int32_t)((fit_b * (uint32_t)fx) >> 4)) / f1;
  return a > 0 ? (uint32_t)a : 0;
}
// One image session as the HTTP client. mode 0 = adaptive, 1..5 = fixed quality level mode-1.
static void client_session(uint32_t id, int mode, int ntiles, uint32_t deadline_us) {
  static uint16_t size_est[NLEVELS]; static const uint16_t prior[NLEVELS] = {185, 120, 85, 57, 28};
  static uint8_t last_level = 2;                              // the level the previous adaptive image settled on
  uint32_t a_hello, a_us, t_start, sse_sum = 0, over = 256, tmax = 0; int32_t retx_q8 = 0;
  uint32_t t_top = 0, prev_pred = 1; int prev_n = -1, prev_retx = 0;
  int level = mode ? mode - 1 : last_level, margin = 243, since = 3, i, done = 0, crc_bad = 0, fails = 0, retx_total = 0;
  const uint8_t *body; uint8_t lg[24]; int n, retx;
  for (i = 0; i < NLEVELS; i++) size_est[i] = prior[i];
  f1 = fx = fy = fxx = fxy = 0; fit_b = 16 * 10;
  // two hello exchanges: capability exchange, and a first guess of the fixed cost of one exchange
  a_hello = 0xffffffffu;
  for (i = 0; i < 2; i++) { uint32_t t0 = hal_now_us(); n = http_get("/hello", 0, 0, 0, 0, 0, 0, &body, 0, 0, &retx, 1000000); uint32_t dt = hal_now_us() - t0;
    if (n >= 0) { if (dt < a_hello) a_hello = dt; if (i == 0) { if (n > 100) n = 100; tile_buf[0] = 'H'; mcpy(tile_buf + 1, body, n); log_frame(tile_buf, n + 1); } }
    rx_release(); }
  if (a_hello == 0xffffffffu) a_hello = 50000;
  a_us = a_hello;
  t_start = hal_now_us();
  for (i = 0; i < ntiles; i++) {
    uint32_t tabs = hal_now_us(), now = tabs - t_start, t0, dt, crc_s = 0, crc_d = 0, sse = 0, pred[NLEVELS]; int L, ok = 0, late;
    if (i > 0 && prev_n > 0 && !prev_retx) {                 // learn from the whole previous cycle: request, answer, decode, display, log
      uint32_t cyc = tabs - t_top, sm = (cyc << 8) / prev_pred;
      fit_add((uint32_t)prev_n, cyc);
      if (sm < 256) sm = 256;
      if (sm > 1024) sm = 1024;
      over = sm > over ? sm : over - ((over - 256) >> 2);    // decaying maximum of time / prediction
      tmax = cyc > tmax ? cyc : tmax - (tmax >> 3);          // decaying maximum cycle time
    }
    t_top = tabs;
    if (now >= deadline_us) break;
    a_us = fit_a(a_hello);
    { uint32_t lossx = ((uint32_t)retx_q8 * (2 * srtt_us + 10000)) >> 8;            // expected retransmission delay per tile
      for (L = 0; L < NLEVELS; L++) pred[L] = a_us + ((size_est[L] * fit_b) >> 4) + lossx;
      if (!mode) {
        uint32_t n_left = (uint32_t)(ntiles - i), reserve = tmax + (retx_q8 > 8 ? 2 * srtt_us + 10000 : 0), t_left = deadline_us - now, budget, floor4; int best = NLEVELS - 1;
        t_left = t_left > reserve ? t_left - reserve : 0;                               // 1. keep one slow tile in hand for the end
        budget = ((((t_left / n_left) * (uint32_t)margin) >> 8) << 8) / over;           // discounted by how far recent tiles overran
        for (L = 0; L < NLEVELS; L++) if (pred[L] <= budget) { best = L; break; }
        if (best < level) {                                                             // an upgrade is wanted
          uint32_t up = pred[level-1]; int room = up <= budget - (budget >> 3), far = up + (up >> 2) <= budget;
          if (n_left <= 8 || !room || (since < 3 && !far)) best = level;                // 3. never late, 4. only with clear room, at once when far ahead
          else best = level - 1;
        } else if (best > level + 1) best = level + 1;
        floor4 = (pred[NLEVELS-1] * over) >> 8;
        if (t_left < n_left * floor4 + ((n_left * floor4) >> 3)) best = NLEVELS - 1;    // 2. panic early, on measured overrun
        since = best < level ? 0 : best > level ? -3 : since + 1;
        level = best;
      }
    }
    prev_pred = pred[level] ? pred[level] : 1;
    t0 = hal_now_us();
    n = http_get("/img/", id, "/tile/", (uint32_t)i, "?q=", (uint32_t)level, 1, &body, &sse, &crc_s, &retx, deadline_us - now + 300000);
    dt = hal_now_us() - t0; retx_total += retx;
    if (n > 0 && tile_decode(body, n, tile_pix) == 0) { crc_d = hal_crc32(tile_pix, 256); ok = 1; }
    rx_release();
    late = (hal_now_us() - t_start) > deadline_us;
    if (ok) {
      if (crc_d != crc_s) crc_bad++;
      if (!late) { done++; sse_sum += sse; hal_fb_tile(i, tile_pix); }
      size_est[level] = (uint16_t)(size_est[level] + (((int)n - (int)size_est[level]) >> 2));
      retx_q8 += ((retx ? 256 : 0) - retx_q8) >> 3;
    } else { fails++; n = 0; }
    prev_n = ok ? n : -1; prev_retx = retx;
    lg[0] = 'T'; lg[1] = (uint8_t)i; lg[2] = (uint8_t)level; lg[3] = (uint8_t)((ok ? 1 : 0) | (retx ? 2 : 0) | (late ? 4 : 0) | (ok && crc_d == crc_s ? 8 : 0));
    lg[4] = (uint8_t)n; lg[5] = (uint8_t)(n >> 8); put32(lg + 6, dt); put32(lg + 10, crc_d); put32(lg + 14, sse); put32(lg + 18, hal_now_us() - t_start); lg[22] = (uint8_t)margin;
    log_frame(lg, 23);
    hal_led(i);
  }
  hal_edges();                                               // colour the edges of what was received (iCEBreaker only)
  if (!mode) last_level = (uint8_t)level;
  lg[0] = 'R'; lg[1] = (uint8_t)done; lg[2] = (uint8_t)(ntiles - done); lg[3] = (uint8_t)crc_bad; lg[4] = (uint8_t)fails; lg[5] = (uint8_t)retx_total;
  put32(lg + 6, hal_now_us() - t_start); put32(lg + 10, sse_sum); put32(lg + 14, a_us); lg[18] = (uint8_t)hal_board_id();
  log_frame(lg, 19); log_frame(lg, 19);                     // sent twice, the summary frame is not acknowledged
}
static void do_ctrl(void) {
  uint8_t r[40]; int n = 1; uint8_t cmd = ctrl_len ? ctrl_buf[0] : 0, tok = ctrl_tok;
  r[0] = cmd;
  if (cmd == 'P') { r[1] = (uint8_t)hal_board_id(); put32(r + 2, hal_ram_bytes()); put32(r + 6, has_img() ? 16384u : 0u); put32(r + 10, hal_clk_hz()); put32(r + 14, hal_now_us());
    put32(r + 18, st_crcerr); put32(r + 22, hal_overruns()); put32(r + 26, st_retx); r[30] = 7; hal_edge_info(r + 31); n = 39; }   // r[30] = firmware revision
  else if (cmd == 'U') { uint8_t *st = hal_img_store(); uint32_t off = (uint32_t)ctrl_buf[1] | ((uint32_t)ctrl_buf[2] << 8); r[1] = 0;
    if (st && off + (uint32_t)(ctrl_len - 3) <= 65536u) { mcpy(st + off, ctrl_buf + 3, ctrl_len - 3); r[1] = 1; } n = 2; }
  else if (cmd == 'V') { uint32_t off = (uint32_t)ctrl_buf[1] | ((uint32_t)ctrl_buf[2] << 8); int i; for (i = 3; i < ctrl_len; i++) hal_fb_px(off + (uint32_t)(i - 3), ctrl_buf[i]); r[1] = 1; n = 2; }   // viewer: the Mac draws into the framebuffer
  else if (cmd == 'X') { tx_seq = 0; rx_expect = 0; rx_release(); srtt_us = 60000; st_retx = 0; st_crcerr = 0; }   // reset link state
  send_frame(T_CTRLACK, tok, 0, r, n);
  if (cmd == 'S' && ctrl_len >= 8) { uint32_t id = ctrl_buf[1]; int mode = ctrl_buf[2], nt = ctrl_buf[3]; uint32_t dl = get32(ctrl_buf + 4); ctrl_pending = 0; client_session(id, mode, nt, dl); return; }
  ctrl_pending = 0;
}
int main(void) {
  hal_led(0x81);
  for (;;) {
    link_poll();
    if (ctrl_pending) do_ctrl();
    if (rx_done) serve();
    hal_idle();
  }
}
