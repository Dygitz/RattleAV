#!/usr/bin/env bash
set -euo pipefail

if (( $# != 0 )); then
    echo 'Usage: bash scripts/build.sh (no flags accepted)' >&2
    exit 64
fi

source scripts/toolchain.sh
verify rattleprobe src
verify rattleav copy
install_tools
