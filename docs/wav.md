# Read and write PCM16 WAV buffers

Use [`wav::read(input)`](../src/wav.rt) with a complete RIFF WAVE byte slice. A successful read borrows the sample bytes from the input. `Wave.rate` is the number of frames per second. The [PCM layout](../src/layout.rt) records the number of frames, channels and bytes per frame. For example, ten stereo frames occupy 40 bytes. The second frame starts at payload offset 4 and its right sample starts at offset 6.

`wav::write(rate, channels, samples)` accepts interleaved signed 16-bit little-endian bytes. It returns an owned byte vector with a 44-byte header and the original sample bytes. Both operations work in memory. The [driver](../tests/wav/main.rt) illustrates file I/O for tests.

## Supported files

- One or two channels. A frame contains one sample per channel, left before right for stereo. Zero frames are valid. Reject a partial frame, a zero rate, an inconsistent byte rate or alignment, or a byte rate above the 32-bit limit.
- Little-endian `RIFF` with form `WAVE`. The declared size plus eight must equal the entire input length. Each child has an eight-byte header, a bounded payload and one pad byte for an odd payload length. Ignore the pad value.
- Require exactly one `fmt ` before exactly one `data`. Walk to the end even after the samples. Skip unknown chunks and reject `LIST/wavl` segmented audio. Metadata and padding are omitted when rewriting.
- Accept PCM tag 1 with a 16-byte format body or an 18-byte body with zero extension length. Accept a 40-byte extensible format with a 22-byte extension, PCM subtype GUID, 16 valid bits in a 16-bit container, and an unspecified mask (0), mono front center (4) or stereo front left and right (3) matching the channel count.
- Always write tag 1, a 16-byte format body and a single data chunk. The RIFF size is 36 plus the number of sample bytes and must fit in 32 bits. Allocation still depends on available memory.

## What is proved

The [AnTT specification](../tests/wav/specs/Lib.antt) describes the complete canonical file. The production writer proves that its successful output equals `wav_encode`. The reader proves the little-endian field values, bounded chunk body and padded next offset against the same definitions. Each successful chunk advances by at least eight bytes. A successful read delivers complete frames covering the returned byte slice.

The `metadata` theorem checks the RIFF and chunk lengths, chunk tags, PCM format, bit depth, byte rate and frame alignment. The `roundtrip` theorem reads the format body at the first chunk, follows its length to the next chunk, then extracts exactly the declared data bytes. For supported field widths this recovers the original channel count, sample rate and complete byte sequence, including an empty sequence.

The theorem models the canonical two-chunk path. It does not prove that every validator branch accepts every writer output. General chunk traversal, extensible header handling, allocation and file I/O are outside the composition theorem.

## Reproduce the checks

Run `bash scripts/verify-smoke.sh` from the project root using the [toolchain setup](toolchain.md). The [WAV tests](../tests/wav/check.py) compare frame counts and bytes with Python's `wave` module in both directions, including silence, stereo patterns and every signed 16-bit value. They cover odd padding, unknown chunks, extensible PCM, truncated prefixes and invalid fields. The tests check the actual bytes returned even when a reference reader reports the full declared count.

With [fixtures enabled](toolchain.md#what-passes), [FFmpeg comparisons](../tests/wav/reference.py) also exercise mono and stereo at six rates from 8 to 96 kHz.
