"""Check MP4 AAC extraction against independent media durations and decoded PCM."""
import json
from math import log10, sin, tau
import os
from pathlib import Path
import resource
import signal
from struct import iter_unpack, pack
import subprocess
import sys
import tempfile
import unittest
import wave

from writer.inputs import asc, box, entry, esds, mapping, offsets, pair, rows, sizes
from movie_cases import timed, track
from sample_cases import media

# One single-channel element, global gain 100, long sine window,
# max_sfb = 0, no predictor or other tools, then ID_END.
ZERO = bytes.fromhex("00 c8 00 07")


def movie(durations=(1024, 1024, 371), edits=(), *, packets=None, duration=None,
          scale=44100, track_ticks=None, wide=False, extra=b"", clock=44100):
    if packets is None:
        packets = [ZERO] * len(durations)
    if duration is None:
        duration = sum(durations)
    if track_ticks is None:
        track_ticks = sum(n for n, _ in edits) if edits else (duration*scale + clock//2)//clock
    elst = b""
    if edits:
        values = [(n, at, 1 << 16) for n, at in edits]
        elst = box(b"edts", rows(b"elst", values, "QqI" if wide else "IiI", int(wide) << 24))
    desc = entry(b"mp4a", box(b"esds", esds(asc())))
    stts = rows(b"stts", [(1, d) for d in durations], "II")
    chunks = mapping((1, len(packets), 1)) + sizes(*map(len, packets)) + offsets(8)
    audio = track(3, b"soun", minf=media(desc, extra=chunks+stts+extra),
                  scale=clock, duration=duration, edts=elst, version=int(wide),
                  track_duration=track_ticks)
    return box(b"mdat", b"".join(packets)) + box(b"moov", timed(b"mvhd", int(wide), scale, track_ticks) + audio)


def limit():
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (512, 512))


class Extract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "source.mp4"
        self.dst = self.root / "output audio.wav"

    def invoke(self, code=0, index=0, **opts):
        command = [self.exe, "-i", self.src, "-map", f"0:{index}", "-c", "pcm_s16le", self.dst]
        r = subprocess.run(command, capture_output=True, timeout=30, env={"PATH": ""}, **opts)
        self.assertEqual(r.returncode, code, r)
        self.assertEqual(r.stdout, b"")
        self.assertEqual(bool(r.stderr), bool(code), r)
        if code:
            self.assertEqual(list(self.root.iterdir()), [self.src])

    def read(self, count, rate=44100, channels=1):
        self.assertEqual(self.dst.stat().st_size, 44 + count*2*channels)
        with wave.open(str(self.dst), "rb") as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()),
                             (channels, 2, rate, count))
            return w.readframes(count+1)

    def test_timeline(self):
        for data, count in (
            (movie(), 2419),
            (movie(edits=[(1395, 1024)]), 1395),
            (movie(edits=[(1024, 500)]), 1024),
            (movie(edits=[(65, -1), (1001, 1211)], wide=True), 1066),
            # 1395 samples at 44100 Hz round up to 32 ms on the movie clock.
            (movie(edits=[(32, 1024)], scale=1000), 1395),
            # 1425 samples round down to 32 ms. Keep all 1425.
            (movie((1024, 1024, 401), [(32, 1024)], scale=1000, track_ticks=33), 1425),
            # FFmpeg can round a 32.88 ms segment down to 32 ms in the edit.
            (movie((1024, 1024, 426), [(32, 1024)], scale=1000, track_ticks=33), 1450),
            # An exact endpoint with no rounding.
            (movie((1024, 1024, 299), [(30, 1024)], scale=1000), 1323),
        ):
            with self.subTest(count=count):
                self.src.write_bytes(data)
                self.invoke()
                self.assertEqual(self.read(count), bytes(2 * count))
                self.dst.unlink()

    def test_reject(self):
        for data, code in (
            (movie((1024, 5, 1024)), 4),
            (movie((1024, 1025)), 4),
            (movie((1024, 0)), 4),
            (movie(duration=2418), 4),
            (movie(duration=2420), 4),
            (movie(track_ticks=9900), 4),
            (movie(edits=[(0, 0)]), 4),
            (movie(edits=[(1, 2419)]), 4),
            (movie(edits=[(1024, 1024), (5, 10)]), 5),
            (movie(edits=[(1400, 1024)]), 4),
            (movie((1024, 1024, 299), [(31, 1024)], scale=1000), 4),
            (movie(edits=[(31, 1024)], scale=1000), 5),
            (movie(clock=48000), 5),
            (movie(extra=rows(b"ctts", [(3, 1)], "II")), 5),
            # Count the empty edit against the RIFF size limit before writing.
            (movie(edits=[(2**31, -1), (1, 0)], wide=True), 5),
            # Corrupt final sample even though its PCM is outside the edit.
            (movie(edits=[(5, 0)], packets=[ZERO, ZERO, b"\0"]), 4),
        ):
            with self.subTest(code=code):
                self.src.write_bytes(data)
                self.invoke(code)

    def test_selection_and_publication(self):
        self.src.write_bytes(pair())
        self.invoke(2, index=2)
        self.invoke(5, index=1)
        self.src.write_bytes(movie())
        self.invoke(3, preexec_fn=limit)
        self.dst.write_bytes(b"existing")
        r = subprocess.run([self.exe, "-i", self.src, "-map", "0:0", "-c", "pcm_s16le", self.dst],
                           timeout=10, capture_output=True)
        self.assertEqual(r.returncode, 3)
        self.assertEqual(self.dst.read_bytes(), b"existing")

    @unittest.skipUnless(os.environ.get("RATTLE_FIXTURES"), "enable independent decoding checks")
    def test_encoder_defaults(self):
        # Keep the default AAC encoder tools, including noise substitution.
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi",
                        "-i", "sine=frequency=440:sample_rate=48000:duration=0.25",
                        "-c:a", "aac", self.src], check=True, timeout=20)
        ref = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror",
            "-i", self.src, "-f", "s16le", "-"], timeout=20)
        self.invoke()
        self.compare(self.read(12000, 48000, 1), ref[:24000])

    @unittest.skipUnless(os.environ.get("RATTLE_FIXTURES"), "enable independent decoding checks")
    def test_generated(self):
        # The original PCM lengths supply the reference timeline independently
        # of the rounded movie clock, decoder priming and last access unit.
        for rate, count, channels in [(44100, 12345, 1), (48000, 17024, 2)]:
            with self.subTest(rate=rate):
                source = b"".join(pack("<h", round(18000*sin(tau*freq*n/rate)))
                                  for n in range(count) for freq in (440, 653)[:channels])
                subprocess.run([
                    "ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(rate),
                    "-ac", str(channels), "-i", "-", "-f", "lavfi", "-i",
                    f"anullsrc=r={rate}:cl=mono:d=0.1", "-map", "1:a", "-map", "0:a",
                    "-c:a", "aac", "-aac_tns", "0", "-aac_pns", "0", "-aac_is", "0",
                    "-b:a", "128k", self.src], input=source, timeout=30, check=True)
                # Bypass MP4 edits entirely. The encoder inserts 1024 priming frames.
                raw = subprocess.check_output([
                    "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-ignore_editlist", "1",
                    "-i", self.src, "-map", "0:1", "-f", "s16le", "-"], timeout=30)
                ref = raw[1024*channels*2:(1024+count)*channels*2]
                self.assertEqual(len(ref), count*channels*2)
                self.invoke(index=1)
                self.compare(self.read(count, rate, channels), ref)
                self.dst.unlink()
                if channels == 1:
                    # Rewrap the same compressed packets independently with a
                    # 5 ms gap and a trim that cuts through two access units.
                    meta = json.loads(subprocess.check_output([
                        "ffprobe", "-v", "error", "-select_streams", "1", "-ignore_editlist", "1",
                        "-show_entries", "packet=pos,size", "-of", "json", self.src], timeout=20))
                    data = self.src.read_bytes()
                    packets = []
                    for packet in meta["packets"]:
                        start, size = int(packet["pos"]), int(packet["size"])
                        packets.append(data[start:start+size])
                    self.src.write_bytes(movie([1024]*len(packets), [(5, -1), (100, 1107)],
                                               packets=packets, scale=1000))
                    self.invoke()
                    got = self.read(221+4410)
                    self.dst.unlink()
                    self.assertEqual(got[:2*221], bytes(2*221))
                    self.compare(got[2*221:], raw[2*1107:2*(1107+4410)])

    def compare(self, got, ref):
        self.assertEqual(len(got), len(ref))
        energy = error = worst = 0
        for (x,), (y,) in zip(iter_unpack("<h", ref), iter_unpack("<h", got)):
            energy += x*x
            error += (x-y)**2
            worst = max(worst, abs(x-y))
        self.assertGreater(energy, 0)
        snr = 10*log10(energy/error) if error else float("inf")
        self.assertLessEqual(worst, 2)
        self.assertGreaterEqual(snr, 75)
        print(f"{len(ref)//2} samples, maximum error {worst}, SNR {snr:.2f} dB")


if __name__ == "__main__":
    Extract.exe = Path(sys.argv.pop(1)).resolve()
    unittest.main()
