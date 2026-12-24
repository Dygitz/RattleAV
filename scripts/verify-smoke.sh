#!/usr/bin/env bash
set -euo pipefail

if (( $# != 0 )); then
    echo 'Usage: bash scripts/verify-smoke.sh (no flags accepted)' >&2
    exit 64
fi
if [[ $(uname -sm) != "Linux x86_64" ]] || ! grep -qw avx2 /proc/cpuinfo; then
    echo 'Rattle requires x86-64 Linux with AVX2.' >&2
    exit 1
fi

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
sdk=$work/stdlib

# The archive pins the compiler, logic, interfaces, contracts and library theorems together.
if [[ -n ${RATTLE_ARCHIVE:-} ]]; then
    cp -- "$RATTLE_ARCHIVE" "$work/stdlib.tar.zst"
else
    curl --silent --show-error --fail --location --retry 3 --proto '=https' -o "$work/stdlib.tar.zst" \
        https://github.com/kixel-ai/rattle2/releases/download/stdlib-3237c149/stdlib.tar.zst
fi
(
    cd "$work"
    echo 'ed0eff63bc4401008137d0b09a4d79fef21ee8188d606429ac89f46112bdb6aa  stdlib.tar.zst' | sha256sum --check
    tar --zstd -xf stdlib.tar.zst
    echo 'f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0  stdlib/rattle' | sha256sum --check
)

# Each proof step needs logic libraries in the order in its manifest.
# The final verdict also models the Linux host.
rattle() {
    local step=$1 prefix='' name
    shift
    if [[ $step == verdict ]]; then prefix=linux_; fi
    local hashes="$sdk/${prefix}logic.hashes"
    local logic=(--checked-logic "$sdk/checked_${prefix}logic" --logic-hashes "$hashes")
    while read -r name _; do
        logic+=(--logic "$name=$sdk/logic/$name/src")
    done < "$hashes"
    "$sdk/rattle" "$step" --crate-name smoke --threads 2 \
        --library-crates core,os,access,heap,global,alloc,std "${logic[@]}" "$@"
}

contracts=()
theorems=()
for crate in core os access heap global alloc std; do
    contracts+=(--contracts "$sdk/crates/$crate.contracts")
    theorems+=("$sdk/crates/$crate.theorem")
done

prove() {
    rattle theorem --output "$2" \
        --interface "$sdk/crates/core.rti" --interface "$sdk/crates/std.rti" \
        "${contracts[@]}" --antt Lib.antt=smoke/proofs/Lib.antt "$1"
}

prove smoke/main.rt "$work/smoke.theorem"
test -s "$work/smoke.theorem"
rattle verdict --output "$work/smoke" "${theorems[@]}" "$work/smoke.theorem"
test -s "$work/smoke"
test -x "$work/smoke"
echo 'Verified the smoke program and built its executable.'

# Check that the same proof step rejects a false postcondition for the expected reason.
sed 's/result ≡ 8/result ≡ 9/' smoke/main.rt > "$work/broken.rt"
if prove "$work/broken.rt" "$work/broken.theorem" > "$work/negative.log" 2>&1; then
    echo 'The false postcondition passed verification.' >&2
    exit 1
fi
if [[ -e $work/broken.theorem ]] || ! grep -E 'goal returns, .*result ≡ 9' "$work/negative.log"; then
    cat "$work/negative.log" >&2
    echo 'Expected a rejected return value and no theorem.' >&2
    exit 1
fi
echo 'Confirmed that the verifier rejected the false postcondition.'
