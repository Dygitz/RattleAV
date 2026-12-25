# AAC-LC Huffman symbols

The [codebook reader](../src/books.rt) consumes one prefix at a time.
It needs neither lookahead nor a sentinel byte. Its inputs are the
scale differences and spectral tuples defined by ISO/IEC 14496-3,
Subpart 4. The [spectral reader](spectral.md) assigns these tuples to
channels, windows and bands.

| Book | Tuple | Values before sign and escape |
| --- | --- | --- |
| Scale difference | One delta | −60 to 60 |
| 1, 2 | Quad | −1 to 1 |
| 3, 4 | Quad | 0 to 2 |
| 5, 6 | Pair | −4 to 4 |
| 7, 8 | Pair | 0 to 7 |
| 9, 10 | Pair | 0 to 12 |
| 11 | Pair | 0 to 16 |

For unsigned tuples, each nonzero entry takes one sign bit, in tuple
order. For book 11, each 16 then takes an escape. Read up to eight
ones followed by zero, add four to that count to obtain width W and
read W low bits. The magnitude is 2^W plus those bits. The Rattle
contracts bound the escaped magnitude to 16–8191 and the scale
difference to −60–60. The caller also checks bounds at every write.

## Representation and cross-check

The wire assignments were checked against the numerical code and length
pairs in [FFmpeg n7.1.6](https://github.com/FFmpeg/FFmpeg/blob/n7.1.6/libavcodec/aactab.c)
and [Symphonia v0.5.5](https://github.com/pdeljanov/Symphonia/blob/v0.5.5/symphonia-codec-aac/src/aac/codebooks.rs).
They agree for all 121 scale differences and 1,241 spectral symbols.
No external implementation is needed to build, test or run these tables.

Sort each book by length and then code. At a given depth the codewords
are consecutive and precede all remaining internal nodes. This gives a
compact representation with a count of leaves per depth and a permutation
of the symbol indices. Starting at rank zero, double the rank and add the
next bit. If it is below the leaf count, select that leaf after all
previous depths' leaves. Otherwise subtract the count and descend. Expand
the resulting symbol index in the radix of the corresponding range, most
significant coefficient first.

## Reference vectors

The [offline test](../tests/spectral/books.py) generates the prefixes
breadth first from the leaf counts. The expected digest comes from the
independent numerical assignments above, without using the Rattle decoder.
To reconstruct it, enumerate each book's possible tuples in lexicographic
order, associate each tuple with its reference code and sort by length
and code. Visit the scale book first and then books 1–11 in order.

- For signed books emit each tuple once. For books 3, 4 and 7–10 repeat
  each tuple with sign patterns `0000`, `0101`, `1010` and `1111`.
  Apply signs only to nonzero entries.
- For book 11 use `00` and `10`. Each escape has a zero prefix bit and
  four zero low bits, giving magnitude 16.
- Write the consumed bit count and four signed values in decimal,
  separated by single spaces and terminated by LF. Include signs actually
  consumed and the five bits of each escape in the count. Pad pairs and
  scale differences on the right with zeros. Hash all 3,535 lines with
  SHA-256.

The test separately checks two different escapes in one pair, every legal
escape width through 12 bits, truncations and invalid codes. The Rattle
[driver](../tests/spectral/checkbooks.rt) exposes the exact consumed bit
count so an off-by-one read also fails the comparison.

With fixtures enabled, the same 3,535 vectors also go to the installed
FFmpeg decoder. The test wraps each codeword in a mono AAC-LC frame
using just the first four spectral lines. For pairs it repeats the code
twice. For scale differences it codes one +1 and three zeros. A silent
frame after each case exposes the second half of the overlap and clears
the history. ADTS serves only as a test envelope for FFmpeg.

An independent four-term cosine sum with a sine window converts the
Rattle tuples and scale differences into 2,048 float samples per case.
The tolerance per sample is 0.000002 times the largest absolute input
coefficient after inverse quantization and float normalization. An
all-zero input requires exact silence. This comparison checks the spectral
interpretation of every prefix independently of a production filterbank.
