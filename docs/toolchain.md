# Run the Rattle proofs and tests

From the repository root on **x86-64 Linux with AVX2**, run the same clean build as CI.

```bash
bash scripts/verify-smoke.sh
```

Use Bash, GNU coreutils, grep, sed, curl with CA certificates, GNU tar and zstd.
On Ubuntu 24.04, install any missing tools with
`sudo apt-get install bash coreutils grep sed curl ca-certificates tar zstd`.
Allow at least 4 GiB of temporary disk space on a filesystem that permits execution.
Set `TMPDIR` to a larger directory if needed. The script uses two compiler threads.
CI uses the standard Ubuntu 24.04 runner.

The first command downloads about 429 MiB on **every** invocation. For offline
reruns, save the [release archive](https://github.com/kixel-ai/rattle2/releases/download/stdlib-3237c149/stdlib.tar.zst)
once, then run the command below. Both paths check the same hashes.

```bash
RATTLE_ARCHIVE="$HOME/Downloads/stdlib.tar.zst" bash scripts/verify-smoke.sh
```

## What passes

[The example](../smoke/main.rt) adds the widths of the size and type fields
at the beginning of an MP4 box. Its AnTT postcondition requires the returned
value to equal eight. [The proof file](../smoke/proofs/Lib.antt) selects the
automatic tactic for the return value and arithmetic overflow obligations.
This example tests the toolchain only. It reads no media.

Each run creates a private temporary directory. `rattle theorem` must produce
a fresh theorem. Then `rattle verdict` must link it with the standard library
theorems, check the program and emit a nonempty executable. The script leaves the smoke
executable unrun and removes the temporary directory on exit.

The negative control changes only the smoke postcondition to nine in a temporary copy.
Success requires a **failed** proof with the expected return-value diagnostic
and no theorem. A missing contract, a compiler crash or a successful proof
of the mutant fails the check.

The script then proves and builds the [reader tests](../tests/reader/main.rt)
with the same checks, using the [byte reader](../src/reader.rt) directly.
It runs the resulting test executable and requires a successful exit.
Keep symlinks intact when checking out the repository on Linux.

To test the failure paths yourself in a disposable checkout, replace
`result ≡ 8` with `result ≡ 9` in `smoke/main.rt` and rerun the clean build.
The positive step should exit nonzero with `goal returns`. The script also
rejects all flags, including `--unproved`, with status 64. Replacing the
theorem step with a trial that emits no theorem fails the artifact check.
The [workflow](../.github/workflows/verify.yml) runs the script directly
on pull requests with read-only repository access and no supplied secrets.

## Pinned dependencies and trust

The compiler revision is [anthropics/rattle at 3237c1496bb7566637d2bacf51c67d8c984d4e56](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56).
The [verification script](../scripts/verify-smoke.sh) pins the entire third-party
[kixel-ai/rattle2 toolchain bundle](https://github.com/kixel-ai/rattle2/releases/tag/stdlib-3237c149)
by SHA-256 before extraction and checks the compiler separately before execution.
The bundle supplies the prebuilt compiler, checked logic, library interfaces,
contracts and theorems. No Rust or Bazel installation is needed for this check.

The pins detect changed downloads. We trust the original bundle and its cached
proof inputs. CI does not bootstrap the compiler or regenerate the library proofs.
The runner image and host utilities receive distribution updates. For a toolchain
upgrade, review the [upstream build instructions](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#building-from-source)
and [trust assumptions](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md),
compare the compiler digest with an independent build, update the revision and
both hashes together, and repeat the positive and negative checks.
