# Image Transfer Architecture

**Status: ongoing project.** Two different FPGA boards, each running a small RISC-V computer, fetch images from each other over HTTP and get every pixel across intact. The rate controller is still being tuned, and a hardware transform is planned.

![The lossless loop between the two boards](docs/media/lossless_loop.gif)

| What was measured on the two boards | Result |
| --- | --- |
| Lossless transfers in both directions, three images | 15 transfers, 960 tiles, every tile bit exact, no retransmissions |
| The same images checked with cmp, shasum, ffmpeg and OpenCV | identical files, PSNR infinite, SSIM 1.000000 |
| Link capped at 4,000 bytes per second, 4 second deadline | the controller delivers 64 of 64 tiles, a fixed lossless setting delivers 39 to 46 |
| One frame in five dropped, 6 second deadline | every tile still arrives, in both directions |
| 60 images in a row while the link keeps changing | 3,840 of 3,840 tiles before the deadline |
| All tiles decoded on hardware in these runs | 8,214, none different from the host reference |
| Hue of every edge, computed in logic from tables | within 0.97 hue units of OpenCV's floating point result |
| Size | 4,041 logic cells on the iCEBreaker, 2,670 on the Cu, one 9 kB firmware for both |

An Alchitry Cu and an iCEBreaker each run the same PicoRV32 system and the same firmware. One asks the other for an image, one 16 by 16 tile per HTTP request, and chooses the quality of every tile so that the whole image arrives before a deadline. The iCEBreaker then computes the hue and strength of every edge in hardware, shows it on HDMI, and serves it back. A relay on the host computer carries the bytes between the boards, can degrade the link on purpose, and checks every result independently.

![A transfer on a clean link](docs/media/transfer_clean.gif) ![A transfer with the link capped at 6,000 bytes per second](docs/media/transfer_6000.gif)

The animations replay real sessions recorded on the boards with the current build. In the first one the photograph in the Cu's SPI flash goes to the iCEBreaker, whose edge stage runs on it, and the Cu fetches the result back. In the two smaller ones the strip under the picture shows the quality level the controller chose for each tile, from green (lossless) to red (coarsest). All images in this repository are pixel reconstructions from logged data and the reference codec. None is a camera photo.

## The system

| Machine | Hardware | Role |
| --- | --- | --- |
| Alchitry Cu V2 | iCE40 HX8K, CPU at 25 MHz | HTTP server and client. Keeps its image in SPI flash and reads one tile per request |
| iCEBreaker V1.1a | iCE40 UP5K, CPU at 12 MHz, DVI Pmod | HTTP server and client. Keeps its image in SPRAM, shows decoded tiles on HDMI and colours their edges in hardware |
| Host | Python relay between the two USB serial ports | Forwards frames, emulates loss, delay and bandwidth caps, recomputes every tile |

One RTL tree and one firmware binary serve both boards. The same C source also builds natively on the host, which is how the design is tested before it reaches hardware.

| Layer | Source | Job |
| --- | --- | --- |
| Rate controller | `fw/node.c` | picks quality level 0 to 4 before each tile |
| HTTP/1.1 subset | `fw/node.c` | one tile per GET, with the tile's error and CRC in the response headers |
| Tile codec | `fw/codec.c` | three level integer Haar transform, shift quantiser, Rice coding, no multiplies |
| Reliable link | `fw/node.c` | COBS frames, CRC-32, Go-Back-N with a window of four |
| HSV edge stage | `rtl/edge_hsv.v` | Sobel, table based hue and value of every edge, on the iCEBreaker |
| UART, FIFO, CRC, timer, SPI | `rtl/soc_core.v` | hardware that moves and timestamps bytes |
| CPU | `rtl/picorv32.v` | PicoRV32, RV32IC, no multiplier |

| Resource | Alchitry Cu V2 | iCEBreaker |
| --- | --- | --- |
| Logic cells | 2,670 of 7,680 | 4,041 of 5,280 |
| Block RAM | 29 of 32 | 29 of 30 |
| SPRAM | none | 4 of 4 |
| DSP blocks | none | 7 of 8 |
| Timing limit reported by nextpnr | 52 MHz | 20 MHz |
| Firmware | 9,012 bytes in a 12,288 byte RAM | same binary |

## The codec

![The five quality levels](docs/media/quality_ladder.png)

Each tile is transformed, quantised by right shifts and Rice coded. Level 0 is lossless. The encoder decodes its own output, so each response carries the exact squared error and the CRC-32 of the pixels the receiver will produce. A tile that will not compress falls back to raw pixels, which fixes the worst case at 257 bytes.

## The controller

Before each tile the client divides the time left by the tiles left, predicts how long a tile would take at each level from a running least squares fit of time against coded bytes, and picks the best level that fits. It keeps one slow tile of time in reserve, drops to the coarsest level early when the deadline is at risk, and never upgrades in the last eight tiles.

![PSNR against link cap](docs/media/psnr_vs_cap.png)

| Link cap | Direction | Adaptive | Fixed level 0 | Fixed level 2 | Fixed level 4 |
| --- | --- | --- | --- | --- | --- |
| none | Cu fetches | 64 tiles, 50.7 dB | 64, lossless | 64, 40.2 dB | 64, 25.2 dB |
| none | iCEBreaker fetches | 64, 37.3 dB | 64, lossless | 64, 38.7 dB | 64, 28.5 dB |
| 12,000 B/s | Cu fetches | 64, 30.1 dB | 64, lossless | 64, 40.2 dB | 64, 25.2 dB |
| 12,000 B/s | iCEBreaker fetches | 64, 35.7 dB | 64, lossless | 64, 38.7 dB | 64, 28.5 dB |
| 8,000 B/s | Cu fetches | 64, 29.1 dB | 64, lossless | 64, 40.2 dB | 64, 25.2 dB |
| 8,000 B/s | iCEBreaker fetches | 64, 34.1 dB | 59, 30.9 dB | 64, 38.7 dB | 64, 28.5 dB |
| 6,000 B/s | Cu fetches | 64, 27.9 dB | 58, 26.9 dB | 64, 40.2 dB | 64, 25.2 dB |
| 6,000 B/s | iCEBreaker fetches | 64, 31.3 dB | 51, 25.3 dB | 64, 38.7 dB | 64, 28.5 dB |
| 4,000 B/s | Cu fetches | 64, 26.4 dB | 46, 18.9 dB | 27, 14.1 dB | 64, 25.2 dB |
| 4,000 B/s | iCEBreaker fetches | 64, 28.9 dB | 39, 23.3 dB | 55, 28.8 dB | 64, 28.5 dB |

These are measurements on the two boards with the current build and a 4 second deadline. The Cu fetches the camera image from the iCEBreaker, and the iCEBreaker fetches the Chelsea image from the Cu. Each cell is tiles shown out of 64, then PSNR, with missing tiles scored as gray. The chart above shows the Cu fetching. The controller delivered the full image in every one of these runs, where fixed levels lose tiles on the tighter links. It does not yet match the best fixed level on easier links, which is the open tuning problem.

In a run of 60 images with the link changing every four images and the two boards swapping roles, all 3,840 tiles arrived before the deadline. Across the 115 sessions of this measurement set the boards decoded 7,254 tiles and every one matched the host reference. With 20% of frames dropped and a 6 second deadline, both directions still delivered every tile.

## Where the time goes

| Client | Server computing | Response on the wire | Client computing |
| --- | --- | --- | --- |
| Cu, served by the 12 MHz iCEBreaker | 23 to 31 ms | 0.3 to 5 ms | 10 to 14 ms |
| iCEBreaker, served by the 25 MHz Cu | 13 to 17 ms | 0.2 to 3 ms | 20 to 28 ms |

The processors are the bottleneck, not the link. A full image takes 2.1 to 2.9 seconds on a clean link.

## HDMI output

![The iCEBreaker's HDMI frame](docs/media/hdmi_frame.png)

The iCEBreaker draws each tile into a 128 by 128 framebuffer as it decodes it. The video logic shows two windows at twice the size. The left one is the decoded image, with its eight bit samples dithered to the four bits per colour of the DVI Pmod. The right one is the edge image described next.

## HSV edge stage

![The decoded image, the H plane, the V plane and their colour image for the three sample images](docs/media/hue_gallery.png)

When an image has arrived, a hardware block on the iCEBreaker computes a hue and a value for every pixel. The hue is the direction of the edge at that pixel and the value is its strength, so flat areas stay black and every edge takes a colour that tells which way it faces. The method is the HSV stage of my earlier Sobel pipeline, rebuilt here as a sequential block that reads the image and its three tables from SPRAM. The formulas are in the next section.

The block makes two passes over the image. The first finds the strongest edge. The second writes each pixel to the colour framebuffer and folds the H and V bytes into a checksum. The firmware can also ask the block for the H and V bytes of a single tile, which is how the iCEBreaker serves both planes over HTTP as images 202 and 203. The pictures above are those planes as the Cu fetched them.

![The HDMI frame for the three images](docs/media/hue_stage.gif)

## Formulas

### Transfer

A 128 by 128 image is 64 tiles of 16 by 16 pixels, and tile `n` has its top left corner at `x = 16 * (n mod 8)`, `y = 16 * floor(n / 8)`. One HTTP request moves one tile.

```
GET /img/<id>/tile/<n>?q=<level>          level 0 (lossless) to 4
200 OK  Content-Length, X-Tile: n, X-SSE: squared error of this tile, X-CRC32: CRC of the decoded pixels
```

Transform. Each tile goes through three levels of the integer Haar transform (S transform), on rows and then on columns, on the 16, 8 and 4 wide low band. For a pair `a`, `b`:

```
forward    d = b - a          l = a + floor(d / 2)
inverse    a = l - floor(d / 2)    b = d + a
```

Both use only adds and shifts and the inverse undoes the forward exactly, which is what makes level 0 lossless.

Quantiser. The 2 by 2 low band is sent as is. Each of the other nine bands is divided by a power of two that depends on the level and on the decomposition (3 is the coarsest detail, 1 the finest):

```
shift s      decomposition 3   2   1
level 0                    0   0   0
level 1                    2   1   1
level 2                    3   2   1
level 3                    4   3   2
level 4                 drop   3   2

encode   q  = sign(c) * floor(|c| / 2^s)
decode   c' = sign(q) * (|q| * 2^s + 2^(s-1))      and 0 when q = 0
```

Entropy code. Each band is Rice coded with its own parameter `k`:

```
u = 2q for q >= 0,  -2q - 1 for q < 0                   zigzag to unsigned
k = smallest k with  count * 2^k >= sum of u            a band of zeros costs one bit
code(u) = floor(u / 2^k) ones, a zero, then the low k bits of u
          fifteen ones followed by u in 12 bits when floor(u / 2^k) >= 15
```

A tile that would exceed 256 bytes is sent raw in 257 bytes.

Framing and retransmission. Every HTTP message is cut into frames of up to 120 payload bytes:

```
frame = COBS( type | seq | ack | payload | CRC-32 )  0x00
```

CRC-32 is the zlib polynomial, computed in hardware. The sender keeps a Go-Back-N window of four frames, retransmits from the oldest unacknowledged frame on a timeout or a duplicate acknowledgement, and takes the peer's reply as an acknowledgement.

Rate control. Before each tile the client predicts the time of a full request cycle at every level from a least squares fit with forgetting, and takes the best level that fits its share of the time left:

```
pred(L)  = a + b * size(L) + p_retx * (2 * srtt + 10 ms)
budget   = ((deadline - now - reserve) / tiles_left) * (243 / 256) / over
level    = lowest L with pred(L) <= budget
```

`a` and `b` are the fitted fixed and per byte costs, `size(L)` is a running mean of the coded size at level `L`, `reserve` is one slow cycle, and `over` is a decaying maximum of measured time over predicted time. An upgrade needs clear room, is not made in the last eight tiles, and the level moves by one step at a time, except that the controller drops straight to level 4 when even that would no longer finish.

Quality. The server decodes its own output, so each response carries the exact error:

```
MSE  = (sum of X-SSE over the displayed tiles + error of missing tiles) / 16384
PSNR = 10 * log10(255^2 / MSE)                infinite when the image is bit exact
SSIM   with an 11 tap Gaussian window, sigma 1.5
```

### HSV edge stage

```
Gx = [-1 0 1; -2 0 2; -1 0 1] * image          Gy = transpose of that kernel, border pixels replicated
mag = sqrt(Gx^2 + Gy^2)
H   = 179 * (atan2(Gy, Gx) + pi) / (2 * pi)    0 to 179
V   = 255 * sigmoid(8 * (mag / max - 0.5))     max = strongest edge in the image
S   = 255
```

None of these is computed directly. Each comes from a table:

```
mag    sum = Gx^2 + Gy^2 (two DSP squares)
       row = floor(sum / 64) for sum < 65536, else 1024 + floor(sum / 2048)
       mag = SQRT[row]                          each row holds the root of its midpoint

H      shift |Gx| and |Gy| together until the larger is 32 to 63
       hi = larger, lo = smaller, swap = |Gy| > |Gx|
       t  = HUE[{hi[4:0], lo[5:0]}]             atan(lo / hi) in 1/8 hue units, 0 to 179
       a  = 358 - t if swap, else t
       h8 = a          Gx < 0, Gy < 0           h8 = 1432 - a    Gx < 0, Gy >= 0
            716 - a    Gx >= 0, Gy < 0               716 + a     Gx >= 0, Gy >= 0
       H  = floor((h8 + 4) / 8)

V      gain = round(4096 * 511 / max)           one division per image
       V    = VALUE[min(floor(mag * gain / 4096), 511)]
       VALUE[i] = floor(255 / (1 + exp(-8 * (i / 511 - 0.5))))
```

Against the exact formulas the hue is within 1.01 hue units (one unit is two degrees) for every gradient of magnitude 8 or more, 0.28 on average, and the magnitude is within 2.2.

For the display the pair is turned into the 12 bit colour of the DVI Pmod, with six sectors of 30 hue units:

```
sector = floor(H / 30)      f = H mod 30
q = floor(V * (30 - f) / 30)     t = floor(V * f / 30)        x / 30 is (x * 8739) >> 18
(R, G, B) = (V, t, 0) (q, V, 0) (0, V, t) (0, q, V) (t, 0, V) (V, 0, q) for sector 0 to 5, top four bits of each
```

The checksum the board reports is `acc = rotate_left(acc, 1) xor (H * 256 + V)` over the pixels in raster order.

### Layout

Addresses, as the CPU sees them on both boards:

```
0x0000_0000   12,288 bytes of block RAM: firmware, data and stack
0x0200_0000   IO registers, one word each:
              0 UART data   1 UART status   2 microsecond timer   3 CRC-32 data   4 CRC-32 reset
              5 board id    6 RAM size      7 clock frequency     8 LEDs          9 framebuffer write
              10 external RAM size   11 framebuffer busy   12 SPI byte   13 SPI chip select
              14 edge stage start and busy   15 edge checksum   16 edge gain and max
0x4000_0000   64 KiB of SPRAM, iCEBreaker only
```

The iCEBreaker's SPRAM:

```
0x0000  16,384   the image it serves as id 200
0x4000  16,384   the image it last decoded, served as id 201 and read by the edge stage
0x8000   4,096   square root table, 2,048 entries of 16 bits
0x9000   2,048   hue table
0x9800     512   value table
0xA000     512   H then V bytes of the tile last asked for, served as id 202 and 203
```

SPRAM cannot be initialised from the bitstream, so the relay writes the three tables once after power up.

Pixel `(x, y)` of an image is byte `128 * y + x`, and pixel `(i, j)` of tile `n` is byte `128 * (16 * floor(n / 8) + j) + 16 * (n mod 8) + i`. The Cu keeps its image in SPI flash, where tile `n` is the 256 bytes at `0x100100 + 256 * n`, after the magic `T16IMG01` at `0x100000`.

The HDMI frame is 640 by 480. Screen pixel `(sx, sy)` shows framebuffer pixel:

```
decoded image   48 <= sx < 304,  112 <= sy < 368     (floor((sx - 48) / 2),  floor((sy - 112) / 2))
edge image     336 <= sx < 592,  112 <= sy < 368     (floor((sx - 336) / 2), floor((sy - 112) / 2))
gray output  = min(15, floor((pixel + bayer4x4[sy mod 4][sx mod 4]) / 16)),  bayer values 0 to 15
```

## Lossless transfers and cross check

`host/stage9_all.sh` runs every transfer at level 0 for each of the three sample images, with the image written to the Cu's flash first.

| Step | Transfer | Result for all three images |
| --- | --- | --- |
| A | the iCEBreaker fetches the image from the Cu's flash and runs the edge stage | 64 of 64 tiles, bit exact. Edge checksum, strongest edge and gain equal to the model |
| B | the Cu fetches back the image the iCEBreaker holds as decoded | 64 of 64 tiles, bit exact against the original |
| C | the Cu fetches the H plane and the V plane from the iCEBreaker | 64 of 64 tiles each, bit exact against the model |
| D | the Cu fetches the image from the iCEBreaker's store | 64 of 64 tiles, bit exact |

That is 15 transfers and 960 tiles with no retransmission and no CRC mismatch. An image takes 2.3 to 2.7 seconds.

| Image | Bits per pixel, lossless | Strongest edge | Gain | Edge checksum |
| --- | --- | --- | --- | --- |
| camera | 5.27 | 973 | 2151 | c3e26efd |
| chelsea | 5.99 | 493 | 4246 | 96c6437d |
| brick | 5.95 | 423 | 4948 | 003f1dba |

`host/crosscheck.sh` then checks the saved images with tools that share no code with the relay. `cmp` and `shasum` find every received image identical to its original, and both planes identical to the model. ffmpeg reports an infinite PSNR and an SSIM of 1.000000 for all fifteen. OpenCV, computing Sobel, the arctangent and the sigmoid in floating point, agrees with the board's hue within 0.97 hue units on every edge pixel (0.29 on average, and the same rounded value on 83 to 85 percent of them) and with its value within 3.3 levels of 255.

## Building and running

The flow uses yosys, nextpnr-ice40, icestorm, openFPGALoader, Verilator, Icarus Verilog, a RISC-V GCC and Python with numpy and pyserial.

```sh
make -f Makefile.fw          # firmware image for both boards
python3 host/run_native.py   # two native nodes through the relay
python3 sim/run_sim.py       # both SoCs in Verilator with the real firmware
./build_bits.sh              # both bitstreams
./flash.sh                   # program and verify both boards
python3 host/stage7.py       # sweeps and long run on the boards
python3 host/capture_media.py && python3 host/capture_loop.py   # sessions replayed by the animations
host/stage9_all.sh           # lossless transfers and the edge stage on the boards, then the cross check
```

The test images in `images/` are CC0 samples from scikit-image, listed with their sources in `images/SOURCES.md`. The Cu's image is written to its flash at 1 MB with `host/make_flash_img.py` and openFPGALoader. Board serial numbers and tty paths are set in `flash.sh` and `host/boards.py`.

## Layout

| Path | Contents |
| --- | --- |
| `fw/` | firmware shared by both boards and the native build |
| `rtl/`, `boards/` | shared SoC and the two board top levels |
| `host/` | relay, link emulator and experiment scripts |
| `sim/` | system testbench and video testbench |
| `images/` | the three test images and their sources |
| `logs/` | measured results as JSON lines |
| `docs/` | script that renders the images above, and the images |

## Next steps

The controller should carry its fitted time model from one image to the next so that it reaches the lossless level quickly on an easy link. The Haar transform should move into logic on both boards, which have spare cells and where the CPUs are the bottleneck. The Alchitry Io board on the Cu is not used yet and could show live status.

## Third party

`rtl/picorv32.v` is PicoRV32 by Claire Xenia Wolf, under the ISC license in `rtl/PICORV32_COPYING`.
