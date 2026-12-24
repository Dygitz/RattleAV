# Exact MP4 durations

After `movie::read`, use [`timing::movie(&movie)`](../src/timing.rt) once and
`timing::stream(&mut walker, movie.timescale, track)` for each borrowed track.
Each result has a `time_base()` string and an optional duration. For a known
stream duration, use `ticks` for `duration_ts` and `seconds()` for `duration`.
Seconds always have six fractional digits. Omit the corresponding fields when
the duration is absent. Keep the time base even then.

| Source | Time base | Tick count |
| --- | --- | --- |
| Movie | 1 / movie timescale M | `mvhd` duration |
| Unedited stream | 1 / media timescale N | `mdhd` duration |
| Edited stream | 1 / N | Media edit duration D in movie ticks, converted to N ticks per second |

The header reader maps all-ones durations to unknown at each header's declared
width. A zero is known. An edit can supply the duration even if `mdhd` is
unknown. The `tkhd` presentation length may include a delay and is never used
for stream duration.

## Edit lists

A track without `edts` uses the unedited rule. If present, `edts` must have a
single `elst` with version 0 or 1 and zero flags. Accept one media edit with
a nonnegative start, optionally preceded by one empty edit with start −1.
Both entries must have rate 1.0. The empty edit contributes no media ticks.
The start selects a position in the media and does not reduce D. Read the
segment duration as an unsigned integer at the declared width.

For example, with M = 1,000 and N = 44,100, a 250-tick empty edit followed by
a 5-tick media edit gives 220.5 media ticks, rounded to 221. Converting those
221 ticks to seconds gives `0.005011`. Converting the edit directly to seconds
would skip the first rounding step.

Map `InvalidEdit` (missing or duplicate boxes, bad lengths or flags) and
`ZeroScale` to malformed input. Map `UnsupportedEdit` (version, pattern or
rate) and `Overflow` to unsupported input. Preserve `Io` as an I/O error.

## Verification

For nonnegative ticks x and positive rates A and B, round xB/A to the nearest
integer, with exact ties upward. The integer formula is
`floor((2 × x × B + A) / (2 × A))`. The extra A adds exactly half a tick
before division. The implementation widens before multiplication. A 64-bit
input and 32-bit rates fit in a 128-bit intermediate even after doubling
and adding the bias.

The total functions in [timing.rt](../src/timing.rt) prove the formula for
conversion to media ticks and conversion to microseconds. The `rescale`
contract also checks the zero-rate and overflow cases. A result above the
unsigned 64-bit media tick limit produces `Overflow`. Microseconds stay
128-bit through formatting. The `timeline` contract preserves unknowns
and the original time base. Wire parsing, source selection and string
formatting are tested against examples. The arithmetic proof makes no
claim about packet timestamps or decoded playback length.

Run `bash scripts/verify-smoke.sh` from the repository root to build and
check the [synthetic cases](../tests/timing/check.py). No media tools are
needed for those tests. After [fixture generation](../fixtures/README.md), run
`RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh` to compare
all supported files against the pinned ffprobe timing snapshots.
