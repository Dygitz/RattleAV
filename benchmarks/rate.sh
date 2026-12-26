#!/usr/bin/env bash
set -euo pipefail

source scripts/toolchain.sh
verify timed tests/timed
cc -O2 -Wall -Wextra benchmarks/measure.c -o "$work/measure"
python3 -B benchmarks/rate.py "$work/timed" "$work/measure" > "$work/rate.csv"
install -Dm644 "$work/rate.csv" build/rate.csv
