#!/bin/sh
# Build and run the short waveform demo, producing wave.vcd.
# Usage:  cd verif && sh run_wave.sh
#
# Note: rtl/ROM.sv is deliberately excluded -- ROM_demo.sv provides its own
# ROME module holding the demo program, and two definitions would collide.
set -e
# First Python that runs. On Windows, "python" can be a Microsoft Store shortcut that only prints a message.
PY=
for c in python3 python py; do "$c" -c "" >/dev/null 2>&1 && { PY=$c; break; }; done
[ -n "$PY" ] || { echo "Python 3 not found"; exit 1; }

"$PY" gen_demo.py

rm -f demo.vvp
iverilog -g2012 -o demo.vvp \
    ROM_demo.sv tb_wave.sv \
    $(ls ../rtl/*.sv | grep -v '/ROM.sv') \
    2>&1 | grep -v "sorry:" || true

test -f demo.vvp || { echo "COMPILE FAILED"; exit 1; }

vvp demo.vvp
echo
echo "wave.vcd written -- open it in GTKWave, Surfer or VaporView"
