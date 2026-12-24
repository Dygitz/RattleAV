# Sample descriptions

Call [`sample::read`](../src/sample.rt) with the same walker and each
[`Track`](../src/movie.rt) from `movie::read`, in order. Check every track
before producing output, even when only the format was requested.

On success, `Description.tag` retains the sample entry's original four-byte
code as a big-endian `u32`. Pass the `config` span to `Walker::read_at` with
offsets relative to its start. The span excludes the configuration box header.

| Handler | Tag | Fixed entry bytes | Configuration payload |
| --- | --- | ---: | --- |
| `vide` | `avc1` | 78 | `avcC`, starting with the record version |
| `soun` | `mp4a` | 28 | `esds`, including its version and flags |

This step locates the record. Codec-specific parsers must validate its contents
before reporting a profile, picture dimensions, sample rate or channel count.
No sample bytes or whole metadata tables are loaded here.

## Rejection policy

- **Malformed** covers a missing or duplicate required box, an empty configuration,
  short fields, a child crossing a boundary, a zero or inconsistent entry count,
  a mismatched handler and a data reference index outside the one-based table.
- **Unsupported** covers multiple well-framed descriptions, unknown tags,
  protected entries (`encv` or `enca`), `sinf` in an entry, `senc` in the sample
  table and QuickTime audio versions other than zero. Both `stsd` and `dref`
  require version and flags zero. Every data reference must be a self-contained
  `url ` entry. An unknown entry beside a supported one still rejects the table.
- **Io** reports an underlying seek or read failure.

## Verification

The contracts check that a successful result has a supported tag matching
the handler, and a nonempty configuration wholly inside that track's `mdia`.
The entry must end at the end of `stsd`. Its configuration starts beyond the
fixed fields and ends within the entry. The walker bounds individual reads to
their supplied spans. These properties assume a stable file. The mapping from
on-disk box types to parser decisions and the error classifications are tested.

Run `bash scripts/verify-smoke.sh` for the proof, build and synthetic cases.
The [sample test driver](../tests/sample/main.rt) prints each tag and the
absolute half-open interval of its configuration. To additionally compare
the intervals and tags of the seven [generated files](../fixtures/README.md)
supported by v0.1, set the fixture directory when running verification.

```sh
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```
