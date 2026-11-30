#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "../fw/codec.h"
// usage: test_codec [raw128x128.gray]   -> rate/PSNR per level, exactness checks, fuzz
int main(int argc, char **argv) {
  static uint8_t img[128*128]; int x, y, L, t, fails = 0;
  if (argc > 1) { FILE *f = fopen(argv[1], "rb"); if (!f || fread(img, 1, sizeof img, f) != sizeof img) { fprintf(stderr, "bad image\n"); return 2; } fclose(f); }
  else for (y = 0; y < 128; y++) for (x = 0; x < 128; x++) img[y*128+x] = synth_pixel(0, x, y);
  for (L = 0; L < NLEVELS; L++) {
    long bytes = 0; double sse = 0; int raw = 0, maxb = 0;
    for (t = 0; t < 64; t++) {
      uint8_t pix[256], out[300], rec[256], dec[256]; uint32_t e;
      for (y = 0; y < 16; y++) memcpy(pix + y*16, img + ((t/8)*16+y)*128 + (t%8)*16, 16);
      int n = tile_encode(pix, L, out, rec, &e);
      if (n > 257) fails++;
      if (tile_decode(out, n, dec)) fails++;
      if (memcmp(dec, rec, 256)) fails++;
      uint32_t e2 = 0; for (x = 0; x < 256; x++) { int d = pix[x] - dec[x]; e2 += d*d; }
      if (e2 != e) fails++;
      if (L == 0 && e) fails++;
      bytes += n; sse += e; raw += (out[0] & 0x80) != 0; if (n > maxb) maxb = n;
    }
    double mse = sse / 16384.0;
    printf("L%d bytes=%ld bytes_per_tile=%.1f bpp=%.3f psnr_db=%.2f raw_tiles=%d max_tile=%d\n", L, bytes, bytes/64.0, bytes*8.0/16384, mse == 0 ? 99.0 : 10*log10(65025.0/mse), raw, maxb);
  }
  // fuzz: random tiles must round trip and never exceed 257 bytes; truncated streams must not crash
  srand(1);
  for (t = 0; t < 20000; t++) {
    uint8_t pix[256], out[300], rec[256], dec[256]; uint32_t e; int mode = t % 4;
    for (x = 0; x < 256; x++) pix[x] = mode == 0 ? rand() : mode == 1 ? (rand() & 1 ? 255 : 0) : mode == 2 ? 128 + (rand() % 9) - 4 : (uint8_t)(x + (rand() & 3));
    L = rand() % NLEVELS;
    int n = tile_encode(pix, L, out, rec, &e);
    if (n > 257 || tile_decode(out, n, dec) || memcmp(dec, rec, 256)) fails++;
    if (L == 0 && memcmp(dec, pix, 256)) fails++;
    if (n > 6) tile_decode(out, rand() % n, dec);
  }
  printf("fuzz_and_exactness_failures=%d\n", fails);
  return fails != 0;
}
