#!/bin/sh
# Cross check of the images saved by stage9 with tools that share no code with the relay:
# cmp and shasum for identity, ffmpeg for PSNR and SSIM, OpenCV for the hue and value formulas.
cd "$(dirname "$0")/.."; export PATH=/opt/homebrew/bin:$PATH
X=build/xfer; fail=0
ff() { ffmpeg -hide_banner -f rawvideo -pix_fmt gray -s 128x128 -i "$1" -f rawvideo -pix_fmt gray -s 128x128 -i "$2" -lavfi "$3" -f null - 2>&1 | grep -oE "average:[a-z0-9.]+|All:[0-9.]+" | head -1; }
for p in photo1 photo2 photo3; do
  echo "== $p  original sha256 $(shasum -a 256 images/$p.gray | cut -c1-16)"
  for pair in "A_ice_decoded:images/$p.gray" "B_roundtrip:images/$p.gray" "D_cu_decoded:images/$p.gray" "C_board_H:$X/${p}_model_H.gray" "C_board_V:$X/${p}_model_V.gray"; do
    f=$X/${p}_${pair%%:*}.gray; ref=${pair#*:}
    if cmp -s "$f" "$ref"; then same="cmp identical"; else same="cmp DIFFERENT"; fail=1; fi
    printf "  %-14s sha256 %s  %s  ffmpeg psnr %s ssim %s\n" "${pair%%:*}" "$(shasum -a 256 "$f" | cut -c1-16)" "$same" "$(ff "$f" "$ref" psnr)" "$(ff "$f" "$ref" ssim)"
  done
done
python3 host/crosscheck_cv.py || fail=1
[ $fail = 0 ] && echo "cross check passed" || echo "cross check FAILED"
exit $fail
