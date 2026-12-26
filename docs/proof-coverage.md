# RattleAV proof coverage

The parser proves local properties such as exact byte order, bounded reads
and integer rounding. A file can satisfy all those checks and still declare
the wrong duration. Use the [v0.1 compatibility contract](rattleprobe-v0.1.md)
to review the intended behavior and the map below to see how we check it.

## Reproduce the checks

Run this command from a stable checkout with symlinks intact. It covers
every row in the map. The [toolchain guide](toolchain.md) lists the Linux
requirements and how to use a local copy of the pinned archive.

```sh
bash scripts/verify-smoke.sh
```

For each suite, the [script](../scripts/verify-smoke.sh) proves the Rattle
program with `rattle theorem`, links the standard library theorems with
`rattle verdict`, checks the output files and runs the resulting test driver.
The drivers link to the source modules through symlinks. Their
`proofs/Lib.antt` files select the automatic tactic. The Python harnesses
generate inputs and check results outside the proof system.

For additional comparisons, install the [pinned fixture tools](../fixtures/README.md)
and run the following commands. These tests exercise real container layouts
and compare selected fields with reference output. They do not extend the
contracts.

```sh
python3 fixtures/generate.py
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```

## Audio and image libraries

| Module | Checked property | Independent check |
| --- | --- | --- |
| [Layouts](layout.md) | Every in-range element fits its row and backing storage under the constructor bounds. | [Boundary cases](../tests/layout/main.rt) include the final pixel of odd-sized chroma planes. |
| [Cropping](crop.md) | Every selected plane coordinate fits the source and even origins preserve chroma phase. | [Scalar crops](../tests/crop/check.py) select samples directly from padded and tight source rows. |
| [Resizing](resize.md) | Bilinear weights sum to 4096 per axis. Accumulators, input taps and output writes stay in bounds. | [Plane comparisons](../tests/resize/check.py) use a rational model, FFmpeg and optionally Pillow. |
| [Color conversion](color.md) | Matrix arithmetic stays in range, clipping saturates to a byte and successful operations retain the color tag. | [Rational conversions](../tests/color/check.py) check both directions across eight combinations of matrix, range and siting. |
| [Downscaling](scale.md) | All 16 output lanes of a SIMD block match the scalar formula. Separate contracts cover the tail and final column. | [Plane tests](../tests/scale/check.py) compare both paths with an integer reference across all 1,021 possible sums. |
| [PCM WAV](wav.md) | Canonical encoding followed by the specified chunk reads recovers sample bytes, rate and channel count. | [Python wave](../tests/wav/check.py) and [FFmpeg](../tests/wav/reference.py) compare PCM bytes in both directions. |
| [FLAC](flac.md) | Interleaving and frame traversal yield exactly the sample count declared by STREAMINFO, with two bytes per channel sample. | [Conversion tests](../tests/test_flac.py) compare WAV bytes and counts against known PCM and FFmpeg. |
| [PNG](png.md) | The executable row loop implements the inverse filter. For each filter the inverse recovers any valid forward-filtered row given the same neighbors. | [FFmpeg](../tests/png/check.py) decodes the generated RGB and RGBA cases. |
| [DEFLATE](inflate.md) | Successful decoding yields exactly the requested length. The bit cursor stays within its input. | [Python zlib](../tests/inflate/check.py) supplies stored, fixed and dynamic blocks. |

The linked guides describe which parsing, validation and file operations
remain outside each theorem. FFmpeg comparisons run when fixtures are enabled.

## AAC-LC spectral decoding

The [spectral reader](spectral.md) checks packet size before allocation.
Its bit cursor advances by exactly the requested width on success and
stays within the packet. Each coefficient write checks its destination
against the band end and 1,024-line frame bound and its magnitude against
8,191. The [codebooks](books.md) bound scale differences and escaped
magnitudes. The [tests](../tests/spectral/check.py) check table assignments,
group ordering, masks and packet metadata against independent examples.
These contracts do not establish equivalence to the AAC specification.

## AAC-LC reconstruction

The [synthesis contracts](synthesis.md) check transform sizes, rotation
bounds, long and short window transitions, PCM saturation and the exact
number of interleaved samples. [Tests](../tests/synthesis/check.py) measure
the reconstruction error and signal-to-noise ratio against a pinned
floating-point decoder. These numerical tolerances apply to the fixtures.
Noise substitution uses a deterministic sequence for comparison.

## AAC-LC extraction

The [WAV extractor](extract.md) bounds each packet intersection to the
selected interval and 1,024 frames. Its size contract accounts for initial
silence, both channels when present and the RIFF size limit. The WAV writer
proves that the header matches the specified PCM parameters. [CLI tests](../tests/test_extract.py)
check complete audio, trimmed output, edit rounding and failed publication.

## Synchronized extraction

For the [shared clock](sync.md), `project` proves that the two rounded
PCM boundaries are ordered, each within half a sample of the exact value,
and the duration error is strictly below one sample. `clip` bounds the
range to the WAV length and accounts for every remaining frame as silence.
The [clock tests](../tests/clock/check.py) cover long runs and extreme
timescales. Parsing and applying edits, matching decoded flashes to audio
peaks, writing the index and publishing the directory are checked by
[extraction tests](../tests/test_sync.py).

## Fragmented MP4

The [fragment reader](fragments.md) proves signed offset arithmetic, the
composition timestamp and each packet's bounds within the supplied media
range. A successful step advances the byte cursor by the sample size and
the decode clock by its duration. Tests check the choice of track, defaults
and associated media box against synthetic cases and ffprobe. The contracts
do not establish that different runs have disjoint payloads.

## Local HLS

The [HLS planner](hls.md) proves contiguous sample positions and clocks
within each successful step, the difference of rounded endpoints and the
whole-second ceiling. With AAC-LC audio, `synchronized` bounds the difference
between track endpoints by 1,024 audio ticks at each boundary. [Playback tests](../tests/test_hls.py) check the
playlist, directory publication, independent video segment decoding and
multiplexed playlist pixels and PCM. AAC decoder independence is unverified.
The slice prefix checks assume the remaining H.264 syntax is valid.

## WebM

The [WebM reader](webm.md) bounds variable-length integers and proves that
each successful child step advances to the payload end inside its parent,
even for an empty element. It bounds the nesting depth and proves that
the accepted tick rate times the tick period in nanoseconds is one billion.
Tests check field decoding, track selection and JSON output. The probe
skips Cluster payloads and makes no claim about media block validity.

## H.264 access units

The [access reader](access.md) proves that a successful NAL read advances
to the end of a nonempty range inside the MP4 sample. The slice data
interval starts after the parsed header and ends before the end of the
unescaped bytes. [Reference checks](../tests/access_units/check.py) compare
packet positions, clocks, frame identifiers and slice boundaries with
ffprobe and FFmpeg. Macroblock coverage remains a decoder obligation.

## H.264 residuals

The [CAVLC contracts](cavlc.md) check token counts, nonzero level bounds,
run placement, bit consumption and cursor rollback. The [inverse
transforms](transform.md) check indices, scaling limits, signed narrowing,
residual bounds and exact clipping. An [independent encoder](../tests/cavlc/check.py)
checks the decoded coefficients and bit positions. [Block tests](../tests/transform/check.py)
compare signed corrections with a separate integer model and pixels with
FFmpeg. Callers provide neighbor counts, block modes and predictions.

## Progressive H.264 pictures

The [picture decoder](picture.md) checks slice ranges, raster positions
and the bounds of reference reads. The [predictors](../src/predict.rt)
prove rounding and clipping properties. The [filter](../src/deblock.rt)
checks edge addresses and threshold indices. The [motion code](../src/motion.rt)
bounds neighboring cells and interpolation taps, checks edge extension
and proves rounded means. The decoder bounds each skip run to its slice. [Whole-picture tests](../tests/picture/check.py)
compare all visible samples with FFmpeg. Complete decoding equivalence
remains a test claim.

For [raw video output](decode.md), the [advance contract](../copy/decode.rt)
proves a positive frame length equal to three halves of the visible pixel
count and exact addition to the previous byte offset within signed 64-bit
file range. [CLI tests](../tests/test_decode.py) check the actual plane order,
timestamps, frame hashes and failure paths. File writes, JSON formatting
and Linux publication depend on the runtime and operating system.

## Filtered video output

The [pipeline](../copy/filter.rt) checks row bounds, proves the output
area cap and checks each successful offset increment against the exact
RGB24 or rounded-up YUV420 layout. The half-size path shares the SIMD
lane proof with the Gray8 scaler. Dispatch equivalence, complete frame
contents, timestamps and failed publication are [CLI tests](../tests/test_filter.py).
See the [measurements](filters.md#measurements) for numerical error.

## Single-picture Annex B experiment

The [intra decoder](intra.md) checks cursor progress, dimensions, rounded
means, clipping, individual plane writes and returned plane lengths.
Tests compare Y, Cb and Cr separately with a pinned FFmpeg decode.
The shared edge contract identifies the available top and left samples.
The [neighbor proof](../tests/encoder/specs/Lib.antt) establishes equality
of these reads given agreement on the completed raster prefix. Equal
writes establish agreement at the updated index and preserve all other
agreements. Full traversal coverage remains open.

## H.264 intra encoding

The [encoder](encoder.md) proves the two DC sum stages, integer quantizer
thresholds, dimensions and buffer lengths on success. The
[reference search](../tests/encoder/check.py) evaluates squared errors
for all three candidate levels and compares the serialized output.
The [directional search oracle](../tests/encoder/directional.py) also
checks mode costs and fallback counts. Tests check reconstruction and
the exact or eight-unit limit against the reference and two decoders.

The [quantized encoder](residual.md) verifies the forward transform's
one-dimensional identities, rounding inequalities, sign and coefficient
bounds. The [CAVLC writer](putvlc.md) checks runs, counts and encoded
lengths. The [independent reader](../tests/putvlc/check.py) checks
coefficient order and termination. [Direct matrix calculations](../tests/residual/check.py)
check coded coefficients at each QP. Whole-picture agreement with RattleAV
and FFmpeg is tested.

## H.264 sequence encoding

The [timed encoder](timed.md) checks exact timestamp advancement, bounded
motion displacements, vector coding limits, clamped sample coordinates,
plane offsets and squared differences. [Sequence tests](../tests/timed/check.py)
check deterministic costs at ties, rejected input retries, reference
replacement, frame-number wrap and independent decodes from every IDR.
Mode optimality and agreement of the complete bitstreams with both
decoders remain test claims.

The [rate controller](rate.md) verifies fractional-byte accounting
and conservation of credit across packet and filler costs. The
[rate tests](../tests/timed/pacing.py) recompute absolute budgets,
check rolling windows and compare both decoders. The interval argument
uses the per-step identities. Full HRD conformance remains open.

## Contract map

Read each `ensures` in the linked source with its function signature.
Success properties concern the value returned by that function. A caller
can only rely on what the contract states. In particular, a guarantee for
one track does not establish that the movie reader returned every track.

| Source and contract | Checked by the proof | Inputs and behavior checked by tests |
| --- | --- | --- |
| [Byte reader](../src/reader.rt) · `skip`, `take`, `read_be!` | Successful reads advance by exactly their width within the supplied slice. The borrowed subrange and big-endian values for 1, 2, 4 and 8 bytes are exact. On failure the request exceeds the slice and the error retains its offset and length. | The caller chooses the parent slice and passes the cursor by value. [Reader tests](../tests/reader/main.rt) exercise exact ends, sibling boundaries and maximum lengths. |
| [Box traversal](../src/boxes.rt) · `bounded`, `Walker::next`, `child` | Given a parent span, each accepted child lies within it at depth one greater. Its end exceeds the input cursor. A single `next` increases the read counter by at most 16. | [Box tests](../tests/boxes/check.py) check header widths, layout, depth policy and the observed 32-byte count across a sparse 5 GiB payload. |
| [Payload access](../src/boxes.rt) · `Walker::read_at` | On success, parent start plus relative offset plus buffer length is at most the parent end, which is at most the captured file length. Counter growth is bounded by the buffer length. | Use a span from the same stable file. [Movie tests](../tests/movie/check.py) put valid siblings immediately after incomplete fields. |
| [Movie](../src/movie.rt) · `duration`, `read_track`, `read` | `duration` returns unknown exactly for the supplied sentinel. A successful track retains its span, contains its media span and has positive ID and media clock. A successful movie has a positive clock and at least one track. | [Movie tests](../tests/movie/check.py) check field offsets, sentinel choice by version, order, uniqueness, required headers and fragment rejection. |
| [Sample descriptions](../src/sample.rt) · `children`, `table`, `single`, `describe`, `read` | The accepted entry ends at the table boundary. Its tag is preserved and matches the handler. The configuration starts beyond the fixed fields and is nonempty inside the entry. The public result stays inside the track's media span. | Supply a track from the movie reader. [Sample tests](../tests/sample/check.py) check entry counts, local data references, protection markers and the choice of configuration box. |
| [H.264](../src/avc.rt) · `take`, `dimension`, `sequence`, `read` | Successful configuration reads advance exactly within the supplied span. For the supplied 4:2:0 crop offsets and field flag, `dimension` proves the [crop equation](avc.md). Reported dimensions are positive and fit `u32`. | Supply an `avcC` payload. [AVC tests](../tests/avc/check.py) check parameter set syntax, crop inputs, profile and level. |
| [AAC](../src/aac.rt) · `skip`, `descriptor`, `frequency`, `config`, `decoder`, `read` | A descriptor advances past a 2–5 byte header and divides the remaining parent into a bounded body and suffix. Successful audio has a positive 24-bit frequency and one or two channels. The read counter grows by at most 36 per `read`. | Supply an `esds` payload including its version and flags. [AAC tests](../tests/aac/check.py) check frequency lookup, descriptor tags, packed fields and unsupported extensions. |
| [Timing](../src/timing.rt) · `rounded`, `rescale`, `timeline` | `rounded` requires a positive source rate. `rescale` checks both rates, the [ties-up integer formula](timing.md) and the error conditions for zero rates or an out-of-range result. `timeline` preserves the time base and optional tick count and proves microsecond rounding. | [Timing tests](../tests/timing/check.py) check the choice of duration source, edit parsing and formatted strings. The source is declared metadata, which can disagree with packet timing. |

## Sample tables for stream copy

The [sample byte index](index.md) is separate from the metadata CLI. On
success, [`Index::next`](../src/index.rt) returns a positive size and
a range contained in one indexed, top-level `mdat` payload within the
file. The cursor advances by the sample size and the sample count advances
by one. The proof assumes a stable file and the same walker throughout.
The [packet comparison](../tests/index/reference.py) checks the mapping
to actual samples, including a chunk beyond 4 GiB. Containment alone
cannot prove that a packet is decodable or belongs to the intended track.

The [packet iterator](packets.md) keeps that range with its timing.
[Its constructor and next step](../src/packets.rt) start the decode clock at
zero and advance it by exactly each returned duration without wrapping.
They also check the relation between the two timestamps and the composition
offset. [Live tests](../tests/packets/reference.py) compare the resulting
packet sequence with ffprobe, including byte positions and sync flags.
The proofs do not establish which durations the file should declare.

## Planning and writing an MP4

The [writer](writer.md) validates selected tracks before opening an output.
`stream_number` checks the conversion from a zero-based index to a source
track number. `longest` takes the maximum of two known durations and
`duration32` reserves the unknown-duration sentinel. [CLI tests](../tests/stream_copy.py)
check track routing, order, edit lists and the duration of the retained movie.
[`place`](../src/writer.rt) checks source and destination bounds and the
exclusive end of each sample. `box_size` checks the length of a metadata
box, and `media_size` relates the extended media box length to the start
of the movie and bounds the complete output length. The [writer tests](../tests/writer/check.py)
walk the emitted tables independently and compare each addressed sample
with its source. They also reopen ordinary and wide offsets with ffprobe.

## Editing an AVC track

The [edit planner](../src/edit.rt) checks exact time conversion, containment
of each selected sample, contiguous rebased timestamps and upward rounding
to the movie clock. [Trim tests](../tests/test_trim.py) compare the selected
packet sequence and decoded frames. [Trim limits](trim.md) describe the
slice prefix checks and the assumption of valid compressed pictures.

The [join planner](../src/join.rt) proves that the media clocks match and
the combined tick count is the exact sum of both durations on success.
[Join tests](../tests/test_join.py) check the switch between inputs, frame
order, timing, and the [compatibility rules](join.md).

## Stream copy and sample order

The [round-trip theorem](../tests/writer/specs/Lib.antt) proves that reading
the modeled output recovers exactly the source track's ordered list of
sample byte strings. It covers both chunk offset widths. The production
writer checks that each placement and encoded table word matches the
definitions used in the theorem. Correct track mapping, box framing, iteration
and successful file I/O remain assumptions. See the [conditions and proof](roundtrip.md).

The [independent comparison](../fixtures/roundtrip.py) checks both stored
packets and playback after edits. It compares timestamps and durations as
exact rational seconds. With fixtures enabled, [negative controls](../tests/test_roundtrip.py)
require detection of missing or duplicated samples and timing changes.

## From an open file to JSON

[`probe::read`](../src/probe.rt) collects codec and timing data for every
track before returning a report. The verifier checks `#[never_panics]` for
`probe::inspect`, which borrows the walker. That guarantee does not extend
to opening and closing the file. The [CLI](../src/main.rt) serializes that
report with the [JSON writer](../src/json.rt). The executable goes through
the same theorem and verdict steps as the parser suites. No contract proves
the complete selection of fields, correct JSON encoding, error classification,
or equality with ffprobe. The [CLI tests](../tests/cli.py) check examples,
including a bad second track under a format-only request. Both the typed
report and the serialized output grow with the number of streams.

## File I/O and resource limits

`Walker::new` takes a file length from the operating system. Use a stable,
seekable file throughout inspection. The walker checks absolute `u64` ranges
and fills local buffers. The byte reader interprets the bytes in those buffers.
The proofs do not connect the buffer contents to a snapshot of a file on disk
or establish that a seek or read will succeed. A short declared range can
therefore produce a different error from an operating system failure.
The saturating counter records completed reads, including repeat reads.
It does not measure physical disk traffic or time.

- The file is depth zero. The walker accepts boxes through depth 16. Only
  containers the caller descends into count. Unknown payloads are skipped.
- The movie reader stores a vector of tracks and a set of IDs. Memory grows
  with the track count. There is no fixed cap on total metadata, siblings,
  runtime or process memory.
- One AVC parameter set is at most 65,535 input bytes. The reader processes
  one picture parameter set at a time. AAC descriptor bodies have a 28-bit
  length and the audio configuration buffer holds eight bytes. These bounds
  do not cover all allocations.
- Timing uses 128-bit intermediates. An edited stream requiring more than
  `u64::MAX` media ticks returns `Overflow`. The test drivers and the proof
  build also need ordinary system resources. See the [address-space notes](toolchain.md#using-the-box-walker)
  before imposing a virtual memory limit.

## Failure checks

The synthetic suites run during full verification. Outcomes here are library
results reported by the test drivers, independent of CLI diagnostic formatting.

| Suite and case | Condition | Expected outcome |
| --- | --- | --- |
| Boxes · `short-sibling-1` through `short-sibling-15` | Each incomplete prefix of a 16-byte header follows a valid child. An adjacent media box supplies bytes outside the parent. | `Truncated` for every prefix |
| Boxes · `uuid-width`, `extended-uuid` | A large-size UUID header needs 32 bytes even when more data follows. | 31 bytes gives `Small`, 32 succeeds |
| Boxes · `nested-overflow` | A child declares the largest possible 64-bit size at a nonzero offset. | `Truncated` |
| Boxes · `siblings-at-limit`, `deep-second-sibling` | Two siblings at depth 16, then a variant with a child in the second sibling. | Siblings succeed, depth 17 gives `Depth` |
| Movie · `duplicate-across-versions`, `late-zero-clock`, `conflicting-handlers` | Later tracks reuse a prior ID across header versions, declare a zero timescale or contain two competing handlers. | `DuplicateId`, `ZeroTimescale`, `Box(DuplicateChild)` respectively |
| Movie · `mixed-sentinels` | Two tracks declare the same duration value, 4,294,967,295, at different field widths. | Unknown for version 0, known for version 1 |

The build also tests the verifier itself. It changes the smoke program's
expected result from eight to nine in a temporary copy and requires the
specific rejected postcondition with no theorem. Any unexpected failure
during a normal proof or verdict makes the script exit unsuccessfully.

For a separate parser regression check, use a disposable checkout. In
`src/reader.rt`, change only `Ok(offset + len)` in `skip` to `Ok(offset)`.
Run `bash scripts/verify-smoke.sh`. The verifier must reject the unchanged
cursor because a successful nonempty skip must advance. Check for a proof
diagnostic naming `skip` and a nonzero script exit. A download failure or
a compiler crash does not demonstrate that the contract caught the change.

## What a passing build assumes

The [pinned Rattle threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md)
describes the trusted compiler and AnTT components. Proofs concern the
compiler's intermediate representation. They rely on correct lowering of
the source and its clauses, the proof checker, library contracts, driver,
bootstrap binary and models of x86-64 and Linux. The script checks for AVX2.
That check alone cannot establish that the host matches the machine model.
The [bundle hashes](toolchain.md#pinned-dependencies-and-trust) identify the
download. We trust the bundled checked logic and library theorems.

`#[total]` checks termination and absence of panics under the toolchain's
assumptions. `#[never_panics]` alone permits nontermination. File operations
may block. Resource exhaustion can still abort a verified process. The tests
can fail assertions and the Python harnesses and shell scripts have no Rattle
proof. No contract establishes full MP4 compliance, decodability or equality
with ffprobe for all files.
