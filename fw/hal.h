#ifndef HAL_H
#define HAL_H
#include <stdint.h>
uint32_t hal_now_us(void);
int hal_getc(void);                 // next received byte or -1
void hal_putc(uint8_t c);
void hal_flush(void);
void hal_idle(void);
uint32_t hal_crc32(const uint8_t *p, int n);     // IEEE CRC-32, same as zlib
int hal_board_id(void);             // 1 = Alchitry Cu, 2 = iCEBreaker
uint32_t hal_clk_hz(void);
uint32_t hal_ram_bytes(void);
uint8_t *hal_img_store(void);       // 16384 byte image store, or 0 when the board has none
int hal_flash_tile(uint32_t n, uint8_t *pix);    // tile n of the image in SPI flash, 1 if present (pix may be 0 to probe)
void hal_fb_tile(int idx, const uint8_t *pix);   // show a decoded tile (no-op without a display)
void hal_fb_px(uint32_t addr, uint8_t v);       // one framebuffer pixel, addr = y * 128 + x
void hal_edges(void);                            // run the hardware HSV edge stage over the displayed image and wait
uint32_t hal_edge_sum(void);                     // checksum of the edge image it produced
void hal_led(int v);
uint32_t hal_overruns(void);
#endif
