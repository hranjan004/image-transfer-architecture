#include "codec.h"
// Three level 2D S-transform (integer Haar), deadzone shift quantiser, per-subband Rice coding.
static int16_t cf[256];
static const uint8_t shifts[NLEVELS][3] = {{0,0,0},{2,1,1},{3,2,1},{4,3,2},{15,3,2}}; // [quality][decomposition-1], ladder chosen from measured rate/PSNR

#ifdef __riscv
#define HOT __attribute__((optimize("O2")))
#else
#define HOT
#endif
static HOT void fwd(void) {
  int n, i, j; int16_t t[16];
  for (n = 16; n >= 4; n >>= 1) {
    int h = n >> 1;
    for (i = 0; i < n; i++) {
      int16_t *r = cf + (i << 4);
      for (j = 0; j < h; j++) { int d = r[2*j+1] - r[2*j]; t[h+j] = (int16_t)d; t[j] = (int16_t)(r[2*j] + (d >> 1)); }
      for (j = 0; j < n; j++) r[j] = t[j];
    }
    for (i = 0; i < n; i++) {
      for (j = 0; j < h; j++) { int a = cf[(j<<5)+i], b = cf[(j<<5)+16+i]; int d = b - a; t[h+j] = (int16_t)d; t[j] = (int16_t)(a + (d >> 1)); }
      for (j = 0; j < n; j++) cf[(j<<4)+i] = t[j];
    }
  }
}
static HOT void inv(void) {
  int n, i, j; int16_t t[16];
  for (n = 4; n <= 16; n <<= 1) {
    int h = n >> 1;
    for (i = 0; i < n; i++) {
      for (j = 0; j < h; j++) { int l = cf[(j<<4)+i], d = cf[((h+j)<<4)+i]; int a = l - (d >> 1); t[2*j] = (int16_t)a; t[2*j+1] = (int16_t)(d + a); }
      for (j = 0; j < n; j++) cf[(j<<4)+i] = t[j];
    }
    for (i = 0; i < n; i++) {
      int16_t *r = cf + (i << 4);
      for (j = 0; j < h; j++) { int l = r[j], d = r[h+j]; int a = l - (d >> 1); t[2*j] = (int16_t)a; t[2*j+1] = (int16_t)(d + a); }
      for (j = 0; j < n; j++) r[j] = t[j];
    }
  }
}
// band b = 0..8: decomposition 3,3,3,2,2,2,1,1,1 ; orientation 0,1,2
static void band_geom(int b, int *x0, int *y0, int *s, int *dl) {
  int o = b; int d = 3;
  while (o >= 3) { o -= 3; d--; }
  *dl = d; *s = 16 >> d;
  *x0 = (o != 1) ? *s : 0; *y0 = (o != 0) ? *s : 0;
}
// dequantise the quantised indices held in cf, inverse transform, clamp to 8 bits
static void reconstruct(int level, uint8_t *out) {
  int b, x, y;
  for (b = 0; b < 9; b++) {
    int x0, y0, s, dl; band_geom(b, &x0, &y0, &s, &dl);
    int sh = shifts[level][dl-1];
    if (sh == 0) continue;
    for (y = y0; y < y0 + s; y++) for (x = x0; x < x0 + s; x++) {
      int q = cf[(y<<4)+x];
      if (sh == 15 || q == 0) { cf[(y<<4)+x] = 0; continue; }
      int m = q < 0 ? -q : q; m = (m << sh) + ((1 << sh) >> 1);
      cf[(y<<4)+x] = (int16_t)(q < 0 ? -m : m);
    }
  }
  inv();
  for (x = 0; x < 256; x++) { int v = cf[x]; out[x] = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v); }
}
// bit writer / reader
static uint8_t *bp; static int bpos, bmax; static uint32_t bacc; static int bn;
static void putbits(uint32_t v, int n) {
  bacc = (bacc << n) | v; bn += n;
  while (bn >= 8) { bn -= 8; if (bpos < bmax) bp[bpos] = (uint8_t)(bacc >> bn); bpos++; }
}
static const uint8_t *rp; static int rpos, rmax, rerr;
static uint32_t getbits(int n) {
  while (bn < n) { uint32_t byte = 0; if (rpos < rmax) byte = rp[rpos]; else rerr = 1; rpos++; bacc = (bacc << 8) | byte; bn += 8; }
  bn -= n;
  return (bacc >> bn) & ((1u << n) - 1);
}
int tile_encode(const uint8_t *pix, int level, uint8_t *out, uint8_t *recon, uint32_t *sse) {
  int i, b, x, y;
  if (level < 0) level = 0;
  if (level >= NLEVELS) level = NLEVELS - 1;
  for (i = 0; i < 256; i++) cf[i] = pix[i];
  fwd();
  bp = out; bpos = 0; bmax = TILE_MAXBYTES; bacc = 0; bn = 0;
  putbits((uint32_t)level, 8);
  putbits((uint32_t)cf[0], 8); putbits((uint32_t)cf[1], 8); putbits((uint32_t)cf[16], 8); putbits((uint32_t)cf[17], 8);
  for (b = 0; b < 9; b++) {
    int x0, y0, s, dl; band_geom(b, &x0, &y0, &s, &dl);
    int sh = shifts[level][dl-1];
    uint32_t A = 0; uint32_t n = 0;
    for (y = y0; y < y0 + s; y++) for (x = x0; x < x0 + s; x++) {
      int c = cf[(y<<4)+x]; int q;
      if (sh == 15) q = 0; else { int m = c < 0 ? -c : c; m >>= sh; q = c < 0 ? -m : m; }
      cf[(y<<4)+x] = (int16_t)q;
      A += (uint32_t)((q << 1) ^ (q >> 31)); n++;
    }
    if (A == 0) { putbits(0, 1); continue; }
    int k = 0; while ((n << k) < A) k++;
    putbits(1, 1); putbits((uint32_t)k, 4);
    for (y = y0; y < y0 + s; y++) for (x = x0; x < x0 + s; x++) {
      int q = cf[(y<<4)+x];
      uint32_t u = (uint32_t)((q << 1) ^ (q >> 31));
      uint32_t hi = u >> k;
      if (hi < 15) { putbits(((1u << hi) - 1) << 1, (int)hi + 1); if (k) putbits(u & ((1u << k) - 1), k); }
      else { putbits(0x7fff, 15); putbits(u, 12); }
    }
  }
  if (bn) putbits(0, 8 - bn);
  if (bpos > 256) {                       // incompressible at this level: raw fallback, always exact
    out[0] = 0x80 | (uint8_t)level;
    for (i = 0; i < 256; i++) { out[1+i] = pix[i]; recon[i] = pix[i]; }
    *sse = 0; return 257;
  }
  if (level == 0) { for (i = 0; i < 256; i++) recon[i] = pix[i]; *sse = 0; return bpos; }
  reconstruct(level, recon);
  { uint32_t e = 0; for (i = 0; i < 256; i++) { int d = (int)pix[i] - (int)recon[i]; if (d) { if (d < 0) d = -d; e += (uint32_t)d * (uint32_t)d; } } *sse = e; }
  return bpos;
}
int tile_decode(const uint8_t *in, int len, uint8_t *pix) {
  int i, b, x, y, level;
  if (len < 5) return -1;
  if (in[0] & 0x80) { if (len != 257) return -1; for (i = 0; i < 256; i++) pix[i] = in[1+i]; return 0; }
  level = in[0]; if (level >= NLEVELS) return -1;
  for (i = 0; i < 256; i++) cf[i] = 0;
  cf[0] = in[1]; cf[1] = in[2]; cf[16] = in[3]; cf[17] = in[4];
  rp = in; rpos = 5; rmax = len; rerr = 0; bacc = 0; bn = 0;
  for (b = 0; b < 9; b++) {
    int x0, y0, s, dl; band_geom(b, &x0, &y0, &s, &dl);
    if (!getbits(1)) continue;
    int k = (int)getbits(4);
    for (y = y0; y < y0 + s; y++) for (x = x0; x < x0 + s; x++) {
      uint32_t hi = 0, u;
      for (;;) {                                         // unary prefix read straight from the bit buffer
        if (hi == 15) break;
        if (!bn) { uint32_t byte = 0; if (rpos < rmax) byte = rp[rpos]; else rerr = 1; rpos++; bacc = (bacc << 8) | byte; bn = 8; }
        bn--; if (!((bacc >> bn) & 1)) break;
        hi++;
      }
      if (hi < 15) u = (hi << k) | (k ? getbits(k) : 0); else u = getbits(12);
      cf[(y<<4)+x] = (int16_t)((int)(u >> 1) ^ -(int)(u & 1));
      if (rerr) return -1;
    }
  }
  if (rerr) return -1;
  reconstruct(level, pix);
  return 0;
}
uint8_t synth_pixel(int id, int x, int y) {
  int v;
  x = (x + (id << 2)) & 127;
  v = x + (y >> 1) + 32;                                           // smooth ramp
  if (x + y < 50) v = 30 + (y >> 2);                               // dark corner with a diagonal edge
  if (x >= 40 && x < 88 && y >= 24 && y < 72) v = 230 - ((x - 40) << 1) + ((y - 24) >> 1);   // bright panel
  if (y >= 100) v = ((x ^ y) & 8) ? 200 : 60;                      // checker texture
  if (x >= 96 && y < 48) v = ((((x << 3) - x) ^ ((y << 4) - y - (y << 1))) + (x << 1)) & 255; // busy texture
  if (y >= 76 && y < 100 && x >= 16 && x < 112) v = 128 + (((x - 16) & 31) << 2) - ((y - 76) << 1);  // sawtooth bars
  return (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v);
}
void synth_tile(int id, int tx, int ty, uint8_t *pix) {
  int x, y;
  for (y = 0; y < 16; y++) for (x = 0; x < 16; x++) pix[(y<<4)+x] = synth_pixel(id, (tx<<4)+x, (ty<<4)+y);
}
