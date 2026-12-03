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
uint8_t *hal_img_plane(uint32_t id);             // image served as id: the store, or for id 201 the image last decoded here
void hal_edges(void);                            // run the hardware HSV edge stage over the decoded image and wait
const uint8_t *hal_edge_tile(uint32_t n);        // H (256 bytes) then V (256 bytes) of tile n of that image, or 0
void hal_edge_info(uint8_t *out8);               // checksum, then gain and max magnitude, of the last full run
void hal_led(int v);
uint32_t hal_overruns(void);
#endif
