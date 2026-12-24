#!/bin/sh
# Build the directed test, run it, compare registers against expectations.
# Usage:  cd verif && sh run.sh         (PAD=4 sh run.sh for nop-padded)
set -e
# First Python that runs. On Windows, "python" can be a Microsoft Store shortcut that only prints a message.
PY=
for c in python3 python py; do "$c" -c "" >/dev/null 2>&1 && { PY=$c; break; }; done
[ -n "$PY" ] || { echo "Python 3 not found"; exit 1; }

"$PY" gen_test.py

rm -f check.vvp                      # never silently run a stale binary
# Every module in rtl/ except ROM.sv: ROM_test.sv provides its own ROME.
iverilog -g2012 -o check.vvp \
    ROM_test.sv tb_check.sv \
    $(ls ../rtl/*.sv | grep -v '/ROM.sv') \
    2>&1 | grep -v "sorry:" || true

test -f check.vvp || { echo "COMPILE FAILED"; exit 1; }

vvp check.vvp > result.txt

mkdir -p ../results
"$PY" check.py | tee "../results/pass_fail_pad${PAD:-0}.txt"
