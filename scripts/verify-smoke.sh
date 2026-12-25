#!/usr/bin/env bash
set -euo pipefail

if (( $# != 0 )); then
    echo 'Usage: bash scripts/verify-smoke.sh (no flags accepted)' >&2
    exit 64
fi

source scripts/toolchain.sh

verify smoke smoke

# Check that the same proof step rejects a false postcondition for the expected reason.
sed 's/result ≡ 8/result ≡ 9/' smoke/main.rt > "$work/broken.rt"
if prove smoke smoke "$work/broken.rt" "$work/broken.theorem" > "$work/negative.log" 2>&1; then
    echo 'The false postcondition passed verification.' >&2
    exit 1
fi
if [[ -e $work/broken.theorem ]] || ! grep -E 'goal returns, .*result ≡ 9' "$work/negative.log"; then
    cat "$work/negative.log" >&2
    echo 'Expected a rejected return value and no theorem.' >&2
    exit 1
fi
echo 'Confirmed that the verifier rejected the false postcondition.'

# Each suite links the production modules it exercises. A file-based
# suite supplies check.py to drive its executable with synthetic inputs.
for root in tests/*; do
    [[ -d $root ]] || continue
    target=${root##*/}
    verify "$target" "$root"
    if [[ $target == reader ]]; then
        "$work/$target"
        echo 'Byte reader tests passed.'
    else
        python3 -B "$root/check.py" "$work/$target" ${RATTLE_FIXTURES:+"$RATTLE_FIXTURES"}
    fi
done

verify rattleprobe src
python3 -B tests/cli.py "$work/rattleprobe"
python3 -B tests/test_webm.py "$work/rattleprobe" ${RATTLE_FIXTURES:+"$RATTLE_FIXTURES"}
verify rattleav copy
python3 -B tests/stream_copy.py "$work/rattleav" "$work/rattleprobe"
python3 -B tests/test_hls.py "$work/rattleav"
python3 -B tests/test_trim.py "$work/rattleav"
python3 -B tests/test_join.py "$work/rattleav"
python3 -B tests/test_decode.py "$work/rattleav"
python3 -B tests/test_filter.py "$work/rattleav"
python3 -B tests/test_extract.py "$work/rattleav"
python3 -B tests/test_sync.py "$work/rattleav"
python3 -B tests/test_flac.py "$work/rattleav" ${RATTLE_FIXTURES:+"$RATTLE_FIXTURES"}
if [[ -n ${RATTLE_FIXTURES:-} ]]; then
    python3 -B tests/test_roundtrip.py "$work/rattleav" "$RATTLE_FIXTURES"
fi
install_tools
