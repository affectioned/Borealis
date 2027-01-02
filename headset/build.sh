#!/bin/sh
# Builds heat.bin from heat.c. Needs zig (only for its clang): ZIG=path/to/zig sh headset/build.sh
set -e
cd "$(dirname "$0")"
ZIG=${ZIG:-zig}
"$ZIG" cc -target thumb-freestanding-eabihf -mcpu=cortex_m4+vfp4d16sp -Oz -ffreestanding -fno-sanitize=all -ffunction-sections -Wall -Wextra -c heat.c -o heat.o
"$ZIG" ld.lld -T heat.ld -e heatTick heat.o -o heat.elf
"$ZIG" objcopy -O binary heat.elf heat.bin
rm -f heat.o heat.elf
