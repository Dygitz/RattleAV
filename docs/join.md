# Join two AVC MP4 clips

Use two compatible, video-only clips to create a new MP4 in input order.
The command copies each compressed sample once. It keeps the first track
ID, starts at zero and puts the second clip immediately after the first.

```sh
build/rattleav -i first.mp4 -concat second.mp4 -c copy joined.mp4
build/rattleprobe -show_streams joined.mp4
```

For example, on a 90 kHz media clock, 37 frames at 25 fps end at tick
133,200. The first frame of the next clip starts at exactly 133,200. Adding
24 frames at the same rate gives 219,600 ticks or 2.44 seconds in total.

## Compatibility

- Each file must meet the [trim requirements](trim.md) for its entire
  duration, including a sync IDR start and no reordered frames. Use
  [stream selection](copy.md) first to isolate a compatible video track.
- Both tracks must have the same media timescale, movie and track display
  matrices, display dimensions and video media header. Track IDs and movie
  timescales can differ. The first file supplies the output movie timescale
  and header widths. A duration that cannot fit is rejected.
- Each sample description table payload is limited to 1 MiB. Compare the
  fixed visual sample entry fields and ordered extension boxes, including
  the AVC decoder configuration. Rebuild the box headers and omit the
  optional 12-byte `btrt` payload because it describes the original clip's
  bitrate. Reject duplicate or missized bitrate boxes.
- The [writer limits](writer.md) apply across both clips together. Keep
  both inputs stable until the command finishes. The [publication and
  error rules](copy.md) apply, including refusal to replace either input
  or any existing destination.

## Verification

The [join planner](../src/join.rt) checks the compatibility of both inputs.
The `combined` contract proves equality of the positive media clocks and
the exact, strictly increasing duration sum for a successful join.
The [edit planner](../src/edit.rt) checks each sample against its source
time plus the accumulated duration. The writer computes new offsets for
both sequences, switches input at the planned sample count and rounds
the combined duration up to the movie clock once.

The [tests](../tests/test_join.py) check input selection, rebuilt tables,
header widths, malformed second inputs, mismatched clocks and decoder
settings, IDR starts and output collisions. With fixtures enabled, they
generate two distinct clips, compare packet hashes, sizes, flags, timestamps
and durations with ffprobe, and compare the decoded pixels to the two
independent FFmpeg decodes. An integration test selects video from an audio-first MP4,
removes ten frames using two trims and rejoins the clips. These tests cover the exercised files. The
arithmetic proofs assume valid compressed pictures and correct file I/O.

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated python3 -B tests/test_join.py build/rattleav
```
