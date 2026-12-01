#!/bin/sh
# Builds both bitstreams from the shared RTL and the single firmware image.
set -eu
cd "$(dirname "$0")"
export PATH=/opt/homebrew/bin:$PATH
make -f Makefile.fw >/dev/null
yosys -q -l build/cu_synth.log -p 'read_verilog rtl/picorv32.v rtl/soc_core.v rtl/edge_hsv.v boards/cu/top_cu.v; synth_ice40 -top top_cu -json build/cu.json'
nextpnr-ice40 --hx8k --package cb132 --json build/cu.json --pcf boards/cu/cu.pcf --asc build/cu.asc --freq 25 --seed 1 --report build/cu_timing.json > build/cu_pnr.log 2>&1
icepack build/cu.asc build/cu.bin
yosys -q -l build/ice_synth.log -p 'read_verilog rtl/picorv32.v rtl/soc_core.v rtl/edge_hsv.v boards/icebreaker/video.v boards/icebreaker/top_ice.v; synth_ice40 -dsp -top top_ice -json build/ice.json'
nextpnr-ice40 --up5k --package sg48 --json build/ice.json --pcf boards/icebreaker/icebreaker.pcf --asc build/ice.asc --freq 12 --seed 1 --report build/ice_timing.json > build/ice_pnr.log 2>&1
icepack build/ice.asc build/ice.bin
for b in cu ice; do echo "== $b"; grep -E "ICESTORM_LC|ICESTORM_RAM|ICESTORM_SPRAM|ICESTORM_PLL|SB_GB:|ICESTORM_DSP" build/${b}_pnr.log | tail -6; grep -E "Max frequency for clock" build/${b}_pnr.log | tail -3; done
shasum -a 256 build/cu.bin build/ice.bin build/fw.bin
