// Native HAL: the node talks to a tty (a pty from the relay, or a real serial port).
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <poll.h>
#include <termios.h>
#include <time.h>
#include "../fw/hal.h"
static int fd = -1, board = 1; static uint8_t ib[4096]; static int in, ip; static uint8_t ob[4096]; static int on;
static uint8_t store[16384]; static uint8_t fb[16384]; static const char *fbpath;
void host_init(int argc, char **argv) {
  if (argc < 3) { fprintf(stderr, "usage: node <tty> <board 1|2> [fb.gray]\n"); exit(2); }
  fd = open(argv[1], O_RDWR | O_NOCTTY | O_NONBLOCK); if (fd < 0) { perror("open"); exit(2); }
  struct termios t; if (!tcgetattr(fd, &t)) { cfmakeraw(&t); tcsetattr(fd, TCSANOW, &t); }
  board = atoi(argv[2]); fbpath = argc > 3 ? argv[3] : 0; memset(fb, 128, sizeof fb);
}
uint32_t hal_now_us(void) { struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return (uint32_t)(ts.tv_sec * 1000000ull + ts.tv_nsec / 1000); }
int hal_getc(void) { if (ip >= in) { ssize_t r = read(fd, ib, sizeof ib); if (r <= 0) return -1; in = (int)r; ip = 0; } return ib[ip++]; }
void hal_flush(void) { int o = 0; while (o < on) { ssize_t w = write(fd, ob + o, on - o); if (w > 0) o += (int)w; else usleep(100); } on = 0; }
void hal_putc(uint8_t c) { ob[on++] = c; if (on == sizeof ob) hal_flush(); }
void hal_idle(void) { struct pollfd p = { fd, POLLIN, 0 }; poll(&p, 1, 1); }
uint32_t hal_crc32(const uint8_t *p, int n) { uint32_t c = 0xffffffffu; int i, k; for (i = 0; i < n; i++) { c ^= p[i]; for (k = 0; k < 8; k++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1))); } return ~c; }
int hal_board_id(void) { return board; }
uint32_t hal_clk_hz(void) { return board == 1 ? 25000000u : 12000000u; }
uint32_t hal_ram_bytes(void) { return 12288u; }
uint8_t *hal_img_store(void) { return board == 2 ? store : 0; }
void hal_fb_tile(int idx, const uint8_t *pix) { int y; for (y = 0; y < 16; y++) memcpy(fb + (((idx >> 3) << 4) + y) * 128 + ((idx & 7) << 4), pix + y * 16, 16);
  if (fbpath) { FILE *f = fopen(fbpath, "wb"); if (f) { fwrite(fb, 1, sizeof fb, f); fclose(f); } } }
void hal_fb_px(uint32_t addr, uint8_t v) { fb[addr & 0x3fff] = v; }
int hal_flash_tile(uint32_t n, uint8_t *pix) { (void)n; (void)pix; return 0; }
uint8_t *hal_img_plane(uint32_t id) { (void)id; return hal_img_store(); }
void hal_edges(void) {}
const uint8_t *hal_edge_tile(uint32_t n) { (void)n; return 0; }
void hal_edge_info(uint8_t *o) { memset(o, 0, 8); }
void hal_led(int v) { (void)v; }
uint32_t hal_overruns(void) { return 0; }
