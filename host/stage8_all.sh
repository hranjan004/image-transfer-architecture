#!/bin/sh
# Writes each sample photo to the Cu flash in turn and runs stage8 on it. Ends with photo2, the default.
cd "$(dirname "$0")/.."; export PATH=/opt/homebrew/bin:$PATH
: > logs/stage8_results.jsonl
for p in photo1 photo3 photo2; do
  python3 host/make_flash_img.py images/$p.gray build/$p.flash > /dev/null
  BD=$(openFPGALoader --scan-usb 2>&1 | awk '/FTA4W6HP/ {print $1 ":" $2}')
  openFPGALoader -b ice40_generic --busdev-num "$BD" -f --verify -o 0x100000 build/$p.flash > logs/flash_img.log 2>&1
  grep -q "SST26VF032B" logs/flash_img.log || { echo "Cu flash not detected"; exit 1; }
  iceprog -d s:0x0403:0x6010:FTA4W6HP -t > /dev/null 2>&1; sleep 2
  (cd host && python3 stage8.py $p)
done
