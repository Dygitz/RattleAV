# Shared media layouts

The [layout module](../src/layout.rt) describes storage in bytes. A descriptor
is a small copyable value with no pointer. It neither owns nor borrows samples.
The caller retains the allocation and passes the actual byte length of each
slice. Offsets start at the beginning of that slice. Keep the returned fields
unchanged and validate again after resizing or replacing storage. Pass separate,
disjoint buffers when writing multiple planes. Layout validation does not check
aliasing, color conversion, audio rate or channel assignments.

## Interleaved PCM

`pcm(bytes, channels)` accepts signed 16-bit little-endian samples, including
an empty stream with a positive channel count. A frame holds one sample per
channel. A partial final frame is an error, even if it ends on a sample boundary.

For stereo, 12 bytes hold three frames. Frame 2, channel 1 begins at
`2 × 4 + 1 × 2 = 10` and occupies bytes 10 and 11. Channel 2 is outside
the frame. `sample_offset` uses zero-based frame and channel numbers.

## Images

`packed(width, height, stride, format, bytes)` accepts positive dimensions.
`Gray8`, `Rgb8` and `Rgba8` have one, three and four bytes per pixel in
the indicated order. Rows run top to bottom. Stride includes any padding,
including on the final row. Extra backing bytes after the plane are allowed.

For a 3 × 2 RGB image with stride 12, each row contains nine live bytes and
three padding bytes. Pixel (2, 1) starts at `1 × 12 + 2 × 3 = 18` and uses
bytes 18–20. Bytes 21–23 are padding. `pixel_offset(3, 1)` fails even
though that address would still be inside the buffer.

`yuv420` checks three separately backed 8-bit planes. Supply both strides
and lengths in Y, Cb, Cr order. Each chroma dimension rounds up independently.
For a 5 × 3 image the last pixel in each plane has these offsets.

| Plane | Dimensions | Stride | Required bytes | Last pixel |
| --- | --- | ---: | ---: | ---: |
| Y | 5 × 3 | 8 | 24 | 20 |
| Cb | 3 × 2 | 4 | 8 | 6 |
| Cr | 3 × 2 | 3 | 6 | 5 |

## Bounds

The constructors check products in 128 bits before narrowing to the target
word size. Accepted layouts satisfy `width × size ≤ stride` and
`height × stride ≤ bytes`. For PCM substitute channels, two bytes, frame
size and frame count for width, size, stride and height.

The [inside theorem](../tests/layout/specs/Lib.antt) proves for every valid
coordinate that the complete element fits in its row and backing buffer.
The executable accessors also check coordinates and prove the offset and
exclusive end on success. This is a size calculation. A valid length alone
does not guarantee that a machine can allocate that much memory.

Run `bash scripts/verify-smoke.sh` with the [pinned toolchain](toolchain.md)
to check the theorem and [boundary cases](../tests/layout/main.rt), including
lengths near the machine limit without allocating those buffers.
