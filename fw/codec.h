// Tile codec shared by both boards and the Mac reference. Integer only, no multiplies in the coding path.
#ifndef CODEC_H
#define CODEC_H
#include <stdint.h>
#define TILE_PIX 256
#define TILE_MAXBYTES 257
#define NLEVELS 5
// Encode one 16x16 tile at quality level 0 (lossless) .. 4 (coarsest). Writes the decoder's exact
// reconstruction to recon and the sum of squared error to *sse. Returns coded bytes (<= 257).
int tile_encode(const uint8_t *pix, int level, uint8_t *out, uint8_t *recon, uint32_t *sse);
// Decode a tile. Returns 0 on success, -1 on a malformed stream.
int tile_decode(const uint8_t *in, int len, uint8_t *pix);
// Procedural test card (no multiplies), image id 0..127, tile coordinates 0..7.
uint8_t synth_pixel(int id, int x, int y);
void synth_tile(int id, int tx, int ty, uint8_t *pix);
#endif
