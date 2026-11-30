#!/bin/sh
# Programs both boards and verifies them. Cu V2 by openFPGALoader (selected by USB bus and device number
# looked up from its serial, because --ftdi-serial alone picked the wrong board), iCEBreaker by iceprog.
cd "$(dirname "$0")"; export PATH=/opt/homebrew/bin:$PATH
BD=$(openFPGALoader --scan-usb 2>&1 | awk '/FTA4W6HP/ {print $1 ":" $2}')
[ -n "$BD" ] || { echo "Cu V2 not found"; exit 1; }
openFPGALoader -b ice40_generic --busdev-num "$BD" -f --verify build/cu.bin > logs/flash_cu.log 2>&1; rc=$?
if grep -q "SST26VF032B" logs/flash_cu.log; then echo "Cu V2: flash SST26VF032B on $BD, openFPGALoader exit $rc"; else echo "Cu V2: WRONG DEVICE OR NO FLASH DETECTED"; fi
iceprog -d s:0x0403:0x6010:FTA4W6HP -t > /dev/null 2>&1
for try in 1 2 3; do
  iceprog -d s:0x0403:0x6010:ib0K3xH8 build/ice.bin > logs/flash_ice.log 2>&1 && break
  echo "iCEBreaker attempt $try failed verification, retrying"
done
tr '\r' '\n' < logs/flash_ice.log | grep -E "VERIFY OK|ABORT" | sed 's/^/iCEBreaker: /'
