# Run the Rattle proofs and tests

Run these commands from the repository root on **x86-64 Linux with AVX2**.
To prove and link only the two CLIs, run `bash scripts/build.sh`. To include
the test programs and negative proof check, run the full suite below.
Both commands install `build/rattleprobe` and `build/rattleav` on success.

```bash
bash scripts/verify-smoke.sh
```

Use Bash, GNU coreutils, grep, sed, curl with CA certificates, GNU tar, zstd and Python 3.
On Ubuntu 24.04, install any missing tools with
`sudo apt-get install bash coreutils grep sed curl ca-certificates tar zstd python3`.
Allow 4 GiB of temporary disk space for the CLI build or 7 GiB for the
full suite, which keeps per-target proof caches until it exits. Use a
filesystem that permits execution and supports sparse files larger than
5 GiB. The copy tests need a filesystem that allows linking anonymous
Linux `O_TMPFILE` files into a directory. The HLS tests use
`renameat2` with `RENAME_NOREPLACE`.
Set `TMPDIR` to a larger directory if needed. The script uses two compiler threads.
CI uses the standard Ubuntu 24.04 runner.

Each build downloads about 429 MiB on **every** invocation. For offline
reruns, save the [release archive](https://github.com/kixel-ai/rattle2/releases/download/stdlib-3237c149/stdlib.tar.zst)
once, then run the command below. Both paths check the same hashes.

```bash
RATTLE_ARCHIVE="$HOME/Downloads/stdlib.tar.zst" bash scripts/verify-smoke.sh
```

## What passes

The [parser proof map](proof-coverage.md) lists the contracts checked by
this command, the tests for each module and the assumptions about file I/O.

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

The script also verifies the [box walker](../src/boxes.rt) and runs its
[test executable](../tests/boxes/main.rt) on [synthetic files](../tests/boxes/check.py).
One case seeks past a sparse 5 GiB media payload and expects exactly 32 bytes
from completed reads (16 for `mdat`, 8 for `moov`, 8 for `trak`). Python creates
the sparse file in the temporary directory and removes it after the run.

The [movie tests](../tests/movie/check.py) read metadata and check track
order and isolation. See the [movie reader](movie.md) for the API and limits.

Each directory under `tests/` is a separate crate with `main.rt` and
`proofs/Lib.antt`. The script verifies every crate, then runs the reader
unit tests directly or passes the linked executable to the suite's `check.py`.
The default checks require no FFmpeg installation or generated fixtures.
CI also runs the file-based comparisons. To reproduce that workflow, install
[the reference tools](../fixtures/README.md), then run the following commands.

```sh
python3 -B fixtures/test_compare.py
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
python3 -B fixtures/compare.py build/rattleprobe
```

The [index suite](index.md) compares each sample position and size with
ffprobe. Its temporary 64-bit offset case needs sparse file support.
The [packet suite](packets.md) also generates short movies with reordered
frames, variable frame durations, AAC priming and negative composition
offsets. It compares all timing fields with the associated byte ranges.

The [writer suite](writer.md) checks output tables and payload addresses for
both chunk offset widths and uses ffprobe when fixtures are supplied.

The script then verifies and links [rattleprobe](../src/main.rt).
[CLI tests](../tests/cli.py) invoke this executable with an empty `PATH`.
They cover argument parsing, JSON escaping, unknown durations, exact
selector output, non-seekable input and errors in later tracks.
The [WebM tests](../tests/test_webm.py) exercise EBML bounds and track
metadata. With fixtures enabled, they also require FFmpeg with libvpx-vp9
and libopus to generate WebM files for comparison with ffprobe.

Finally, the script verifies and links [rattleav](../copy/main.rt).
The [copy tests](../tests/stream_copy.py) cover unsupported options and tracks,
existing destinations, concurrent publication, forced write failure and
interruption during a copy. See [stream copy](copy.md) for the Linux file
operations and their limits. With fixtures enabled, the [trim](../tests/test_trim.py),
[join](../tests/test_join.py) and [HLS](../tests/test_hls.py) tests compare
packets and decoded output with ffprobe and FFmpeg. The [FLAC tests](../tests/test_flac.py)
use the same executable to write WAV files and check rejection of unsupported
or incomplete input. With fixtures enabled, FFmpeg supplies an independent
decoder and additional encoded cases.

The [raw video tests](../tests/test_decode.py) check stream selection, frame
sizes, timestamps and safe failure on a late bad picture or output error.
With fixtures enabled they also check multiple video streams, variable
frame durations and per-plane hashes through 1080p against ffprobe and
FFmpeg. See [decoding and measurements](decode.md) for a standalone run.

The [AAC spectral tests](spectral.md) check every Huffman book. The
[synthesis tests](synthesis.md) measure PCM agreement with a pinned decoder.
With fixtures enabled, FFmpeg supplies additional mono and stereo streams
and independent decodes for [WAV extraction](extract.md). The comparison
uses known PCM lengths so the expected count is independent of edit rounding.

The [synchronized extraction tests](sync.md) use the same directory
publication support as HLS. Clock arithmetic and synthetic MP4 tests run
offline. With fixtures enabled, the suite generates flashes and impulses
at 30000/1001 and 24000/1001 fps and checks their decoded positions.

The [intra encoder](encoder.md), [quantized IDRs](residual.md) and
[timed sequences](timed.md) run their reference checks in the suite.
Enabling fixtures adds FFmpeg comparisons with encoder reconstructions.
The optional [intra measurements](encoder.md#measurements) also need a
C compiler for the small process launcher. Only the photo benchmarks
require the scikit-learn images. See the [crop sources and versions](encoder.md#directional-measurements).

## Using the box walker

Open a stable, seekable file and pass it to `Walker::new`. Call `movie()` for
the single movie payload or `root()` for the whole file. Starting at
`parent.start`, call `next(parent, at)` while `at < parent.end`. Set `at`
to the returned `header.body.end` even for unknown boxes. Descend into known
containers by repeating the walk on `header.body`. Offsets are absolute
`u64` values. The byte reader uses local indices in a bounded buffer.

A size of zero consumes the rest of the file at top level only. Depth starts
at zero for the file and is limited to 16 for boxes. The walker validates
the immediate header and range. Callers decide which bodies to interpret.

The `next` postconditions prove that each accepted child lies inside the given
parent, ends strictly after the supplied cursor and increases depth by one.
The read counter increases by at most 16 per call. Tests check actual reported
counts and movie placement. The proof does not establish filesystem behavior,
wire-format conformance or which tracks a movie contains.

When testing memory limits, account for the
[256 MiB of virtual address space reserved for generic tables](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/REFERENCE.md#L446).
This reservation differs from resident memory. A total address-space limit
of 256 MiB or less can cause even the smoke executable to fail at startup
with `SIGSEGV`. In a separate manual check, the walker under a 512 MiB limit
(`ulimit -v 524288` in Bash) read 32 header bytes for a sparse 16 GiB `mdat`
followed by a size-zero `moov` containing an empty `free` box.

## Failure checks

To test the failure paths yourself in a disposable checkout, replace
`result ≡ 8` with `result ≡ 9` in `smoke/main.rt` and rerun the clean build.
The positive step should exit nonzero with `goal returns`. The script also
rejects all flags, including `--unproved`, with status 64. Replacing the
theorem step with a trial that emits no theorem fails the artifact check.
The [workflow](../.github/workflows/verify.yml) runs the script directly
on pull requests with read-only repository access and no supplied secrets.

## Pinned dependencies and trust

The compiler revision is [anthropics/rattle at 3237c1496bb7566637d2bacf51c67d8c984d4e56](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56).
The [shared build script](../scripts/toolchain.sh) pins the entire third-party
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
