# Decode raw PNG pixels

Call [`png::decode`](../src/png.rt) with a borrowed byte slice. On success the returned `Image` owns its `pixels` and describes them with a checked [`layout::Plane`](../src/layout.rt). Pixels run left to right, top to bottom with no row padding. Each pixel is RGB or RGBA in that order, with 8 bits per channel and straight alpha. Channel values are those stored in the image. No color conversion, gamma correction, orientation change or compositing takes place.

## Supported files

The [PNG specification](https://www.w3.org/TR/png-3/) defines the file structure and filters. The decoder accepts this subset.

1. Require the eight-byte signature and exactly one 13-byte `IHDR` as the first chunk. Accept color types 2 and 6, bit depth 8, compression and filter methods 0, and interlace method 0.
2. Allow at most one optional `PLTE` before the first `IDAT`. Require 1 through 256 complete RGB entries. This suggested palette has no effect on truecolor samples.
3. Concatenate one or more consecutive `IDAT` chunks. Boundaries can occur anywhere, including inside the zlib header and checksum. Empty chunks are allowed. The entire run must form a single [zlib stream](inflate.md). RattleAV implements decompression in [Rattle](../src/inflate.rt) with the pinned standard library.
4. Require one empty `IEND` at the exact end of the input. Reject unknown critical chunks and reject `tRNS`, `acTL`, `fcTL` and `fdAT`. Other ancillary chunks may appear between the header and end, outside the data run. Their contents and metadata-specific ordering are ignored.

The reader checks chunk lengths, four ASCII letters with an uppercase third letter, and the CRC-32 over each type and payload, including skipped chunks. Width and height must each be 1 through 16,384. Both file length and filtered byte count are capped at 64 MiB each. The latter is `height × (1 + width × channels)` including one filter byte per row. The decoder holds the input, compressed data, expanded data and output during the operation, so total memory can exceed 64 MiB. Allocation failure remains possible.

| Error | Example |
| --- | --- |
| `Malformed` | Bad signature, truncated chunk, broken data run or filter number outside 0–4 |
| `Checksum` | A PNG chunk's CRC-32 failed |
| `Compressed` | Invalid DEFLATE, bad Adler-32, or expanded data too short or too long |
| `Limit` | File, dimension or expanded size exceeds the cap |
| `Unsupported` | Grayscale, indexed color, Adam7, 16-bit samples, animation or unknown critical chunk |

## Reconstruct a scanline

For each channel byte, use the same channel of the pixel to the left (`a`), above (`b`) and diagonally above left (`c`). Missing neighbors are zero. The left neighbor is three bytes back for RGB and four for RGBA.

| Filter | Prediction |
| --- | --- |
| 0 · None | 0 |
| 1 · Sub | `a` |
| 2 · Up | `b` |
| 3 · Average | Floor of `(a + b) / 2` using a widened sum |
| 4 · Paeth | Value nearest to `a + b − c` among `a`, `b`, `c`, preferring earlier entries on ties |

Encoding subtracts the prediction modulo 256. Decoding adds it modulo 256. For example, with Sub, a red channel of 3 following one of 250 gives a residual of 9. Adding 250 to 9 recovers 3 after reducing modulo 256.

## What the verifier checks

The [`filters` theorem](../tests/png/specs/Lib.antt) proves that applying the inverse to a forward-filtered row recovers every byte, for any valid byte row with the same previous row, pixel step and filter choice. The induction allows any reconstructed prefix. Once the first byte is recovered, the encoder and decoder extend the prefix identically, so they agree on the next prediction.

In the decoder, `reconstruct` proves which byte is appended, including the three neighbor lookups and Paeth tie handling. The [loop invariant](../tests/png/proofs/Invariants.antt) connects `unfilter` to the theorem's inverse on the entire row. Finishing the remaining input from the current prefix must give the same row as processing the original input from an empty prefix.

Separate contracts check chunk bounds and cursor advancement, size limits, packed stride and output length. The theorem assumes correct row inputs and the right preceding row. File parsing, CRC semantics, decompression and the outer loop's choice of row and filter are also exercised through independent tests. There is no proof of complete PNG conformance.

## Run the checks

Follow the [toolchain instructions](toolchain.md). The default suite verifies the decoder and compares reconstructed pixels with known bytes. For an additional comparison with FFmpeg, run the following commands from the repository root.

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```

The [tests](../tests/png/check.py) generate RGB and RGBA files with all five filters, one-pixel widths, mixed rows, Paeth ties and split compressed data. They also check rejection of incomplete rows, invalid checksums, truncation and unsupported formats. The [test adapter](../tests/png/main.rt) writes raw pixels to stdout only after successful decoding.
