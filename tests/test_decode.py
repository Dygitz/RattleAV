"""Decode selected MP4 tracks through the public CLI, with atomic publication."""
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import tempfile
import unittest

from picture.inter import movie, p_slice, prefix, source
from intra.inputs import START, frame, pattern, ue
from avc.check import sequence
from writer.inputs import pair, rows


def small(count=2, broken=False, extra=b""):
    config, idr, _ = source(1, 1)
    frames = [prefix(idr)] + [prefix(p_slice(ue(1), i)) for i in range(1, count)]
    if broken:
        frames[-1] = prefix(p_slice(ue(2), count-1))
    return movie(*frames, config=config, extra=extra)


def limit():
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (512, 512))


def hashes(data, width, height):
    area = width * height
    size = 3 * area // 2
    assert len(data) % size == 0
    return [[sha256(data[i+a:i+b]).hexdigest() for a, b in
             ((0, area), (area, area*5//4), (area*5//4, size))]
            for i in range(0, len(data), size)]


class Decode(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "input.mp4"
        self.dst = self.root / "frame output.yuv"
        self.src.write_bytes(small())

    def command(self, index=0):
        return [self.exe, "-i", self.src, "-map", f"0:{index}", "-c", "rawvideo", self.dst]

    def invoke(self, code=0, index=0, args=None, **kwargs):
        r = subprocess.run(args or self.command(index), env={"PATH": ""}, capture_output=True,
                           timeout=60, **kwargs)
        self.assertEqual(r.returncode, code, r)
        self.assertEqual(bool(r.stderr), bool(code), r)
        if code and not self.dst.exists():
            self.assertEqual(list(self.root.iterdir()), [self.src])
        return [json.loads(line) for line in r.stdout.splitlines()]

    def test_timing(self):
        records = self.invoke()
        self.assertEqual(len(records), 2)
        for i, record in enumerate(records):
            self.assertEqual(record, dict(frame=i, stream=0, track_id=17, width=16, height=16,
                                          offset=i*384, bytes=384, timescale=90000, dts=i,
                                          pts=i, duration=1, keyframe=(i == 0)))
        pixels = self.dst.read_bytes()
        self.assertEqual(len(pixels), 768)
        self.assertEqual(pixels[:384], pixels[384:])
        self.invoke(3)
        self.assertEqual(self.dst.read_bytes(), pixels)

    def test_signed_composition_times(self):
        offsets = rows(b"ctts", [(1, -2), (1, 5)], "Ii", full=1 << 24)
        self.src.write_bytes(small(extra=offsets))
        records = self.invoke()
        self.assertEqual([(r["dts"], r["pts"], r["offset"]) for r in records],
                         [(0, -2, 0), (1, 6, 384)])

    def test_selectors(self):
        base = self.command()
        for maps in ([], ["-map", "0:0", "-map", "0:1"], ["-map", "1:0"]):
            self.invoke(2, args=base[:3] + maps + base[5:])
        self.invoke(2, index=1)
        self.src.write_bytes(pair())
        self.invoke(5, index=0)
        self.assertFalse(self.dst.exists())

    def test_publication(self):
        self.src.write_bytes(small(5, broken=True))
        self.assertEqual(len(self.invoke(4)), 4)
        self.assertFalse(self.dst.exists())
        self.src.write_bytes(small())
        self.invoke(3, preexec_fn=limit)
        self.assertFalse(self.dst.exists())
        with open("/dev/full", "wb") as full:
            r = subprocess.run(self.command(), stdout=full, stderr=subprocess.PIPE, timeout=15)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(self.dst.exists())
        os.link(self.src, self.dst)
        self.invoke(3)
        self.assertEqual(self.src.read_bytes(), small())

    def compare(self, stream, width, height, count):
        records = self.invoke(index=stream)
        meta = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", str(stream), "-show_packets",
            "-show_entries", "stream=id,time_base,width,height:packet=pts,dts,duration,flags",
            "-of", "json", self.src], timeout=30))
        info, = meta["streams"]
        self.assertEqual((info["width"], info["height"]), (width, height))
        self.assertEqual(len(records), count)
        self.assertEqual(len(meta["packets"]), count)
        size = width*height*3//2
        for n, (rec, pkt) in enumerate(zip(records, meta["packets"])):
            self.assertEqual(Fraction(1, rec["timescale"]), Fraction(info["time_base"]))
            self.assertEqual(rec, dict(frame=n, stream=stream, track_id=int(info["id"], 0),
                                       width=width, height=height, offset=n*size, bytes=size,
                                       timescale=rec["timescale"], dts=pkt["dts"], pts=pkt["pts"],
                                       duration=pkt["duration"], keyframe="K" in pkt["flags"]))
        ref = subprocess.check_output([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1", "-i", self.src,
            "-map", f"0:{stream}", "-fps_mode", "passthrough", "-threads", "1",
            "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"], timeout=60)
        self.assertEqual(len(ref), count*size)
        self.assertEqual(hashes(self.dst.read_bytes(), width, height), hashes(ref, width, height))
        self.dst.unlink()
        return records

    @unittest.skipUnless(os.environ.get("RATTLE_FIXTURES"), "enable FFmpeg comparisons")
    def test_two_videos(self):
        # Generate the second stream without x264. Crop the last eight rows
        # of a 40x23 macroblock grid after reconstructing its skipped pictures.
        count = 40*23
        _, _, pps, idr = frame(40, 23, [pattern(i+1) for i in range(count)]).split(START)
        sps = sequence(poc=2, columns=40, rows=23, crop=(0, 0, 0, 4))
        # Use the three-byte slice start code so the muxer does not append
        # an extra zero to the PPS in the avcC configuration record.
        stream = START + sps + START + pps + START[1:] + idr
        stream += START + p_slice(ue(count)) + START + p_slice(ue(count), 2)
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi",
            "-i", "testsrc2=s=160x96:r=25:d=0.32", "-r", "25", "-f", "h264", "-i", "-",
            "-map", "0:v", "-map", "1:v", "-c:v:0", "libx264", "-profile:v:0", "baseline",
            "-refs:v:0", "1", "-threads:v:0", "1", "-bf:v:0", "0",
            "-filter:v:0", "setpts=PTS+trunc(N/2)", "-fps_mode:v:0", "vfr",
            "-frames:v:0", "7", "-bsf:v:0", "setts=duration=1",
            "-c:v:1", "copy", "-bsf:v:1", "extract_extradata=remove=1", self.src],
            input=stream, check=True, timeout=30)
        first = self.compare(0, 160, 96, 7)
        self.assertGreater(len({r["duration"] for r in first}), 1)
        self.compare(1, 640, 360, 3)

    @unittest.skipUnless(os.environ.get("RATTLE_FIXTURES"), "enable FFmpeg comparisons")
    def test_generated(self):
        audio = Path(os.environ["RATTLE_FIXTURES"]) / "audio-front.mp4"
        for source_name, w, h, n, slices, index in [
                ("testsrc2", 318, 182, 17, 3, 1), ("smptebars", 1280, 720, 8, 2, 0),
                ("testsrc2", 1920, 1080, 5, 4, 0)]:
            with self.subTest(size=(w, h)):
                maps = ["-i", audio, "-map", "1:a", "-map", "0:v", "-c:a", "copy"] if index else []
                subprocess.run([
                    "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi",
                    "-i", f"{source_name}=s={w}x{h}:r=30000/1001", *maps,
                    "-frames:v", str(n), "-c:v", "libx264", "-threads:v", "1",
                    "-profile:v", "baseline", "-refs", "1", "-bf", "0", "-g", "8",
                    "-sc_threshold", "0", "-video_track_timescale", "90000",
                    "-x264-params", f"slices={slices}", self.src], check=True, timeout=30)
                self.compare(index, w, h, n)


if __name__ == "__main__":
    Decode.exe = Path(sys.argv.pop(1)).resolve()
    unittest.main()
