#!/usr/bin/env bash
set -euo pipefail

source scripts/toolchain.sh
verify scale tests/scale
python3 -B tests/scale/check.py "$work/scale"
install -Dm755 "$work/scale" build/scale
