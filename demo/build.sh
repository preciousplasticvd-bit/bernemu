#!/bin/sh
# Reconstruit la ROM de démonstration (nécessite cc65).
set -e
cd "$(dirname "$0")"
python3 chr.py demo.chr
ca65 demo.s -o demo.o
ld65 -C demo.cfg demo.o -o ../bernemu/data/bernemu-demo.nes
rm -f demo.o demo.chr
