# Reconstruct a 4×4 residual block

The [inverse transform module](../src/transform.rt) turns signed
[CAVLC levels](cavlc.md) into 16 signed corrections. Adding the corrections
to the predicted samples and clipping produces a block of 8-bit pixels.
The caller supplies the prediction. Parsing macroblock modes, deriving
neighbor availability and applying the deblocking filter are separate steps.

The current implementation covers progressive 8-bit 4:2:0 with the flat
scaling list, 4×4 transforms and no transform bypass. It follows
[ITU-T H.264](https://www.itu.int/rec/T-REC-H.264) clauses 8.5.6 and
8.5.8 through 8.5.12.

## From scan order to raster order

Pass the scan-ordered 16-element `levels` array from `cavlc::read`.
Supply zeros for an uncoded block. For an AC-only block the DC slot must
be zero. Select a path according to the block being reconstructed.

| Block | Quantizer | DC input to `residual` |
| --- | --- | --- |
| Ordinary luma | Luma QP, 0–51 | `None` scales all 16 values |
| Intra16×16 luma | Luma QP, 0–51 | `Some(luma_dc(&dc_levels, qp)?[4*y+x])` |
| Cb or Cr | `chroma_qp(luma_qp, offset)?`, 0–39 | `Some(chroma_dc(&dc_levels, qp)?[2*y+x])` |

Here `x` and `y` are the column and row of the 4×4 block in its plane
within the macroblock. Compute the DC array once per plane. The luma
array is in raster order, so the bitstream's grouped block index is not
a direct subscript. For example, luma block number 2 is below block 0
and uses DC array position 4. Use separate DC arrays for Cb and Cr.

The chroma offset must be in −12 through 12. The adjusted luma index is
clamped to 0–51 before the nonlinear chroma mapping. Pass the resulting
chroma QP to both chroma stages. The shared `residual` routine accepts
any QP from 0 through 51 because it works on both luma and chroma.

## Arithmetic and failure behavior

The DC transforms apply a 4×4 or 2×2 Hadamard transform before scaling.
Luma divides the scaled sum by four and rounds to the nearest integer,
with ties up. Chroma halves its scaled sum with a signed right shift.
The residual stage inserts that DC after inverse scaling of the AC terms.
It applies the integer butterfly first horizontally, then vertically.
Arithmetic right shifts of negative odd values round down.

For example, a single +1 luma DC coefficient at scan position zero and
QP 48 produces 640 in every block's DC slot. With no AC values, each
spatial correction is (640 + 32) shifted right by six, or 10. Calling
`reconstruct` with a prediction of 250 gives 255 at that position.

The implementation widens before multiplication or addition and checks
the 8-bit profile's signed intermediate ranges before narrowing. The last
butterfly must also leave room for the rounding bias of 32. An invalid
QP or conflicting DC input yields `Parameter`. Out-of-range arithmetic
yields `Range`. A failed call returns no block.

## Verification

Contracts bound scan indices, chroma QP, scale factors and signed
corrections. They check exact signed narrowing and all three clipping
cases. Tests check the scan permutation, VLC tables and transform formulas
against separate implementations. They do not establish full bitstream
conformance.

Run the [verification suite](toolchain.md) with fixtures to include
[these comparisons](../tests/transform/check.py).

- 7,308 vectors cover the complete QP and chroma offset ranges, signed
  coefficients at every scan position, mixed blocks and rounding edges.
  A Python integer model compares signed results before clipping and
  reconstructed bytes afterwards. Another 17 cases check rejection.
- For each luma QP from 0 through 51 the test builds a one-macroblock IDR
  with luma and chroma DC and AC values. Rattle decodes the same compressed
  blocks using a supplied neutral prediction. The harness assembles them
  in plane order and compares all 19,968 samples with FFmpeg.
- Another 525 IDRs exercise the variable-length code tables. The harness
  sets the neighboring counts, checks luma blocks against an independent
  decode and compares the origin of each chroma DC block.
