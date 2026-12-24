#!/usr/bin/env bash
set -euo pipefail

source scripts/toolchain.sh
cp -R src "$work/source"
cp benchmarks/reads.rt "$work/source/main.rt"
verify counter "$work/source"
install -Dm755 "$work/counter" build/count-reads
cc -O2 -Wall -Wextra benchmarks/measure.c -o build/measure
