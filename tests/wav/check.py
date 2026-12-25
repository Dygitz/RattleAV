"""Check both directions with Python's independent PCM wave reader and writer."""
import io
from pathlib import Path
from struct import pack, pack_into
import subprocess
import sys
import tempfile
import wave


def chunk(tag, data):
    return tag + pack("<I", len(data)) + data + bytes(len(data) % 2)


def riff(*chunks):
    return chunk(b"RIFF", b"WAVE" + b"".join(chunks))


def reference(rate, channels, pcm):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm)
    return stream.getvalue()


def inspect(file):
    with wave.open(str(file), "rb") as src:
        if src.getsampwidth() != 2 or src.getcomptype() != "NONE":
            raise AssertionError("expected PCM16")
        frames = src.getnframes()
        pcm = src.readframes(frames)
        if len(pcm) != frames * src.getnchannels() * 2:
            raise EOFError("short PCM payload")
        return (src.getframerate(), src.getnchannels(), frames), pcm


def run(exe, src, dst, *params, error=None):
    dst.unlink(missing_ok=True)
    proc = subprocess.run([exe, src, dst, *map(str, params)], capture_output=True, timeout=10)
    if error is not None:
        if proc.returncode != 1 or proc.stderr.decode().strip() != error or proc.stdout or dst.exists():
            raise AssertionError(f"expected {error} and no output file, got {proc}")
    elif proc.returncode or proc.stderr or not dst.is_file():
        raise AssertionError(proc)
    return tuple(map(int, proc.stdout.split()))


def check(exe, root):
    source, raw, out = (root / name for name in ("in.wav", "audio.raw", "out.wav"))
    extremes = pack("<5h", -32768, -1, 0, 1, 32767)
    stereo = pack("<10h", -32768, 32767, 12, -45, -1234, 1234, 32767, -32768, 0, 0)
    cases = [
        (8000, 1, b""), (48000, 2, bytes(4096)), (22050, 1, extremes), (44100, 2, stereo),
        (96000, 2, stereo * 4097), (1, 1, bytes(2)),
        (0x3fffffff, 2, stereo),
        (48000, 1, b"".join(pack("<h", i) for i in range(-32768, 32768))),
    ]
    for rate, channels, pcm in cases:
        source.write_bytes(reference(rate, channels, pcm))
        expected = (rate, channels, len(pcm) // (2 * channels))
        if run(exe, source, raw) != expected or raw.read_bytes() != pcm:
            raise AssertionError(f"reference to Rattle mismatch for {expected}")
        run(exe, raw, out, rate, channels)
        if inspect(out) != (expected, pcm) or out.read_bytes() != source.read_bytes():
            raise AssertionError(f"Rattle to reference mismatch for {expected}")
        if run(exe, out, raw) != expected or raw.read_bytes() != pcm:
            raise AssertionError(f"round trip mismatch for {expected}")

    fmt = pack("<HHIIHH", 1, 2, 44100, 176400, 4, 16)
    fmt_chunk = chunk(b"fmt ", fmt)
    data = chunk(b"data", stereo)
    odd = chunk(b"JUNK", b"abc")
    for file in [riff(odd, fmt_chunk, chunk(b"test", b""), odd, data, odd),
                 riff(chunk(b"fmt ", fmt + bytes(2)), chunk(b"LIST", b"INFO"), data)]:
        source.write_bytes(file)
        expected, pcm = inspect(source)
        if run(exe, source, raw) != expected or raw.read_bytes() != pcm or pcm != stereo:
            raise AssertionError("unknown chunks, padding or extended PCM format")

    pcm_guid = bytes.fromhex("01000000 0000 1000 8000 00aa00389b71")

    def extensible(count, mask, depth=16, guid=pcm_guid):
        body = pack("<HHIIHHHHI", 0xfffe, count, 96000, 192000 * count, 2 * count, 16, 22, depth, mask)
        return riff(chunk(b"fmt ", body + guid), data)

    for channels, mask in [(1, 0), (1, 4), (2, 0), (2, 3)]:
        source.write_bytes(extensible(channels, mask))
        expected = (96000, channels, len(stereo) // (2 * channels))
        if run(exe, source, raw) != expected or raw.read_bytes() != stereo:
            raise AssertionError("WAVE_FORMAT_EXTENSIBLE layout")

    # The reference reports the declared count even when the PCM is short.
    # Require a full read and compare that failure with our reader's rejection.
    canonical = riff(fmt_chunk, data)
    for lost in (1, 4, len(stereo)):
        source.write_bytes(canonical[:-lost])
        try:
            inspect(source)
        except (EOFError, wave.Error):
            pass
        else:
            raise AssertionError("reference unexpectedly returned all declared frames")
        run(exe, source, raw, error="Truncated")
    for n in range(len(canonical)):
        source.write_bytes(canonical[:n])
        run(exe, source, raw, error="Truncated")

    invalid = [
        (extensible(1, 3), "Unsupported"), (extensible(2, 4), "Unsupported"),
        (extensible(2, 3, depth=12), "Unsupported"),
        (extensible(2, 3, guid=bytes([3]) + pcm_guid[1:]), "Unsupported"),
        (extensible(1, 0, guid=pcm_guid[:-1]), "Malformed"),
        (b"RIFX" + canonical[4:], "Unsupported"),
        (canonical[:8] + b"AVI " + canonical[12:], "Unsupported"),
        (canonical + b"x", "Malformed"),
        (riff(fmt_chunk), "Malformed"),
        (riff(data, fmt_chunk), "Malformed"),
        (riff(fmt_chunk, fmt_chunk, data), "Malformed"),
        (riff(fmt_chunk, data, data), "Malformed"),
        (riff(fmt_chunk, chunk(b"data", stereo[:-2])), "Malformed"),
        (riff(fmt_chunk, chunk(b"data", stereo[:-1])), "Malformed"),
        (riff(fmt_chunk, data, chunk(b"LIST", b"wavl")), "Unsupported"),
        (riff(fmt_chunk, data, odd[:-1])[:-1], "Truncated"),
        (riff(fmt_chunk, data, b"tail"), "Truncated"),
        (riff(fmt_chunk, b"data" + bytes([255]) * 4), "Truncated"),
        (riff(chunk(b"fmt ", fmt[:14]), data), "Malformed"),
        (riff(chunk(b"fmt ", fmt + b"\x01\x00"), data), "Malformed"),
    ]
    for at, kind, number, error in [
        (0, "H", 3, "Unsupported"), (2, "H", 0, "Malformed"), (2, "H", 3, "Unsupported"),
        (4, "I", 0, "Malformed"), (4, "I", 0x40000000, "TooLarge"), (8, "I", 44100, "Malformed"),
        (12, "H", 2, "Malformed"), (14, "H", 8, "Unsupported"),
    ]:
        bad = bytearray(fmt)
        pack_into("<" + kind, bad, at, number)
        invalid.append((riff(chunk(b"fmt ", bad), data), error))
    for blob, error in invalid:
        source.write_bytes(blob)
        run(exe, source, raw, error=error)

    for rate, channels, size, error in [
        (0, 2, 4, "Malformed"), (1, 0, 4, "Malformed"), (8000, 3, 6, "Unsupported"),
        (1, 1, 1, "Malformed"), (1, 2, 2, "Malformed"), (0x40000000, 2, 4, "TooLarge"),
    ]:
        raw.write_bytes(bytes(size))
        run(exe, raw, out, rate, channels, error=error)
    print(f"WAV matched Python wave for {len(cases)} round trips and two chunk layouts. "
          f"Rejected all {len(canonical)} truncated prefixes and {len(invalid)} malformed or unsupported files.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]).resolve(), Path(tmp))
        if len(sys.argv) > 2:
            from reference import compare
            compare(Path(sys.argv[1]).resolve(), Path(tmp))
