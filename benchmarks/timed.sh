#!/usr/bin/env bash
set -euo pipefail

source scripts/toolchain.sh
verify timed tests/timed
python3 -B benchmarks/sequences.py "$work/timed" > "$work/timed.csv"
install -Dm644 "$work/timed.csv" build/timed.csv
diff -u benchmarks/timed.csv build/timed.csv
