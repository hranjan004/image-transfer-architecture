#!/bin/sh
cd "$(dirname "$0")/host"
python3 stage3.py > ../logs/v2_stage3_console.txt 2>&1
python3 stage4.py > ../logs/v2_stage4_console.txt 2>&1
python3 stage5.py > ../logs/v2_stage5_console.txt 2>&1
echo finished > ../logs/v2_done
