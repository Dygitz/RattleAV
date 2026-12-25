# Bounded decompression for PNG

[The decoder](../src/inflate.rt) is original RattleAV code implementing the [RFC 1950 zlib format](https://www.rfc-editor.org/rfc/rfc1950.html#section-2) and [RFC 1951 DEFLATE format](https://www.rfc-editor.org/rfc/rfc1951.html#section-3.2). The code widths, permutation and length and distance ranges come from RFC 1951 sections 3.2.5–3.2.7. It uses the pinned Rattle standard library. It does not call a native compression library or include a third-party decoder. The Python tests use zlib separately to generate reference data.

[PNG](png.md) passes all concatenated image data and the exact number of filtered bytes required by the checked layout to `inflate::decode`. This count includes one filter byte per row. The decoder accepts a single stream without a preset dictionary and returns a byte vector only after checking the whole stream.

- The wrapper checks the compression method, window size, header divisibility by 31 and dictionary flag. The four-byte Adler-32 trailer is excluded from the bit reader.
- Stored blocks check their length and its complement. Fixed and dynamic blocks decode canonical Huffman codes. Numeric fields arrive low bit first, while each Huffman code arrives high bit first. Dynamic blocks may repeat code lengths across the literal and distance alphabet boundary.
- Each backward reference must fit the declared window and existing output. Reading from the growing output allows overlap, including a distance of one. The decoder checks remaining space before appending a literal, stored block or complete match. A length of 258 requires symbol 285.
- Unused bits in the final byte are padding. Additional bytes, concatenated streams, premature end, invalid codes, bad checksums and a short or long output all fail.

Rattle checks `#[never_panics]` for the decoder and the exact returned length on success. It also checks that reading one bit advances the cursor by one within the input, returns zero or one and that each Adler sum uses exact addition modulo 65,521. These properties leave the interpretation of the codes and checksum recurrence to interoperability tests. The PNG caller bounds the compressed and expanded data. A separate caller should set its own limits. Allocation failure and resource exhaustion remain possible.
