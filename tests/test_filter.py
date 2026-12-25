"""Filtered rawvideo through the public command, including publication and timing."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from color.check import reference as convert
from resize.check import reference as interpolate
from test_decode import small, source, movie, prefix, rows


def filtered(data, w, h, rect, size, mode=None):
    x, y, cw, ch = rect
    dw, dh = size
    area = w*h
    result = []
    for start, sub in [(0, 1), (area, 2), (area + area//4, 2)]:
        plane = bytes(data[start + (j//sub)*(w//sub) + i//sub]
                      for j in range(y, y+ch, sub) for i in range(x, x+cw, sub))
        dims = [(n + sub-1)//sub for n in (cw, ch, dw, dh)]
        result.append(bytes(interpolate(plane, *dims)))
    if mode is None:
        return b"".join(result)
    return convert(dw, dh, result, mode)[0]


class Filters(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name) / "in.mp4"
        self.dst = Path(tmp.name) / "output"
        self.src.write_bytes(small())

    def invoke(self, options, code=0, index=0):
        cmd = [self.exe, "-i", self.src, "-map", f"0:{index}", "-c", "rawvideo",
               *options, self.dst]
        result = subprocess.run(cmd, capture_output=True, timeout=30, env={"PATH": ""})
        self.assertEqual(result.returncode, code, result)
        records = [json.loads(line) for line in result.stdout.splitlines()]
        if code:
            self.assertTrue(result.stderr)
            self.assertFalse(self.dst.exists())
            return b"", records
        data = self.dst.read_bytes()
        self.dst.unlink()
        return data, records

    def test_reject_before_output(self):
        for args in ["-crop 1:0:2:2", "-crop 0:1:2:2", "-crop 2:0:15:2", "-crop 0:0:0:1",
                     "-crop 0:0:4", "-scale +2:8", "-scale 1:0", "-scale 2:2 -scale 4:4",
                     "-rgb bt709:limited", "-rgb auto:full:left", "-rgb bt601:full:unknown",
                     "-rgb bt601:auto:left", "-scalar", "-scale 4:4 -rgb bt709:limited:left",
                     "-scale 7:4 -rgb bt709:full:center",
                     "-crop 0:0:9:8 -scale 4:4 -rgb bt601:full:center",
                     "-scale 18446744073709551616:2", "-scale 8:8 -scalar -scalar"]:
            with self.subTest(args=args):
                self.assertEqual(self.invoke(args.split(), 2)[1], [])
        for size in ("4096:4096", "1:4097", "18446744073709551615:8"):
            self.assertEqual(self.invoke(["-scale", size], 5)[1], [])
        self.src.write_bytes(small(5, broken=True))
        self.assertEqual(len(self.invoke(["-scale", "8:8"], 4)[1]), 4)

    def test_timing_and_layout(self):
        offsets = rows(b"ctts", [(1, -2), (1, 5)], "Ii", full=1 << 24)
        self.src.write_bytes(small(extra=offsets))
        raw, original = self.invoke([])
        for options, rect, size, mode in [
            ("-crop 14:14:1:1", (14, 14, 1, 1), (1, 1), None),
            ("-scale 25:9", (0, 0, 16, 16), (25, 9), None),
            ("-rgb bt601:full:left", (0, 0, 16, 16), (16, 16), 6),
            ("-crop 2:4:11:7 -rgb bt709:limited:center", (2, 4, 11, 7), (11, 7), 1),
            ("-rgb bt601:limited:left -scale 16:6", (0, 0, 16, 16), (16, 6), 4),
            ("-crop 2:2:14:14 -scale 7:7", (2, 2, 14, 14), (7, 7), None),
        ]:
            with self.subTest(options=options):
                data, records = self.invoke(options.split())
                expected = [filtered(raw[i:i+384], 16, 16, rect, size, mode)
                            for i in range(0, len(raw), 384)]
                self.assertEqual(data, b"".join(expected))
                self.assertEqual(len(records), len(original))
                for i, rec in enumerate(records):
                    fields = dict(pix_fmt="yuv420p")
                    if mode is not None:
                        fields.update(pix_fmt="rgb24", source_matrix="bt709" if mode & 1 else "bt601",
                                      source_range="full" if mode & 2 else "limited",
                                      source_siting="left" if mode & 4 else "center")
                    n = len(expected[i])
                    self.assertEqual(rec, dict(original[i], width=size[0], height=size[1],
                                               bytes=n, offset=n*i, **fields))

    def test_all_simd_tails(self):
        config, idr, _ = source(9, 2)
        self.src.write_bytes(movie(prefix(idr), config=config))
        raw, _ = self.invoke([])
        # Chroma outputs cover all 16 remainders after a full vector.
        # Each input row has a prefix and suffix outside the crop.
        for width in range(32, 64, 2):
            opts = ["-crop", f"2:4:{2*width}:24", "-scale", f"{width}:12"]
            fast = self.invoke(opts)
            self.assertEqual(fast, self.invoke([*opts, "-scalar"]))
            self.assertEqual(fast[0], filtered(raw, 144, 32, (2, 4, 2*width, 24), (width, 12)))

    @unittest.skipUnless(os.environ.get("RATTLE_FIXTURES"), "enable FFmpeg comparisons")
    def test_sequence(self):
        audio = Path(os.environ["RATTLE_FIXTURES"]) / "audio-front.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
            "testsrc2=s=158x94:r=30000/1001", "-i", audio, "-map", "1:a", "-map", "0:v",
            "-c:a", "copy", "-frames:v", "9", "-c:v", "libx264", "-threads:v", "1",
            "-profile:v", "baseline", "-refs", "1", "-bf", "0", "-g", "5", "-sc_threshold", "0",
            "-filter:v", "setpts=PTS+trunc(N/2)", "-fps_mode:v", "vfr",
            # Give the final sample a real duration in stts, including on FFmpeg 7.
            "-bsf:v", "setts=duration=1", "-video_track_timescale",
            "90000", self.src], check=True, timeout=30)
        raw = subprocess.check_output([
            "ffmpeg", "-nostdin", "-v", "error", "-i", self.src, "-map", "0:1", "-threads", "1",
            "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"], timeout=30)
        packets = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "1", "-show_packets",
            "-of", "json", self.src], timeout=30))["packets"]
        self.assertEqual(len(packets), 9)
        self.assertGreater(len({p["duration"] for p in packets}), 1)
        for w, h in [(70, 40), (46, 28)]:
            opts = ["-scale", f"{w}:{h}", "-crop", "6:8:140:80", "-rgb", "bt709:limited:center"]
            data, report = self.invoke(opts, index=1)
            self.assertEqual((data, report), self.invoke([*opts, "-scalar"], index=1))
            length = w*h*3
            self.assertEqual((len(report), len(data)), (9, 9*length))
            for i, pkt in enumerate(packets):
                r = report[i]
                self.assertEqual((r["frame"], r["stream"], r["timescale"], r["pts"], r["dts"],
                                  r["duration"], r["keyframe"], r["offset"], r["bytes"]),
                                 (i, 1, 90000, pkt["pts"], pkt["dts"], pkt["duration"],
                                  "K" in pkt["flags"], i*length, length))
                n = 158*94*3//2
                expected = filtered(raw[i*n:(i+1)*n], 158, 94, (6, 8, 140, 80), (w, h), 1)
                self.assertEqual(data[i*length:(i+1)*length], expected)


if __name__ == "__main__":
    Filters.exe = Path(sys.argv.pop(1)).resolve()
    unittest.main()
