"""Exercise the real rattleprobe binary on synthetic EBML and FFmpeg WebM files."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest


def size(n, width=0):
    width = width or next(k for k in range(1, 9) if n < (1 << (7 * k)) - 1)
    return ((1 << (7 * width)) | n).to_bytes(width, "big")


def item(tag, data, width=0):
    return bytes.fromhex(tag) + size(len(data), width) + data


def uint(tag, n):
    return item(tag, n.to_bytes(max(1, (n.bit_length() + 7) // 8), "big"))


def header(doc=b"webm", extra=b""):
    return item("1a45dfa3", uint("4286", 1) + uint("42f7", 1) + uint("42f2", 4)
                + uint("42f3", 8) + item("4282", doc) + uint("4287", 4) + uint("4285", 2) + extra)


def video(number=513, codec=b"V_VP9", extra=b"", width=321):
    dimensions = uint("b0", width) + uint("ba", 179)
    return item("ae", uint("d7", number) + uint("73c5", number + 100) + uint("83", 1)
                + item("86", codec) + item("e0", dimensions) + extra)


def audio(channels=2, declared=2, mapping=0):
    private = b"OpusHead" + struct.pack("<BBHIhB", 1, channels, 312, 48000, 0, mapping)
    desc = uint("9f", declared) + item("b5", struct.pack(">f", 48000))
    return item("ae", uint("d7", 7) + uint("73c5", 70) + uint("83", 2)
                + item("86", b"A_OPUS") + item("63a2", private) + item("e1", desc))


INFO = item("1549a966", uint("2ad7b1", 1000000))
CLUSTER = item("1f43b675", uint("e7", 0))
TRACKS = item("1654ae6b", video() + audio())


def webm(tracks=TRACKS, info=INFO, cluster=CLUSTER, width=0, extra=b""):
    return header() + item("18538067", info + tracks + extra + cluster, width)


BOTH = ("-show_format", "-show_streams")


class WebM(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Deliberately misleading extension. Inspection dispatches on the signature.
        self.path = Path(tmp.name) / 'input "β".mp4'

    def invoke(self, *args):
        return subprocess.run([self.binary, "-v", "error", "-of", "json", *args, self.path],
                              capture_output=True, env={"PATH": ""}, timeout=5)

    def inspect(self, *args):
        result = self.invoke(*args)
        self.assertEqual((result.returncode, result.stderr), (0, b""), result)
        return json.loads(result.stdout)

    def reject(self, data, code, args=BOTH):
        self.path.write_bytes(data)
        result = self.invoke(*args)
        self.assertEqual((result.returncode, result.stdout), (code, b""), result)
        self.assertTrue(result.stderr.startswith({4: b"rattleprobe: malformed:",
                                                 5: b"rattleprobe: unsupported:"}[code]), result)

    def test_sizes_order_scale_and_selectors(self):
        for width in range(1, 9):
            with self.subTest(width=width):
                self.path.write_bytes(webm(width=width, extra=item("ec", b"", width)))
                report = self.inspect(*BOTH)
                self.assertEqual(report["streams"], [
                    dict(index=0, id="0x201", codec_type="video", codec_name="vp9", width=321,
                         height=179, time_base="1/1000"),
                    dict(index=1, id="0x7", codec_type="audio", codec_name="opus",
                         sample_rate="48000", channels=2, time_base="1/1000")])
                self.assertEqual(report["format"], dict(filename=str(self.path), nb_streams=2,
                                                        format_name="matroska,webm"))
        for section in ("streams", "format"):
            self.assertEqual(self.inspect("-show_" + section), {section: report[section]})
        for info, clock in [(b"", "1/1000"), (uint("2ad7b1", 125000), "1/8000")]:
            self.path.write_bytes(webm(info=item("1549a966", info)))
            self.assertEqual([s["time_base"] for s in self.inspect(*BOTH)["streams"]], [clock] * 2)

    def test_bounds(self):
        blob = webm()
        for end in range(8, len(blob)):
            with self.subTest(end=end):
                self.reject(blob[:end], 4)
        for bad in [b"\x00", b"\xec\x00", b"\xec\x82\xff", b"\x40", b"\xff\x80",
                    b"\xec\x01" + b"\xff" * 6 + b"\xfe"]:
            with self.subTest(bad=bad):
                self.reject(webm(cluster=CLUSTER + bad), 4)
        for bad in [webm(info=INFO * 2), webm(tracks=TRACKS * 2), webm(info=item("1549a966", uint("2ad7b1", 0))),
                    webm(tracks=item("1654ae6b", video() * 2)), webm(tracks=item("1654ae6b", video(0))),
                    webm(tracks=item("1654ae6b", video(width=0))),
                    webm(tracks=item("1654ae6b", audio(channels=1, declared=2))),
                    webm(tracks=item("1654ae6b", video(extra=uint("d7", 6)))),
                    webm(tracks=item("1654ae6b", b"\xae\x82\xd7\x81"))]:
            with self.subTest(bad=bad):
                self.reject(bad, 4)

    def test_sparse_cluster(self):
        # Skip a 5 GiB Cluster body, then inspect metadata that follows it.
        # The intentionally empty media bytes must never become an allocation.
        n = 5 * 1024**3
        cluster = bytes.fromhex("1f43b675") + size(n)
        segment = bytes.fromhex("18538067") + size(len(INFO + TRACKS + cluster) + n + 2)
        with self.path.open("wb") as file:
            file.write(header() + segment + INFO + TRACKS + cluster)
            file.seek(n, 1)
            file.write(item("ec", b""))
        self.assertEqual(self.inspect("-show_format")["format"]["nb_streams"], 2)
        # A hidden malformed sibling after the skipped bytes must still fail.
        with self.path.open("r+b") as file:
            file.seek(-1, 2)
            file.write(b"\x81")
        result = self.invoke("-show_streams")
        self.assertEqual((result.returncode, result.stdout), (4, b""))

    def test_element_budget(self):
        self.reject(webm(extra=item("ec", b"") * 65536), 5)

    def test_unsupported(self):
        for width in range(1, 9):
            unknown = ((1 << (7 * width + 1)) - 1).to_bytes(width, "big")
            self.reject(header() + bytes.fromhex("18538067") + unknown + INFO + TRACKS + CLUSTER, 5)
        self.reject(webm(info=item("1549a966", uint("2ad7b1", 3000000))), 5)
        self.reject(webm(tracks=item("1654ae6b", b"".join(video(i) for i in range(1, 66)))), 5)
        self.reject(webm(cluster=bytes.fromhex("1f43b675ff")), 5)
        self.reject(header(b"matroska") + webm()[len(header()):], 5)
        for track in [video(codec=b"V_VP8"), video(extra=item("6d80", b"")),
                      video(extra=item("23314f", struct.pack(">d", 2.0))), audio(mapping=1)]:
            with self.subTest(track=track):
                # A successful first track must not leak when the second is unsupported.
                self.reject(webm(tracks=item("1654ae6b", video(2) + track)), 5, ("-show_format",))

    def test_generated(self):
        if not self.external:
            self.skipTest("enable fixtures for FFmpeg comparisons")
        for order in ("v", "a", "va", "av", "ava"):
            with self.subTest(order=order):
                path = self.path.with_suffix(".webm")
                maps = [arg for kind in order for arg in ("-map", "0:v" if kind == "v" else "1:a")]
                subprocess.run([
                    "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=size=96x64:rate=10", "-f", "lavfi", "-i",
                    "anullsrc=r=48000:cl=" + ("mono" if order == "a" else "stereo"),
                    *maps, "-t", "0.2", "-c:v", "libvpx-vp9", "-threads:v", "1",
                    "-deadline", "realtime", "-c:a", "libopus", path,
                ], check=True, timeout=30)
                self.path = path
                fields = ("format=filename,nb_streams,format_name:"
                          "stream=index,codec_name,codec_type,width,height,sample_rate,channels,time_base")
                ref = json.loads(subprocess.check_output(
                    ["ffprobe", "-v", "error", "-show_entries", fields, "-of", "json", path], timeout=10))
                result = self.inspect(*BOTH)
                # ffprobe omits TrackNumber. FFmpeg assigns 1-based numbers in map order.
                self.assertEqual([s.pop("id") for s in result["streams"]],
                                 [hex(i + 1) for i in range(len(order))])
                self.assertEqual(result, {k: ref[k] for k in ("format", "streams")})


if __name__ == "__main__":
    WebM.binary = Path(sys.argv.pop(1)).resolve()
    WebM.external = len(sys.argv) > 1 and not sys.argv[1].startswith("-")
    if WebM.external:
        sys.argv.pop(1)
    unittest.main()
