#!/bin/sh
# Build the directed test, run it, compare registers against expectations.
# Usage:  cd verif && sh run.sh         (PAD=4 sh run.sh for nop-padded)
set -e

python gen_test.py

rm -f check.vvp                      # never silently run a stale binary
# Every module in rtl/ except ROM.sv: ROM_test.sv provides its own ROME.
iverilog -g2012 -o check.vvp \
    ROM_test.sv tb_check.sv \
    $(ls ../rtl/*.sv | grep -v '/ROM.sv') \
    2>&1 | grep -v "sorry:" || true

test -f check.vvp || { echo "COMPILE FAILED"; exit 1; }

vvp check.vvp > result.txt

mkdir -p ../results
python check.py | tee "../results/pass_fail_pad${PAD:-0}.txt"
