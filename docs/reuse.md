# Reuse audit for rattleprobe

**Build the v0.1 MP4 reader independently.** The [first demo](../ROADMAP.md) needs an H.264 track and an AAC track in one local file, even when the movie header follows the media. The closest rattle2 initialization reader explicitly rejects a second track. Its fragment reader already expects track settings from the caller. Neither can answer the first question rattleprobe asks, “Which tracks are in this file?”

For a later experiment, start with `rbsp` and the SPS reader in `kodecs_h264` if the licensing questions below are resolved. Keep Rust comparison tools outside the runtime. No code, proofs, dependencies or media are imported by this audit. The RattleAV license remains open.

## Sources reviewed

These snapshots use the `syntax` and `mux` pins in [rattle2’s manifest](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/snek.toml). That project ports parts of a Media over QUIC stack, including [media packaging](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/quest/m11/moq-media-packaging/README.md). Its streaming goals explain the emphasis on moving samples between segments.

| Repository | Revision | Role |
| --- | --- | --- |
| [kixel-ai/rattle2](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/README.md) | `4929fee9e94361a2311d0d23afb55ffb1362d16d` | Rattle implementations, specifications and build instructions |
| [moq-dev/kodecs](https://github.com/moq-dev/kodecs/blob/17f1035e79815a7bc54e1acd9493c00362af6ce7/Cargo.toml) | `17f1035e79815a7bc54e1acd9493c00362af6ce7` | Rust H.264 syntax reference |
| [moq-dev/moq](https://github.com/moq-dev/moq/blob/ed17f7d78b3229b9f5ecf359b1d1b74a91225427/Cargo.toml) | `ed17f7d78b3229b9f5ecf359b1d1b74a91225427` | Rust mux and demux reference |

## What the Rattle contracts cover

Each name links to its dependency manifest. Cost counts distinct project crates to build and prove, including the candidate itself. Shared dependencies count once per row. The standard library and Rust test infrastructure are extra.

| Candidate | Direct dependencies | Cost | Relevant guarantee and limit |
| --- | --- | ---: | --- |
| [rbsp](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/rbsp/snek.toml) | None | 1 | [IsFirstCode](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/rbsp/specs/Lib.antt) characterizes the first start code or proves its absence. The [bit reader](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/rbsp/src/bits.rt) and [escape handling](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/rbsp/src/escape.rt) are useful for parameter sets. MP4’s `avcC` still needs its own length checks before handing over a NAL unit. |
| [kodecs_h264](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/kodecs_h264/snek.toml) | `rbsp` | 2 | [UnitWithin](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/kodecs_h264/specs/Lib.antt) constrains parsed units, including picture and cropping bounds. [SpsMetadata::parse](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/kodecs_h264/src/sps.rt#L312-L342) can return dimensions despite an error in the optional video usability information. Field accuracy and the policy for damaged metadata need separate checks. |
| [moq_mux_core](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/moq_mux_core/snek.toml) | `rangemap`, `rbsp`, `record` | 4 | [Fragment::read](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/moq_mux_core/src/fmp4.rt#L715-L741) guarantees nonempty, bounded, disjoint sample payloads on success and an inverse for a specified class of writer output. It takes a track and selects the [first track fragment](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/moq_mux_core/src/fmp4.rt#L412-L424). Revisit for [fragmented MP4](https://github.com/Dygitz/RattleAV/issues/27). |
| [mux_carry](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/mux_carry/snek.toml) | `moq_mux_core`, `mux_init`, `rangemap` | 6 | [Source::read](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/mux_carry/src/lib.rt#L258-L284) accepts a restricted single-track initialization segment. [Carries](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/mux_carry/specs/Lib.antt) relates selected input bytes to the retained track. The [track header reader](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/mux_carry/src/reading.rt#L226-L242) discards track ID and duration, both important for inspection. |

The remaining edges are [mux_init](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/mux_init/snek.toml) → `moq_mux_core` and `rangemap`. Both [rangemap](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/rangemap/snek.toml) and [record](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/record/snek.toml) are leaves. Consequently `mux_carry` pulls in `rbsp` indirectly, with no need for `kodecs_h264` or a network client.

[Upstream setup](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/README.md#proving-a-crate) reports a 450 MB toolchain and proven standard library download and about 4 GB on disk. The compiler pin is `3237c1496bb7566637d2bacf51c67d8c984d4e56`. Rattle proofs cover the intermediate representation (MIR). Translation through [mir2rs](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/generated/build.rs), Rust wrappers and the final executable need separate validation. Reprove any adapted code with RattleAV’s pinned toolchain.

## Rust alternatives

- **[kodecs-h264 0.6.1](https://github.com/moq-dev/kodecs/blob/17f1035e79815a7bc54e1acd9493c00362af6ce7/kodecs-h264/Cargo.toml)** is the smaller comparison tool for `rbsp` and `kodecs_h264`. Disable defaults to omit decode and encode. Its [lockfile](https://github.com/moq-dev/kodecs/blob/17f1035e79815a7bc54e1acd9493c00362af6ce7/Cargo.lock) gives one direct dependency, `thiserror 2.0.24`, then `thiserror-impl`, which uses `proc-macro2`, `quote` and `syn 3.0.10`, with `unicode-ident` further down the graph.
- **[moq-mux 0.22.4](https://github.com/moq-dev/moq/blob/ed17f7d78b3229b9f5ecf359b1d1b74a91225427/rs/moq-mux/Cargo.toml)** covers a wider [fragment export](https://github.com/moq-dev/moq/blob/ed17f7d78b3229b9f5ecf359b1d1b74a91225427/rs/moq-mux/src/container/fmp4/export.rs) path than the two Rattle mux candidates. Its empty default feature list still leaves 27 direct normal dependencies including `hang`, `moq-net` and `kio` with runtime support. The [lockfile](https://github.com/moq-dev/moq/blob/ed17f7d78b3229b9f5ecf359b1d1b74a91225427/Cargo.lock) includes `kodecs-h264 0.6.1` → `thiserror 2.0.21` and `mp4-atom 0.18.0` → `bytes`, `derive_more`, `num`, `pastey`, `serde`, `thiserror 1.0.69`, `tokio` and `tracing`. Skip this stack for v0.1.

Neither Rust package supplies a Rattle proof for the calls we would make. The Rust paths above highlight relevant costs. Workspace lockfiles include optional and test packages. To enumerate normal and build dependencies for a particular target, run each command in the corresponding pinned Rust checkout.

```sh
cargo tree --locked -p kodecs-h264 --no-default-features -e normal,build --target x86_64-unknown-linux-gnu
cargo tree --locked -p moq-mux -e normal,build --target x86_64-unknown-linux-gnu
```

This is a source review. No proofs or timings were run. To measure costs before adoption, run `just toolchain` once in rattle2, then `/usr/bin/time -v just prove <crate>` for each row with a fresh proof cache and again with a warm cache. For Rust, time `cargo build` with the same lock, package, target and feature flags as above, omitting `-e normal,build`. Record CPU, worker count, elapsed time and peak memory separately from downloads.

## Terms and attribution

The findings below apply only to the linked revisions. The rattle2 root materials reviewed showed no repository-wide grant. [Public visibility alone](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository) does not establish redistribution rights. Resolve scope with the authors before importing material.

| Material | Evidence and action |
| --- | --- |
| Rust source | Both Rust packages declare `MIT OR Apache-2.0`. The MIT notices credit Luke Curley in [kodecs, 2026](https://github.com/moq-dev/kodecs/blob/17f1035e79815a7bc54e1acd9493c00362af6ce7/LICENSE-MIT) and [moq, 2023](https://github.com/moq-dev/moq/blob/ed17f7d78b3229b9f5ecf359b1d1b74a91225427/LICENSE-MIT). For MIT, retain the full copyright and permission notice. For Apache, include the applicable [kodecs](https://github.com/moq-dev/kodecs/blob/17f1035e79815a7bc54e1acd9493c00362af6ce7/LICENSE-APACHE) or [moq](https://github.com/moq-dev/moq/blob/ed17f7d78b3229b9f5ecf359b1d1b74a91225427/LICENSE-APACHE) license, mark changes, retain applicable notices and reproduce relevant NOTICE content under section 4. Check each transitive package and file exception separately. |
| Rattle source | `rbsp` includes both a [2022 ChromiumOS Authors BSD-3-Clause notice](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/rbsp/LICENSE) and a [2026 Luke Curley MIT notice](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/rbsp/LICENSE-MIT). Preserve both pending a file-level mapping. BSD requires the notice, conditions and disclaimer in source and binary distribution materials and restricts endorsement. [kodecs_h264’s MIT notice](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/rattle/kodecs_h264/LICENSE-MIT) matches [upstream](https://github.com/moq-dev/kodecs/blob/17f1035e79815a7bc54e1acd9493c00362af6ce7/kodecs-h264/LICENSE-MIT). Confirm coverage of port-specific changes. No local grant was identified for `moq_mux_core`, `mux_carry`, `mux_init`, `rangemap` or `record` in the license files checked. |
| Specifications and proofs | The upstream Rust grants do not establish terms for separately authored AnTT specifications and proof scripts. Request explicit coverage and attribution instructions for each relevant crate, including dependencies. Otherwise write original contracts and proofs. |
| Generated files | Keep MIR, translated Rust, bindings and binaries out of the tree. Trace inputs, embedded runtime fragments and generator terms before redistribution. Carry through applicable notices for incorporated material. |
| Fixtures and expected results | The [initialization](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/parity/mux/inits/make.sh) and [stream](https://github.com/kixel-ai/rattle2/blob/4929fee9e94361a2311d0d23afb55ffb1362d16d/parity/mux/streams/make.sh) scripts document how examples were produced. Rights to scripts, media inputs, outputs and expected data need separate checks. Generate original synthetic cases for [issue 4](https://github.com/Dygitz/RattleAV/issues/4), recording commands, tool versions, provenance and hashes. |

## Independent implementation path

1. From ISO/IEC 14496-12, implement bounded reads, 32-bit and extended box sizes, and a progressing walk through every `trak`. Skip media payloads and allow `moov` on either side of `mdat`.
2. Use ISO/IEC 14496-15 and ITU-T H.264 for `avcC` lengths, escape removal and SPS cropping. Prove bounds and arithmetic separately from the policy for partial metadata. Keep track IDs and rational durations through the walk.
3. Compare the agreed fields with [ffprobe](https://github.com/Dygitz/RattleAV/issues/13) on both file layouts and test truncated lengths. For any future import, record the exact files, revision, applicable terms and notices, then rerun proofs and comparison tests before claiming coverage.
