"""Exercise publication, playlist demuxing and independent segment playback."""
from fractions import Fraction
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / "hls"))
from check import IDR, P, init, nal, segment


def packets(path):
    result = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_packets", "-show_data_hash", "sha256",
        "-show_entries", "stream=time_base:packet=dts,pts,duration,size,data_hash,flags",
        "-of", "json", path,
    ], timeout=20)
    data = json.loads(result)
    stream, = data["streams"]
    clock = Fraction(stream["time_base"])
    return [(p["data_hash"], int(p["size"]), p["flags"], p["dts"] * clock,
             p["pts"] * clock, p["duration"] * clock) for p in data["packets"]]


def frames(path):
    return subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
        "-i", path, "-an", "-fps_mode", "passthrough", "-threads", "1",
        "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"
    ], timeout=20)


def limit_size():
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (4096, 4096))


class HLS(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "source.mp4"
        self.dest = self.root / "new presentation"
        self.parts = [segment(7, 0), segment(8, 1, payload=nal(b"\x06" + bytes(70000)) + IDR)]
        self.source.write_bytes(init() + b"".join(self.parts))
        self.args = [self.exe, "-i", self.source, "-c", "copy", "-f", "hls", self.dest]

    def run_cli(self, code=0, args=None, **kwargs):
        p = subprocess.run(args or self.args, capture_output=True, timeout=10,
                           env={"PATH": ""}, **kwargs)
        self.assertEqual(p.returncode, code, p)
        self.assertEqual(p.stdout, b"")
        self.assertEqual(bool(p.stderr), bool(code))

    def test_publish(self):
        self.run_cli(0, self.args[:-1] + [str(self.dest) + "/"])
        self.assertEqual({p.name for p in self.dest.iterdir()},
                         {"init.mp4", "seg-7.m4s", "seg-8.m4s", "index.m3u8"})
        self.assertEqual((self.dest / "init.mp4").read_bytes(), init())
        for seq, part in enumerate(self.parts, 7):
            self.assertEqual((self.dest / f"seg-{seq}.m4s").read_bytes(), part)
        self.run_cli(3)
        self.assertEqual(set(self.root.iterdir()), {self.source, self.dest})

    def test_failures(self):
        self.run_cli(2, self.args[:-1])
        self.run_cli(5, self.args[:-1] + ["https://example.invalid/"])
        self.run_cli(3, preexec_fn=limit_size)
        self.source.write_bytes(init() + self.parts[0] + segment(8, 1, payload=P))
        self.run_cli(5)
        self.source.write_bytes(self.source.read_bytes()[:-1])
        self.run_cli(4)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_no_replace(self):
        self.dest.mkdir()
        self.run_cli(3)
        self.assertEqual(list(self.dest.iterdir()), [])
        self.dest.rmdir()
        self.dest.symlink_to(self.root / "missing")
        self.run_cli(3)
        self.assertTrue(self.dest.is_symlink())
        self.dest.unlink()
        with subprocess.Popen(self.args, stderr=subprocess.PIPE) as p, \
             subprocess.Popen(self.args, stderr=subprocess.PIPE) as q:
            self.assertEqual(sorted([p.wait(timeout=10), q.wait(timeout=10)]), [0, 3])
        self.assertEqual(set(self.root.iterdir()), {self.source, self.dest})
        self.assertEqual((self.dest / "seg-8.m4s").read_bytes(), self.parts[1])

    def test_playback(self):
        if not os.environ.get("RATTLE_FIXTURES"):
            self.skipTest("enable fixtures for HLS playback")
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
            "testsrc2=s=320x180:r=30000/1001", "-frames:v", "119", "-threads:v", "1",
            "-c:v", "libx264", "-crf", "12", "-bf", "0", "-g", "37", "-sc_threshold", "0",
            "-video_track_timescale", "30000", "-fragment_index", "17",
            "-movflags", "+empty_moov+default_base_moof+frag_keyframe", self.source
        ], check=True, timeout=30)
        self.run_cli()
        index = self.dest / "index.m3u8"
        original = packets(self.source)
        self.assertEqual(len(original), 119)
        self.assertEqual(packets(index), original)
        decoded = frames(self.source)
        self.assertEqual(len(decoded), 119 * 320 * 180 * 3 // 2)
        self.assertEqual(frames(index), decoded)
        lines = index.read_text().splitlines()
        self.assertIn("#EXT-X-TARGETDURATION:2", lines)
        self.assertIn("#EXT-X-MEDIA-SEQUENCE:17", lines)
        names = [s for s in lines if not s.startswith("#")]
        self.assertEqual(names, [f"seg-{n}.m4s" for n in range(17, 21)])
        durations = [Fraction(s[8:-1]) for s in lines if s.startswith("#EXTINF:")]
        self.assertEqual(len(durations), 4)
        header = (self.dest / "init.mp4").read_bytes()
        elapsed = Fraction(0)
        rebuilt = bytearray()
        for i, name in enumerate(names):
            # Start a fresh decoder with only the map and one fragment.
            standalone = self.root / "part.mp4"
            standalone.write_bytes(header + (self.dest / name).read_bytes())
            group = packets(standalone)
            self.assertEqual(group, original[37*i:37*(i+1)])
            self.assertIn("K", group[0][2])
            elapsed += durations[i]
            end = group[-1][3] + group[-1][5]
            self.assertLessEqual(abs(elapsed - end), Fraction(1, 2000000))
            rebuilt.extend(frames(standalone))
        self.assertEqual(rebuilt, decoded)


if __name__ == "__main__":
    HLS.exe = Path(sys.argv.pop(1)).resolve()
    unittest.main()
