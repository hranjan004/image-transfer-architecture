# Image Transfer Architecture

**Status: ongoing project.** The link, codec and both boards work end to end and every transferred tile is verified bit exact. The rate controller is still being tuned, and a hardware transform is planned.

Two different FPGA boards each run a small RISC-V computer. One asks the other for an image over HTTP, one 16 by 16 tile at a time, and chooses the quality of every tile so that the whole image arrives before a deadline. A relay on the host computer carries the bytes between the boards, can degrade the link on purpose, and checks every result independently.

![A transfer on a clean link](docs/media/transfer_clean.gif) ![A transfer with the link capped at 6,000 bytes per second](docs/media/transfer_6000.gif)

The animations replay real sessions recorded on the boards. The iCEBreaker is the client and fetches the photograph stored in the Cu's SPI flash. The strip under the picture shows the quality level the controller chose for each tile, from green (lossless) to red (coarsest). All images in this repository are pixel reconstructions from logged data and the reference codec. None is a camera photo.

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
| HSV edge stage | `rtl/edge_hsv.v` | Sobel, edge direction to hue and edge strength to brightness, on the iCEBreaker |
| UART, FIFO, CRC, timer, SPI | `rtl/soc_core.v` | hardware that moves and timestamps bytes |
| CPU | `rtl/picorv32.v` | PicoRV32, RV32IC, no multiplier |

| Resource | Alchitry Cu V2 | iCEBreaker |
| --- | --- | --- |
| Logic cells | 2,681 of 7,680 | 3,617 of 5,280 |
| Block RAM | 29 of 32 | 29 of 30 |
| SPRAM | none | 4 of 4 |
| Timing limit reported by nextpnr | 54 MHz | 16 MHz |
| Firmware | 8,884 bytes in a 12,288 byte RAM | same binary |

## The codec

![The five quality levels](docs/media/quality_ladder.png)

Each tile is transformed, quantised by right shifts and Rice coded. Level 0 is lossless. The encoder decodes its own output, so each response carries the exact squared error and the CRC-32 of the pixels the receiver will produce. A tile that will not compress falls back to raw pixels, which fixes the worst case at 257 bytes.

## The controller

Before each tile the client divides the time left by the tiles left, predicts how long a tile would take at each level from a running least squares fit of time against coded bytes, and picks the best level that fits. It keeps one slow tile of time in reserve, drops to the coarsest level early when the deadline is at risk, and never upgrades in the last eight tiles.

![PSNR against link cap](docs/media/psnr_vs_cap.png)

| Link cap | Direction | Adaptive | Fixed level 0 | Fixed level 2 | Fixed level 4 |
| --- | --- | --- | --- | --- | --- |
| none | Cu fetches | 64 tiles, 50.7 dB | 64, lossless | 64, 40.2 dB | 64, 25.2 dB |
| none | iCEBreaker fetches | 64, 38.2 dB | 64, lossless | 64, 38.7 dB | 64, 28.5 dB |
| 12,000 B/s | Cu fetches | 64, 30.1 dB | 64, lossless | 64, 40.2 dB | 64, 25.2 dB |
| 12,000 B/s | iCEBreaker fetches | 64, 35.7 dB | 64, lossless | 64, 38.7 dB | 64, 28.5 dB |
| 8,000 B/s | Cu fetches | 64, 29.1 dB | 64, lossless | 64, 40.2 dB | 64, 25.2 dB |
| 8,000 B/s | iCEBreaker fetches | 64, 33.9 dB | 59, 30.9 dB | 64, 38.7 dB | 64, 28.5 dB |
| 6,000 B/s | Cu fetches | 64, 27.9 dB | 58, 26.9 dB | 64, 40.2 dB | 64, 25.2 dB |
| 6,000 B/s | iCEBreaker fetches | 64, 31.3 dB | 51, 25.3 dB | 64, 38.7 dB | 64, 28.5 dB |
| 4,000 B/s | Cu fetches | 64, 25.9 dB | 46, 18.9 dB | 28, 14.3 dB | 64, 25.2 dB |
| 4,000 B/s | iCEBreaker fetches | 64, 28.9 dB | 39, 23.3 dB | 55, 28.8 dB | 64, 28.5 dB |

These are measurements on the two boards with a 4 second deadline. The Cu fetches the camera image from the iCEBreaker, and the iCEBreaker fetches the Chelsea image from the Cu. Each cell is tiles shown out of 64, then PSNR, with missing tiles scored as gray. The chart above shows the Cu fetching. The controller delivered the full image in every one of these runs, where fixed levels lose tiles on the tighter links. It does not yet match the best fixed level on easier links, which is the open tuning problem.

In a run of 60 images with the link changing every four images and the two boards swapping roles, all 3,840 tiles arrived before the deadline. Across the 115 sessions of this measurement set the boards decoded 7,255 tiles and every one matched the host reference. With 20% of frames dropped and a 6 second deadline, both directions still delivered every tile.

## Where the time goes

| Client | Server computing | Response on the wire | Client computing |
| --- | --- | --- | --- |
| Cu, served by the 12 MHz iCEBreaker | 23 to 31 ms | 0.3 to 5 ms | 10 to 14 ms |
| iCEBreaker, served by the 25 MHz Cu | 13 to 17 ms | 0.2 to 3 ms | 20 to 28 ms |

The processors are the bottleneck, not the link. A full image takes 2.1 to 2.8 seconds.

## HDMI output

![The iCEBreaker's HDMI frame](docs/media/hdmi_frame.png)

The iCEBreaker draws each tile into a 128 by 128 framebuffer as it decodes it. The video logic shows two windows at twice the size. The left one is the decoded image, with its eight bit samples dithered to the four bits per colour of the DVI Pmod. The right one is the edge image described next.

## HSV edge stage

![The edge stage on the three sample images](docs/media/hue_gallery.png)

When an image has arrived, a hardware block on the iCEBreaker runs a 3 by 3 Sobel filter over it and writes one colour pixel per position into a second framebuffer. The hue is the direction of the gradient, atan2(Gy, Gx). The value is the gradient magnitude passed through a sigmoid lookup table, which acts as a soft threshold. The saturation is always full. Flat areas therefore stay black and every edge takes a colour that tells which way it faces.

| Part | How it is built |
| --- | --- |
| Gradients | nine reads per pixel from the image copy in SPRAM, with the border pixels replicated |
| Hue | the octant is found from the signs and from which of the two gradients is larger, then seven comparisons of 8 times the smaller against multiples of the larger pick the angle. The result has 96 steps of 3.75 degrees |
| Value | 64 entry sigmoid table indexed by the sum of the two absolute gradients |
| Colour | HSV to 12 bit RGB by sector, with two register stages so the arithmetic stays off the critical path |

The approximation is within 4.71 degrees of the exact arctangent and 1.69 degrees on average. The block uses no multiplier blocks and no block RAM, and together with the second video window it adds about 730 logic cells and the fourth SPRAM for the colour framebuffer.

`host/edge_model.py` is a bit exact model of the logic. In simulation every colour pixel is compared with it. On the boards the logic keeps a checksum of the edge image, the firmware reports it, and the host compares it with the model run on the same decoded image. All 18 runs matched, three images at five fixed levels and the adaptive mode.

![The camera image and its edges at the five quality levels](docs/media/hue_levels.png)

The edge image is also a sensitive view of what compression costs. On the camera image the share of coloured pixels falls from 46 percent at the lossless level to 38 percent at the coarsest one, as the fine texture is quantised away and only the strong outlines remain.

![The HDMI frame for each image and level](docs/media/hue_stage.gif)

More transfers: [4,000 B/s cap](docs/media/transfer_4000.gif) and [10% frame loss](docs/media/transfer_loss10.gif).

## Building and running

The flow uses yosys, nextpnr-ice40, icestorm, openFPGALoader, Verilator, Icarus Verilog, a RISC-V GCC and Python with numpy and pyserial.

```sh
make -f Makefile.fw          # firmware image for both boards
python3 host/run_native.py   # two native nodes through the relay
python3 sim/run_sim.py       # both SoCs in Verilator with the real firmware
./build_bits.sh              # both bitstreams
./flash.sh                   # program and verify both boards
python3 host/stage7.py       # sweeps and long run on the boards
host/stage8_all.sh           # edge stage check on the boards with each sample image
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

The controller should carry its fitted time model from one image to the next so that it reaches the lossless level quickly on an easy link. The Haar transform should move into logic on both boards, which have spare cells and where the CPUs are the bottleneck. The edge stage could run on the Cu as well and return its result over the link. The Alchitry Io board on the Cu is not used yet and could show live status.

## Third party

`rtl/picorv32.v` is PicoRV32 by Claire Xenia Wolf, under the ISC license in `rtl/PICORV32_COPYING`.
