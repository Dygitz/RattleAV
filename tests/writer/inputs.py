"""Small, independent files for exercising stream copy without a media encoder."""
from pathlib import Path
import struct
import sys

TESTS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TESTS), str(TESTS / "index")]
from aac.check import asc, record as esds
from avc.check import sequence, record as avcc
from cases import box, constant, header, mapping, offsets, rows, sizes, track
from sample_cases import LOCAL, entry, table


def stream(ident, positions, lengths, *, audio=False, extra=b"", handler=None,
           wide=False, fixed=False, description=None, refs=LOCAL, stts=None):
    """One chunk per input sample, with independently chosen physical positions."""
    if audio:
        codec = entry(b"mp4a", box(b"esds", esds(asc())))
        media_header = box(b"smhd", bytes(8))
    else:
        codec = entry(b"avc1", box(b"avcC", avcc(sequence())))
        media_header = box(b"vmhd", struct.pack(">I", 1) + bytes(8))
    dref = box(b"dinf", table(b"dref", refs))
    n = len(lengths)
    if stts is None:
        stts = rows(b"stts", [(n, 1)] if n else [], "II")
    desc = table(b"stsd", codec if description is None else description)
    chunks = mapping((1, 1, 1)) if n else mapping()
    sz = constant(lengths[0], n) if fixed else sizes(*lengths)
    body = desc + stts + chunks + sz + offsets(*positions, wide=wide) + extra
    minf = box(b"minf", media_header + dref + box(b"stbl", body))
    return track(ident, handler or (b"soun" if audio else b"vide"), minf=minf,
                 duration=n, scale=44100 if audio else 90000)


def pair(**options):
    # Decode order deliberately differs from physical order on both tracks.
    payload = box(b"mdat", b"aaVXYZbb!CDE")
    audio = stream(53, [14, 8], [2, 2], audio=True, fixed=True, wide=True)
    video = stream(12, [17, 10], [3, 4], **options)
    return payload + header(audio, video)


def sparse(path, length):
    """A single large compressed sample backed by a sparse hole."""
    with path.open("wb") as f:
        f.write(struct.pack(">I4s", length + 8, b"mdat"))
        f.seek(length + 8)
        f.write(header(stream(1, [8], [length])))
