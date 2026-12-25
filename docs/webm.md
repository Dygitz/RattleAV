# Inspect WebM tracks

Use the same [rattleprobe selectors](rattleprobe-v0.1.md) as for MP4.

```sh
bash scripts/build.sh
build/rattleprobe -show_format -show_streams -of json input.webm
```

[Format detection](../src/probe.rt) uses file bytes, independent of the
extension. The EBML signature `1a 45 df a3` can also be an MP4 box length.
A recognized initial MP4 box type such as `mdat` takes precedence in that case.
The MP4 stream copy command does not accept WebM.

## What the JSON means

The [WebM reader](../src/webm.rt) produces a shared `probe::Report` and
`probe::Stream` entries in Tracks order. The [JSON renderer](../src/json.rt)
emits each stream's zero-based `index`, hexadecimal `id` from TrackNumber,
`codec_type`, `codec_name` and `time_base`. A file with track numbers 513
and 7 yields IDs `"0x201"` and `"0x7"` at indices 0 and 1. TrackUID has
no effect on the report.

- VP9 reports the positive PixelWidth and PixelHeight stored in Video.
  These are coded dimensions before optional display adjustments.
- Opus reports `sample_rate` as `"48000"` and `channels` as 1 or 2.
  Require a 48 kHz SamplingFrequency in 32-bit or 64-bit floating point
  and a 19-byte OpusHead version 1 with mapping family 0 and matching
  channel count. The OpusHead original input rate may differ.
- The segment TimestampScale is nanoseconds per tick and defaults to
  1,000,000. Accept a positive integer divisor of 1,000,000,000 so the
  shared clock represents the tick period exactly. For example, 125,000
  gives `"1/8000"` on every stream.
- The format section includes `filename`, `nb_streams` and `format_name`
  (`"matroska,webm"`). WebM durations, profiles and MP4 sample entry
  fields are omitted. No media block or codec payload is decoded.

## Supported structure and bounds

The subset follows [EBML](https://www.rfc-editor.org/rfc/rfc8794.html)
and [Matroska](https://www.rfc-editor.org/rfc/rfc9559.html) element
encodings. Read a WebM document header followed immediately by a single
finite Segment ending at EOF. Require DocType `webm`, EBMLReadVersion 1,
DocTypeReadVersion 1–4 within the declared version, maximum ID length 4
and maximum size length 8. Default version and length declarations may
be omitted.

Require one Info, one Tracks and at least one Cluster. Inspect each
TrackEntry, up to 64, and require distinct positive 32-bit TrackNumbers.
Only `V_VP9` video and `A_OPUS` audio are supported. Reject content
encodings including encryption, per-track time scaling and offsets,
track overlays and audio output rate overrides. Even a format-only request
checks every track before writing JSON.

| Bound | Policy |
| --- | --- |
| Element IDs | 1–4 bytes with the marker retained. Reject overlong IDs and reserved all-ones data. |
| Element sizes | 1–8 bytes with the marker stripped. Longer encodings of a known size are allowed. Reject every encountered unknown size, including Segment and Cluster. |
| Unsigned integer fields | 1–8 bytes, big-endian. Track numbers and dimensions must fit in 32 bits. |
| Walk depth | File at depth 0 through Audio or Video fields at depth 5. Descend only into the named metadata structures. |
| Work | At most 65,536 children per parent and 256 fields per header, Info, TrackEntry, Audio or Video. |
| Reads | At most 12 bytes of lookahead per element header. Read selected small fields directly and seek past Cluster data and uninterpreted elements. |

Skipped payloads are opaque. The reader checks their outer bounds and
continues to the following sibling. It does not validate nested elements
inside skipped payloads, verify CRCs or establish that the file is playable.
Malformed sizes and duplicate required metadata return status 4. Unsupported
features, unknown sizes and walk limits return status 5.

## Verification

The VINT contract bounds the number of bytes consumed. The successful
`Children::next` contract proves strict cursor progress to the exclusive
payload end, containment in the unchanged parent and a one-level depth
increase within the limit. This also holds for an empty payload. A successful
end-of-list result requires the cursor to equal the parent's end. The
clock conversion proves the product of ticks per second and nanoseconds
per tick is exactly one billion.

The [test suite](../tests/test_webm.py) exercises byte interpretation, track
selection, output fields, rejected inputs and a sparse 5 GiB Cluster. The
generated cases compare the supported common fields with ffprobe. FFprobe
omits TrackNumber for these files, so the suite checks IDs separately against
the muxer's assigned numbers. Run from the repository root with a built
probe and FFmpeg with libvpx-vp9 and libopus.

```sh
python3 -B tests/test_webm.py build/rattleprobe fixtures/generated
```
