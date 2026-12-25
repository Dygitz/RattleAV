#!/usr/bin/env bash
set -euo pipefail

source scripts/toolchain.sh
verify encoder tests/encoder
python3 -B tests/encoder/check.py "$work/encoder"
install -Dm755 "$work/encoder" build/encoder
cc -O2 -Wall -Wextra benchmarks/measure.c -o build/measure
