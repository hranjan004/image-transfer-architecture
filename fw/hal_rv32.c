// Board HAL: memory mapped peripherals of soc_core.v (identical on both boards).
#include "hal.h"
#define IO ((volatile uint32_t *)0x02000000)
enum { R_UDATA = 0, R_USTAT, R_TIMER, R_CRC, R_CRCINIT, R_BOARD, R_RAM, R_HZ, R_LED, R_FB, R_EXT, R_FBSTAT, R_SPI, R_SPICS, R_EDGE, R_EDGESUM, R_EDGEINFO };
uint32_t hal_now_us(void) { return IO[R_TIMER]; }
int hal_getc(void) { uint32_t v = IO[R_UDATA]; return (v & 0x100) ? (int)(v & 0xff) : -1; }
void hal_putc(uint8_t c) { while (!(IO[R_USTAT] & 2)) ; IO[R_UDATA] = c; }
void hal_flush(void) {}
void hal_idle(void) {}
uint32_t hal_crc32(const uint8_t *p, int n) { IO[R_CRCINIT] = 0; while (n-- > 0) IO[R_CRC] = *p++; return IO[R_CRC]; }
int hal_board_id(void) { return (int)IO[R_BOARD]; }
uint32_t hal_clk_hz(void) { return IO[R_HZ]; }
uint32_t hal_ram_bytes(void) { return IO[R_RAM]; }
uint8_t *hal_img_store(void) { return IO[R_EXT] ? (uint8_t *)0x40000000 : (uint8_t *)0; }
uint8_t *hal_img_plane(uint32_t id) { return IO[R_EXT] ? (uint8_t *)(id == 201 ? 0x40004000 : 0x40000000) : (uint8_t *)0; }
void hal_fb_tile(int idx, const uint8_t *pix) {
  int x, y; uint32_t base;
  if (IO[R_BOARD] != 2) return;
  base = (uint32_t)(((idx >> 3) << 11) + ((idx & 7) << 4));
  for (y = 0; y < 16; y++) for (x = 0; x < 16; x++) { uint32_t a = base + (uint32_t)(y << 7) + (uint32_t)x; uint8_t v = pix[(y << 4) + x];
    ((uint8_t *)0x40004000)[a] = v;                          // copy for the HSV edge stage
    while (IO[R_FBSTAT] & 1) ; IO[R_FB] = (a << 8) | v; }
}
void hal_fb_px(uint32_t addr, uint8_t v) { if (IO[R_BOARD] != 2) return; while (IO[R_FBSTAT] & 1) ; IO[R_FB] = ((addr & 0x3fff) << 8) | v; }
// SPI flash image on the Cu: 8 byte magic at 0x100000, then 64 tiles of 256 bytes from 0x100100, tile after tile.
static uint8_t spi(uint8_t b) { uint32_t v; IO[R_SPI] = b; while ((v = IO[R_SPI]) & 0x100) ; return (uint8_t)v; }
static void fl_read(uint32_t a, uint8_t *p, int n) { IO[R_SPICS] = 0; spi(3); spi((uint8_t)(a >> 16)); spi((uint8_t)(a >> 8)); spi((uint8_t)a); while (n-- > 0) *p++ = spi(0); IO[R_SPICS] = 1; }
static uint8_t fl_state;                                     // 0 not probed, 1 image present, 2 none
int hal_flash_tile(uint32_t n, uint8_t *pix) {
  if (IO[R_BOARD] != 1) return 0;
  if (!fl_state) { uint8_t m[8]; static const char magic[8] = "T16IMG01"; volatile int d; int i;
    IO[R_SPICS] = 0; spi(0xAB); IO[R_SPICS] = 1; for (d = 0; d < 2000; d++) ;      // wake the flash after configuration
    fl_read(0x100000, m, 8); fl_state = 1; for (i = 0; i < 8; i++) if (m[i] != (uint8_t)magic[i]) fl_state = 2; }
  if (fl_state != 1) return 0;
  if (pix) fl_read(0x100100 + (n << 8), pix, 256);
  return 1;
}
static void edge_run(uint32_t cmd) { while (IO[R_FBSTAT] & 1) ; IO[R_EDGE] = cmd; while (IO[R_EDGE] & 1) ; }
void hal_edges(void) { if (IO[R_BOARD] == 2) edge_run(1); }
const uint8_t *hal_edge_tile(uint32_t n) { if (IO[R_BOARD] != 2) return 0; edge_run(2 | (n << 8)); return (const uint8_t *)0x4000a000; }
void hal_edge_info(uint8_t *o) { int i; for (i = 0; i < 8; i++) o[i] = (uint8_t)(IO[R_EDGESUM + (i >> 2)] >> ((i & 3) << 3)); }
void hal_led(int v) { IO[R_LED] = (uint32_t)v; }
uint32_t hal_overruns(void) { return IO[R_USTAT] >> 8; }
