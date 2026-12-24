# rattleprobe v0.1 source preview

The first preview answers three questions about a local MP4. Which tracks does it contain? What dimensions or audio properties does each track declare? How long does each track run on its own clock? Try the [two-track example](../README.md#try-it) to see how a 90 kHz video clock and a 48 kHz audio clock both represent one second.

## Reproduce the check

Use a fresh Linux checkout with symlinks preserved. Start with the [build prerequisites](toolchain.md) and [reference package](../fixtures/README.md#reference-build). The following commands generate the test media locally, rerun the parser checks on those files and compare the resulting CLI against live ffprobe.

```sh
python3 -B fixtures/generate.py
python3 -B fixtures/test_generate.py
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
python3 -B fixtures/test_compare.py
python3 -B fixtures/compare.py build/rattleprobe
build/rattleprobe -v error -show_format -show_streams -of json fixtures/generated/pair-front.mp4
```

The generator self-tests require the pinned Debian package. For a different FFmpeg version, use the [CI sequence](../.github/workflows/verify.yml) with `generate.py --local`. It still requires the same reference values.

## Verification record

The tested implementation is [384262b](https://github.com/Dygitz/RattleAV/commit/384262b06ef8eae4c0d6d17300e2b52edc566161). The preview adds documentation and the project license. The [clean Ubuntu 24.04.5 CI run](https://github.com/Dygitz/RattleAV/actions/runs/51680142473) tested the same tree at the temporary merge commit `faa3dad4ddd8b8b2ad0b42aff394ce8891a4ef72` with FFmpeg and ffprobe 6.1.1-3ubuntu5. The reference values matched the Debian snapshots.

The local clean build used Debian 13.7 on x86-64 Linux 6.18.64 with AVX2, Python 3.12.16, FFmpeg and ffprobe 7.1.6-0+deb13u1, and the [pinned Rattle compiler and standard library](toolchain.md#pinned-dependencies-and-trust). The offline build used the same SHA-256-checked archive as CI. The compiler and standard library proofs are trusted inputs.

- The theorem and verdict steps succeeded. The negative control rejected a deliberately false postcondition.
- The byte reader tests and 281 synthetic cases passed across boxes, movie headers, sample descriptions, AVC, AAC and timing. Seven CLI tests ran with an empty tool search path.
- Eight comparator tests checked diagnostics and exact equality. Seven supported files and two negative cases passed all three selector combinations, 27 CLI runs in total.
- The [benchmark report](../benchmarks/README.md) includes raw samples, file hashes, startup controls and reproduction commands. It measures one machine with warm files.

## Limits to keep in mind

The [compatibility contract](rattleprobe-v0.1.md) covers ordinary MP4 with one supported sample description per track, local media and limited edit lists. Encrypted media, fragments, subtitles and external media references are outside the preview. An unsupported track rejects the file even when only format output was requested.

The reader skips payloads. It does not decode frames, verify packet tables or certify playback. The declared movie duration can differ from ffprobe’s estimate, particularly on [short AAC files](../fixtures/README.md#when-movie-and-stream-durations-differ). Use a stable file. Track metadata and JSON can grow with the number of tracks. The [proof map](proof-coverage.md) describes the bounds and arithmetic checked by the verifier and the remaining I/O, resource and compiler assumptions.

## Distribution and notices

The preview consists of RattleAV source, tests, proof scripts, build scripts, documentation, expected metadata and benchmark observations. The [MIT license](../LICENSE) covers the project's original work. Keep the copyright and license notice with copies. The release review found no vendored media implementation or third-party proof library in the source tree. The test symlinks point to files inside the project.

- **Build tools.** The build downloads the compiler and prebuilt standard library from the [rattle2 toolchain release](https://github.com/kixel-ai/rattle2/releases/tag/stdlib-3237c149). See upstream Rattle's [license](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/LICENSE) and [notices](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/NOTICE). The bundle stays external. The MP4 parser and proofs were developed independently of the rattle2 media crates reviewed in the [reuse audit](reuse.md).
- **Reference tools.** FFmpeg and ffprobe run as separate test programs. The generator creates original synthetic black frames, test patterns and silence locally. The source preview contains no FFmpeg executable, library, encoded media or external recordings.
- **Release contents.** Keep the compiler bundle, generated theorems, object files, caches, benchmark executables and linked rattleprobe binary out of the source preview. A future binary release requires a separate review of the linked runtime, its dependencies and applicable notices.
