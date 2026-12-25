# Halve an 8-bit plane

Call [`scale::down2(input, plane, output, vector)`](../src/scale.rt) with a
[Gray8 layout](layout.md) and a distinct, tightly packed output buffer.
Choose `false` for the scalar reference or `true` for the SIMD kernel with a
scalar tail. Both paths use one thread and allocate no intermediate image.

The source includes all stride padding, even on the last row. The scaler
checks the descriptor against the input length, then reads only the active
width of each row. The output must be exactly `ceil(width/2) × ceil(height/2)`
bytes. The errors `Format`, `Input` and `Output` identify a non-Gray8 format,
a bad source layout and a wrong output length respectively.

## Filtering rule

Output pixel (x, y) starts at source pixel (2x, 2y). Sum the four values in
that 2 × 2 tile, add 2 and divide by 4 with integer truncation. This rounds
to nearest with ties up. There is one rounding step. For example, a tile
containing 0, 1, 0, 0 produces 0. Rounding the row averages first would give 1.

Repeat the last active column or row if its neighbor is missing. For a
3 × 3 input whose rows are (0, 1, 2), (0, 0, 3) and (6, 7, 8), the two
output rows are (0, 3) and (7, 8). Repeating an edge pixel gives the same
rounded mean as averaging just the available pixels. Padding never supplies
an edge pixel.

## SIMD and proof coverage

Each full block takes 32 bytes from each of two rows and produces 16 bytes.
Interpret adjacent bytes as little-endian 16-bit lanes. A mask extracts
the first byte, a logical shift extracts the second, and adding them gives
the horizontal sum. Add both rows and the rounding bias before shifting
right by two. The largest biased sum is 1,022, so 16-bit additions are exact
and narrowing the final result to a byte loses no information.

- The [specification](../tests/scale/specs/Lib.antt) defines one scalar pixel.
  The scalar `single` contract and the SIMD `run_block` contract use that same
  expression. The [lane proofs](../tests/scale/proofs/Lib.antt) cover the
  vector loads, byte grouping, masks, shifts, wrapping arithmetic, narrowing
  and the 16 stored bytes for every valid block.
- The same `single` function processes any remaining complete pairs. A
  separate `edge` contract shows that repeating a column gives the rounded
  two-sample mean. A missing bottom row reuses the first row of that tile.
- The verifier checks panic freedom of the row and image loops. The
  correspondence between output coordinates and the blocks selected by
  those loops is checked with whole-image tests. The equivalence proof
  covers each block and scalar formula. Full traversal and timing remain outside it.

Run `bash scripts/verify-smoke.sh` with the [pinned toolchain](toolchain.md).
The [test driver](../tests/scale/main.rt) compares both modes on the same
input. An [independent integer reference](../tests/scale/check.py) averages
only the in-bounds values. The tests include every possible four-byte sum,
block boundaries, odd dimensions, single rows and columns, and padded
strides.

## Same-CPU throughput

The [driver](../tests/scale/main.rt) timed both paths on the same input,
with one thread pinned to logical CPU 0 on an AMD EPYC 9V74 virtual machine
running Linux 6.18.64 x86-64. The compiler was the pinned Rattle 3237c149
build. The emitted vector code uses packed word adds and shifts, with the
16-lane expression split across 128-bit registers.

| Input | Stride | Scalar median µs | SIMD median µs | Scalar MP/s | SIMD MP/s | Speedup |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 640 × 480 | 640 | 136.24 | 84.29 | 2,255 | 3,645 | 1.62× |
| 1920 × 1080 | 1920 | 820.87 | 443.40 | 2,526 | 4,677 | 1.85× |
| 1921 × 1081 | 1984 | 808.52 | 450.73 | 2,568 | 4,607 | 1.79× |
| 3840 × 2160 | 3840 | 3,535.56 | 2,056.92 | 2,346 | 4,032 | 1.72× |

MP/s counts active input megapixels per second. The odd-sized case includes
63 padding bytes per row and uses the scalar edge path. Every paired output
matched byte for byte. The paths use identical filtering and rounding.

Each pair alternates which path runs first. Six warm-up pairs precede 40
measured pairs per size, with no cache flush. The monotonic timer encloses
one call including layout validation. Allocation, file I/O and the comparison
after each pair are outside it. The [raw pairs](../benchmarks/scale.csv)
include SHA-256 digests of the final output. Throughput depends on the host
and load. A preliminary run on the same VM gave 1.43× to 1.62×, so treat
these ratios as measurements of this run.

Run from the repository root on Linux. The first command uses the
[normal build requirements](toolchain.md) and checks the generated planes.
The second pins to the first CPU available to the process. The last command
recomputes the published summary, including p95, from the checked-in data.

```sh
bash benchmarks/scale.sh
python3 -B benchmarks/scale.py > build/scale.csv
python3 -B benchmarks/scale.py benchmarks/scale.csv
```
