#!/usr/bin/env bash
set -euo pipefail

source scripts/toolchain.sh
verify picture tests/picture
verify residual tests/residual
python3 -B tests/residual/check.py "$work/residual" --csv > "$work/residual.csv"
install -Dm644 "$work/residual.csv" build/residual.csv
diff -u benchmarks/residual.csv build/residual.csv
if [[ ${1:-} == --photos ]]; then
    python3 -B tests/residual/check.py "$work/residual" --csv --photos > "$work/photos.csv"
    install -Dm644 "$work/photos.csv" build/photos.csv
    diff -u benchmarks/photos.csv build/photos.csv
fi
