# Crop a planar 4:2:0 frame

[`crop::view`](../src/crop.rt) selects a rectangle without copying or
resampling the source. Pass the original luma dimensions, three byte strides,
three actual buffer lengths in Y, Cb, Cr order and a `Rect`. The result
contains offsets into those same buffers. Keep the buffers alive and
unchanged while using the view.

```rust
let rect = crop::Rect { x: 2, y: 2, width: 3, height: 1 };
let v = crop::view(5, 3, [7, 3, 4], [21, 6, 8], rect)?;
let last_y = v.y.offset(2, 0)?;   // 18
let last_cb = v.cb.offset(1, 0)?; // 5
let last_cr = v.cr.offset(1, 0)?; // 6
```

Coordinates start at the top left. The rectangle includes its left and
top edges and excludes `x + width` and `y + height`. Each dimension must
be positive and the whole rectangle must fit. Odd origins fail because
they would move the chroma sampling grid. Odd sizes are valid. The chroma
origin is half the luma origin and each chroma size rounds up independently.
The final chroma sample can therefore describe a partial cell. A one-pixel
crop still has one sample in each plane. Keep the source color tags unchanged.

## Storage and guarantees

Each 8-bit source plane follows the [layout rules](layout.md), including
padding after the last row. A view keeps the source stride. Only its active
columns are visible. Never copy a whole stride starting at a cropped origin.
Use `offset(0, row)` and copy `width` bytes for that plane. If receiving a
descriptor from another caller, run `v.validate([y.len(), cb.len(), cr.len()])`
before use. It checks geometry and lengths again. It cannot establish that
the supplied buffers contain the intended pixels.

The constructor contracts tie each plane to the supplied strides, lengths
and coordinates. The [bounds and phase proofs](../tests/crop/specs/Lib.antt)
show that every in-range local sample lands in active source storage and
that shifting before or after chroma subsampling gives the same index.
The accessor proves the returned byte offset equals
`(plane.y + row) * stride + plane.x + col` and fits the backing length.

Run `bash scripts/verify-smoke.sh` to check the proofs, invalid descriptors,
word-size limits and [scalar comparisons](../tests/crop/check.py). The
reference walks the original luma rectangle at steps of one or two and
compares all three planes for every aligned crop of each test image.
