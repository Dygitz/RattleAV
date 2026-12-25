# AAC-LC access units and spectral lines

Use one [spectral reader](../src/spectral.rt) for each selected sound track
in an ordinary, self-contained MP4. Pass the open walker, movie timescale
and track to `spectral::read`. Its `config` comes from the
[AudioSpecificConfig](aac.md) inside the local `mp4a` description.
Keep the file and configuration unchanged while decoding.

Call `stream.next(&mut walker)` in order. Each successful unit contains the
original [packet](packets.md) with its byte range, decode and presentation
timestamps and duration, plus a complete spectral frame. End of track
returns `Ok(None)`. A failed packet yields no frame and permanently stops
the cursor. `spectral::parse(bytes, config)` also accepts one complete raw
AAC block without the container or an ADTS header.

## Supported syntax

- AAC-LC at 32, 44.1 or 48 kHz, with 1,024 samples per channel. The
  [metadata reader](aac.md) can describe additional rates and frame sizes.
- One mono single-channel element or one stereo channel-pair element per
  packet. The stereo pair may share window information or carry it
  independently. Fill elements with opaque EXT_FILL payloads may occur
  around the audio element. Require an end marker and zero byte padding.
- Long, start, eight-short and stop sequences, both window shapes and any
  short-window grouping. A common window permits an explicit mid/side mask
  or mid/side on every ordinary band. Intensity stereo requires a common
  window and a zero or explicit mask. The all-band mask with intensity is
  outside this subset.
- Zero bands, [spectral books 1–11](books.md), both intensity books and
  separate accumulators for spectral gains and intensity positions. Values
  outside 0–255 for gains are malformed. Intensity positions outside
  −155 to 100 are unsupported.
- Noise bands (book 13) use a nine-bit initial energy difference, then
  Huffman differences. The decoder accepts accumulated noise levels
  from −100 through 155. It keeps the bands in transmitted order for
  [noise synthesis](synthesis.md). Correlated stereo noise is unsupported.
- The decoder rejects pulse data, temporal
  noise shaping, gain control, prediction, coupling, program and data
  elements, SBR, HE-AAC and additional audio elements. A file can probe
  successfully and still use one of these tools.

## Output order and bounds

A channel contains 1,024 signed quantized lines. Long windows use one
contiguous array. Short windows occupy eight 128-line regions. AAC groups
the transmitted tuples by band within a window group. The reader places
each tuple in its own window and expands the shared band metadata in
window order. Each band carries its absolute half-open range, book,
accumulated scale and stereo flag. Uncoded lines stay zero. A regular
scale of 100 gives unit gain before the inverse transform.

The [packet index](index.md) bounds reads to media data. Before allocating
the sample, the reader requires a positive duration and 1–768 encoded
bytes per channel in aggregate. No read can borrow bits from the next
packet. The bit cursor contract ties each successful advance to its input
width and the actual slice length. The line contract bounds each write to
the current band within 1,024 entries and each signed level to ±8,191.
Short windows use at most 14 bands, long windows 49 or 51. Section runs
must make progress and fit the remaining group. Unsupported tools fail
before any spectral frame is returned.

## Checks

[Tests](../tests/spectral/check.py) construct complete MP4 samples with
known coefficients, including three differently placed window groups,
stereo masks, intensity positions and escaped section lengths. They
exercise truncated and oversized units, scale overflow, unsupported flags
and failures after valid samples. The independent [codebook checks](books.md)
cover every symbol, its consumption and its spectral effect. With fixtures
enabled, the suite also compares packet ranges and timestamps with ffprobe
across the three rates and both channel counts.

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```
