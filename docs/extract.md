# Extract an AAC-LC track to PCM16 WAV

Use [rattleprobe](../README.md#inspect-streams) to find the audio stream's
zero-based index among **all** tracks in the MP4. Supply one `-map 0:N`
with `-c pcm_s16le`. With no map this codec selects the existing
[FLAC conversion](flac.md).

```sh
build/rattleprobe -show_streams input.mp4
build/rattleav -i input.mp4 -map 0:1 -c pcm_s16le extracted.wav
```

This example assumes stream 1 is the desired audio. The output is a new
RIFF [WAV](wav.md) with mono or interleaved stereo signed 16-bit little-endian
samples at the original rate. Each PCM frame contains one sample per
channel. The command does no resampling, normalization or channel mixing.

To make a test input with FFmpeg after [building](toolchain.md), run the
following commands from the repository root. Only the input generator
requires FFmpeg.

```sh
ffmpeg -f lavfi -i sine=frequency=440:sample_rate=44100:duration=1 \
  -af atrim=end_sample=12345 -c:a aac -aac_pns 0 -aac_tns 0 demo.m4a
build/rattleav -i demo.m4a -map 0:0 -c pcm_s16le demo.wav
```

The WAV contains exactly 12,345 mono frames. Its 24,690 PCM bytes follow
a 44-byte header.

## Timeline

Use an ordinary self-contained MP4 with a supported [AAC-LC stream](spectral.md).
The media timescale must equal the sample rate. Require a known, positive
media duration, zero composition offsets and 1,024 ticks per access unit
except the final one, which may have 1–1,024 ticks. Stored packet durations
must sum to the declared media duration. Each access unit still decodes to
1,024 frames, including any padding.

- Without an edit list, emit the declared media interval. Never guess an
  encoder delay or subtract an extra 1,024 frames. Priming survives if the
  file leaves it in that interval.
- Accept one unit-rate media edit, optionally after one empty edit.
  The empty edit inserts silence, rounded to the nearest PCM frame with
  half ticks rounded up. The media start is in track ticks, so it removes
  priming or other leading frames exactly once.
- Compare the edit endpoint with the remaining media by cross-multiplying
  their exact durations. Preserve the exact sample count when the edit rounds the endpoint
  up by less than a movie tick. Also preserve it when the edit rounds down
  by less than a tick and the track header rounds up to the adjacent tick.
  For example, FFmpeg stored 17,024 frames at 48 kHz as a 354 ms edit
  in a 355 ms track. Converting just the edit would lose 32 frames.
  Other trims must identify an integral number of PCM frames and stay
  inside the media.
- If known, the track header duration must agree with the edited length
  (including any gap) within one movie tick to allow for muxer rounding.
  Empty selections, inconsistent clocks, unsupported rates, repeated
  segments and ambiguous fractional trims fail.

The [extractor](../copy/extract.rt) intersects each packet's **unedited**
decode interval with the selected media interval. It decodes all packets
in order, including preroll to establish [overlap](synthesis.md) and those
past the selected end to check for errors. It never emits an extra overlap
tail. This accounts for both shortened final packets and edit lists without
applying either adjustment twice.

## Size and publication

The PCM byte count is twice the channel count times the sum of silence
and retained frames. It must fit the 32-bit RIFF size field including
36 bytes of overhead. The command checks the size before writing any WAV
data. It streams a header and packet-sized blocks into a fresh unnamed
file. A seek over the initial gap reads back as silence. The final position
must equal the declared size plus the header.

Use a stable input and a new output path on a Linux filesystem supporting
[anonymous file publication](copy.md). A late malformed packet, disk error,
size violation or existing destination cannot publish a partial WAV.
Success is quiet. The exit codes are 2 for usage, 3 for I/O, 4 for malformed
input and 5 for unsupported features or limits.

## Evidence

Rattle checks the edit bounds, exact PCM byte count, RIFF size, canonical
header and exact intersection of each packet with the edit. The filesystem and numerical
agreement with an independent decoder are checked by tests.

```sh
RATTLE_FIXTURES=1 python3 -B tests/test_extract.py build/rattleav
```

The [tests](../tests/test_extract.py) use generated mono and stereo clips.
The original PCM lengths define the expected frame counts. For the default
encoder test, compare the first 12,000 frames of the edited FFmpeg decode.
For the remaining clips, FFmpeg decodes
the compressed packets with edits disabled. The comparison removes its
encoder's known 1,024-frame delay and takes the original number of frames.
A separate case rewraps the mono packets with a leading empty edit and
a trim crossing packet boundaries. Silence must be exact. On these
nonquiet signals the tolerance is at most two PCM16 counts of error per
sample and at least 75 dB signal-to-noise ratio.

On FFmpeg 7.1.6-0+deb13u1 the largest error was one PCM16 count in
all four comparisons. A 12,000-frame tone encoded with the default AAC
settings measured 107.02 dB. The 12,345-frame mono signal measured 111.88 dB,
the 17,024-frame stereo signal 110.96 dB and the 4,410-frame mono trim
110.91 dB. The 221 frames of leading silence were exact.
