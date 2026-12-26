# Read Baseline H.264 access units from MP4

An access unit contains the compressed slices for one picture. The
[access reader](../src/access.rt) passes one complete MP4 sample at a time
to the next decoding stage. It validates framing, parameter sets and slice
headers. Decoding macroblocks and reconstructing pixels remain separate
steps. The [single-picture experiment](intra.md) still takes Annex B input.

## Library interface

Choose a video track from [the movie header](../src/movie.rt). Call
`access::read(&mut walker, movie.timescale, &track)`, then call
`stream.next(&mut walker)` with the same stable file until it returns
`Ok(None)`. Each `Ok(Some(unit))` contains the following information.

- `config` carries the track ID, media clock, parsed SPS and PPS settings,
  coded dimensions and visible rectangle. The origin and extent use luma
  pixels. For example, a coded 320 × 192 picture with crop offsets
  (0, 1, 0, 5) in left, right, top, bottom order displays 318 × 182.
- `packet` retains the [packet iterator's](packets.md) source byte range,
  duration, sync flag, decode time and signed DTS and PTS after edits.
  Times use the selected track's clock. No timestamps are rounded.
- `nals` lists every NAL header and sample-relative byte range
  `[start, end)`. The start points to the NAL header after its length.
- `slices` carries the first macroblock address, frame number, optional
  IDR picture ID, luma QP, deblocking controls and unescaped bytes for
  each slice. Read `[start_bit, end_bit)` in `rbsp` from the most
  significant bit first. Bit zero follows the removed NAL header.
  The interval excludes the slice header and the trailing stop bit.

An error anywhere in a sample discards the whole unit. After an error the
cursor returns `Error::Failed` on subsequent calls. Previously returned
units remain valid. The caller can drop each unit before requesting another.

## Accepted input

- Ordinary self-contained MP4 with one local `avc1` sample description on
  the chosen track. Require one SPS and one PPS in `avcC` and 1, 2 or 4
  length bytes per NAL. In-band parameter sets, changed PPS references,
  empty tracks and zero-duration samples are rejected.
- Baseline or Constrained Baseline (profile 66), progressive 8-bit 4:2:0,
  1–120 macroblock columns and 1–68 rows, up to 1920 × 1088 coded pixels.
  The reader retains the level and consumes optional VUI syntax. It does
  not certify level compliance or interpret color or timing metadata in VUI.
- Picture order count type 2, at most one reference, 4–16 frame-number bits, no
  frame-number gaps. Each sync sample must be an IDR I picture with frame
  number zero. P pictures must follow an IDR and increment the preceding
  frame number modulo its signaled range. All slices require nonzero reference priority. An SPS declaring zero reference pictures allows IDR pictures only.
  Both IDR marking flags are zero. No adaptive reference marking or list
  modification is supported.
- CAVLC, one slice group, one active reference per list, no weighting,
  no constrained intra prediction, redundancy or PPS extensions. Initial
  QS is 26. Slice QP ranges from 0 through 51. Chroma QP offsets range
  from −12 through 12. The reader accepts deblocking modes 0, 1 and 2.
- Each sample begins with optional SEI messages and at most one access
  unit delimiter, followed by one or more I slices (type 2 or 7) or P
  slices (0 or 5). For compatibility with FFmpeg/libx264, SEI may precede
  the delimiter in the first sample or later samples. SEI message lengths
  are checked and content is ignored. The delimiter can signal I or I/P.
  The first slice starts at macroblock zero. Further starts must increase
  within the picture and share its frame number and IDR identity.
  A single trailing [filler NAL](rate.md) may follow the last slice.
  Its header must be 12. Only 0xFF bytes followed by 0x80 are allowed.

## Bounds and evidence

The encoded sample limit is 4 MiB, checked before allocation. Each unit
allows at most 256 NALs including SEI and delimiters. Each parameter set
has a 16-bit length. Unescaping can only shorten the input or leave its
length unchanged. The reader holds the encoded sample while building
the slice payloads. The existing [index](index.md) and movie reader have
their own metadata costs.

The `advance` contract proves the NAL range starts immediately after a
positive-width length field, contains at least two bytes and ends exactly
at the advanced cursor within this sample. The `stop` contract proves a
nonempty bit interval with an endpoint inside the slice bytes. The
[AVC reader](avc.md) also checks parameter-set cursor advances and crop
arithmetic. Locating a candidate stop bit cannot detect every truncated
macroblock payload. The next decoder stage must consume exactly the
indicated bits and verify complete macroblock coverage.

[Tests](../tests/access_units/check.py) cover all supported length widths,
frame-number wrap, IDR resets, crop, composition offsets, parameter changes,
truncated lengths, inconsistent slices, malformed escapes and size limits.
With [fixtures](../fixtures/README.md) enabled they generate three sequences
up to 1920 × 1080. They compare 32 packet boundaries and timestamps with
ffprobe and 61 slice headers with FFmpeg's `trace_headers`, including the
first data bit, frame identifiers, QP and deblocking fields.

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```
