# Sourced by the build and verification scripts from the repository root.
# Both commands use the same private workspace, pins and proof checks.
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
    local step=$1 target=$2 prefix='' name
    shift 2
    if [[ $step == verdict ]]; then prefix=linux_; fi
    local hashes="$sdk/${prefix}logic.hashes"
    local logic=(--checked-logic "$sdk/checked_${prefix}logic" --logic-hashes "$hashes")
    while read -r name _; do
        logic+=(--logic "$name=$sdk/logic/$name/src")
    done < "$hashes"
    "$sdk/rattle" "$step" --crate-name "$target" --threads 2 \
        --library-crates core,os,access,heap,global,alloc,std "${logic[@]}" "$@"
}

contracts=()
theorems=()
for crate in core os access heap global alloc std; do
    contracts+=(--contracts "$sdk/crates/$crate.contracts")
    theorems+=("$sdk/crates/$crate.theorem")
done

prove() {
    local target=$1 root=$2 source=$3 output=$4 file
    local inputs=()
    for file in "$root"/proofs/*.antt; do
        # The shared SIMD proof imports goals generated under the current crate name.
        if [[ $target == rattleav && ${file##*/} == Lib.antt ]]; then
            sed 's/Rattle\.scale\.crate\.needs/Rattle.rattleav.crate.needs/' "$file" > "$work/Lib.antt"
            file="$work/Lib.antt"
        fi
        inputs+=(--antt "${file##*/}=$file")
    done
    for file in "$root"/specs/*.antt; do
        if [[ -f $file ]]; then inputs+=(--spec "${file##*/}=$file"); fi
    done
    rattle theorem "$target" --output "$output" \
        --interface "$sdk/crates/core.rti" --interface "$sdk/crates/std.rti" \
        "${contracts[@]}" "${inputs[@]}" "$source"
}

verify() {
    local target=$1 root=$2
    prove "$target" "$root" "$root/main.rt" "$work/$target.theorem"
    test -s "$work/$target.theorem"
    rattle verdict "$target" --output "$work/$target" "${theorems[@]}" "$work/$target.theorem"
    test -s "$work/$target"
    test -x "$work/$target"
    echo "Verified and built $target."
}

install_tools() {
    install -Dm755 "$work/rattleprobe" build/rattleprobe
    install -Dm755 "$work/rattleav" build/rattleav
    echo 'Ready: build/rattleprobe and build/rattleav'
}
