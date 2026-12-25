"""Check movie-time intervals and locate decoded flashes and audio impulses."""
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

from picture.inter import prefix, source, p_slice, ue
from writer.inputs import asc, box, entry, esds, mapping, offsets, rows, sizes
from movie_cases import timed, track
from sample_cases import media
from test_extract import ZERO


def nearest(x):
    return math.floor(x + Fraction(1, 2))


def synthetic(*, video_edits=(), audio_edits=(), composition=None, bad=None, scale=1001):
    cfg, idr, _ = source(1, 1)
    packets = [prefix(idr)] + [prefix(p_slice(ue(1), i)) for i in (1, 2)]
    sound = [ZERO]*5
    if bad == "video":
        packets[-1] = prefix(p_slice(ue(2), 2))
    if bad == "audio":
        sound[-1] = b"\0"
    payload = bytearray()

    def make(number, rate, desc, chunks, durations, edits, extra):
        tables = rows(b"stts", [(1, n) for n in durations], "II") + extra
        tables += mapping((1, len(chunks), 1)) + sizes(*map(len, chunks)) + offsets(8+len(payload))
        payload.extend(b"".join(chunks))
        edit = b""
        length = nearest(Fraction(sum(durations)*scale, rate))
        if edits:
            length = sum(n for n, _ in edits)
            edit = box(b"edts", rows(b"elst", [(n, t, 65536) for n, t in edits], "IiI"))
        return track(number, b"vide" if number == 2 else b"soun",
                     minf=media(desc, extra=tables), scale=rate, duration=sum(durations),
                     edts=edit, track_duration=length)

    extra = rows(b"stss", [(1,)], "I")
    if composition:
        extra += rows(b"ctts", [(1, x) for x in composition], "Ii", 1 << 24)
    v = make(2, 30000, entry(b"avc1", box(b"avcC", cfg)), packets,
             [1001, 1502, 501], video_edits, extra)
    a = make(7, 44100, entry(b"mp4a", box(b"esds", esds(asc()))), sound,
             [1024]*4+[379], audio_edits, b"")
    return box(b"mdat", payload) + box(b"moov", timed(b"mvhd", 0, scale, scale) + v + a)


def flashes(folder, src, fps, rate, delay, extra):
    # A bright frame and a single high sample at the frame's center. Use
    # exact common clocks in the muxer so the intended offset is unambiguous.
    period = Fraction(1001, fps)
    bright = (4, 23, 51)
    count = 60
    peaks = [nearest((i+delay+Fraction(1, 2))*period*rate) for i in bright]
    samples = nearest((count+delay)*period*rate) + extra
    pcm = bytearray(2*samples)
    for peak in peaks:
        struct.pack_into("<h", pcm, 2*peak, 30000)
    raw = folder/"flash.yuv"
    raw.write_bytes(b"".join(bytes([235 if i in bright else 16])*2048 + bytes([128])*1024
                             for i in range(count)))
    subprocess.run([
        "ffmpeg", "-v", "error", "-n",
        "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", "64x32", "-framerate", f"{fps}/1001",
        "-i", raw, "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "-",
        "-map", "1:a", "-map", "0:v", "-vf", f"setpts=PTS+{delay}", "-fps_mode:v", "passthrough", "-c:v", "libx264",
        "-profile:v", "baseline", "-threads:v", "1", "-g", "15", "-bf", "0", "-refs", "1",
        "-sc_threshold", "0", "-bsf:v", "setts=duration=1", "-c:a", "aac", "-aac_pns", "0", "-aac_tns", "0",
        "-movie_timescale", str(math.lcm(rate, fps)), "-video_track_timescale", str(fps), src],
        input=pcm, timeout=30, check=True)
    return count, bright, peaks, samples


class Timeline(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.src = self.folder/"input.mp4"
        self.dst = self.folder/"decoded pair"
        self.src.write_bytes(synthetic())

    def invoke(self, code=0, maps=(0, 1)):
        command = [self.exe, "-i", self.src]
        for i in maps:
            command.extend(["-map", f"0:{i}"])
        r = subprocess.run(command+["-f", "sync", self.dst], env={"PATH": ""},
                           capture_output=True, timeout=30)
        self.assertEqual(r.returncode, code, r)
        self.assertFalse(r.stdout)
        self.assertEqual(bool(r.stderr), bool(code))
        self.assertFalse(list(self.folder.glob(self.dst.name+".rattleav-*")))
        if code:
            return
        self.assertEqual({f.name for f in self.dst.iterdir()},
                         {"timeline.jsonl", "video.yuv", "audio.wav"})
        header, *rows, flush = map(json.loads, (self.dst/"timeline.jsonl").read_text().splitlines())
        self.assertEqual(header["kind"], "clock")
        self.assertEqual((header["video"], header["audio"]), maps)
        with wave.open(str(self.dst/"audio.wav")) as wav:
            self.assertEqual((wav.getframerate(), wav.getnframes(), wav.getnchannels()),
                             (header["rate"], header["audio_frames"], header["channels"]))
            audio = wav.readframes(wav.getnframes())
        video = (self.dst/"video.yuv").read_bytes()
        cursor = used = offset = index = 0
        for row in rows:
            self.assertEqual(row["start"], cursor)
            self.assertGreater(row["end"], cursor)
            self.assertEqual(row["audio_start"], used)
            end = nearest(Fraction(row["end"]*header["rate"], header["timescale"]))
            begin = nearest(Fraction(cursor*header["rate"], header["timescale"]))
            used = min(end, header["audio_frames"])
            self.assertEqual(row["audio_end"], used)
            self.assertEqual(used-row["audio_start"]+row["silence"], end-begin)
            cursor = row["end"]
            if row["kind"] == "frame":
                size = header["width"]*header["height"]*3//2
                self.assertEqual((row["frame"], row["offset"], row["bytes"]), (index, offset, size))
                offset += size
                index += 1
            else:
                self.assertEqual(row["kind"], "gap")
        self.assertEqual(len(video), offset)
        self.assertEqual(flush, dict(kind="flush", video_end=cursor, audio_start=used,
                                     audio_end=header["audio_frames"]))
        return header, rows, flush, video, audio

    def test_variable_and_short_audio(self):
        h, rows, tail, _, _ = self.invoke()
        self.assertEqual((h["timescale"], h["audio_frames"]), (30030000, 4475))
        self.assertEqual([r["end"] for r in rows], [n*1001 for n in (1001, 2503, 3004)])
        self.assertEqual(tail["audio_start"], 4416)

    def test_edits_and_preroll(self):
        # Start inside the first P picture, retain IDR prediction, then
        # end inside that same picture. Delay by one unrounded movie tick.
        self.src.write_bytes(synthetic(video_edits=[(1, -1), (23, 1100)]))
        h, (gap, item), tail, video, _ = self.invoke()
        self.assertEqual((gap["kind"], gap["end"]), ("gap", 30000))
        self.assertEqual((item["source"], item["end"], item["keyframe"]), (1, 24*30000, False))
        self.assertEqual(len(video), 384)
        self.assertLess(tail["audio_start"], h["audio_frames"])

    def test_signed_and_gaps(self):
        self.src.write_bytes(synthetic(scale=1000, composition=[-90, 90, 90],
            audio_edits=[(5, -1), (70, 1024)]))
        h, rows, tail, _, audio = self.invoke()
        self.assertEqual(h["leading_silence"], 221)
        self.assertEqual(h["audio_frames"], 221+3087)
        self.assertEqual(audio[:442], bytes(442))
        self.assertEqual([r["kind"] for r in rows], ["frame", "gap", "frame", "frame"])
        self.assertEqual([r["end"] for r in rows], [n*1000 for n in (911, 1091, 2593, 3094)])
        self.assertGreater(rows[-1]["silence"], 0)
        self.assertEqual(tail["audio_start"], tail["audio_end"])

    def test_reject(self):
        for maps, code in [((), 2), ((0,), 2), ((1, 1), 2), ((1, 0), 5), ((9, 1), 2)]:
            self.invoke(code, maps)
            self.assertFalse(self.dst.exists())
        for params, code in [({"bad": "audio"}, 4), ({"bad": "video"}, 4),
                             ({"composition": [0, -1, 0]}, 5),
                             ({"video_edits": [(1, 10000)]}, 5)]:
            self.src.write_bytes(synthetic(**params))
            self.invoke(code)
            self.assertFalse(self.dst.exists())
        self.src.write_bytes(synthetic())
        self.dst.mkdir()
        self.invoke(3)
        self.assertEqual(list(self.dst.iterdir()), [])

    def test_no_partial_publication(self):
        # Fail on the video write after the WAV and index have been staged.
        # A second writer must also leave a complete existing output untouched.
        import resource
        import signal

        def limit():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (1024, 1024))

        self.src.write_bytes(synthetic(scale=44100, audio_edits=[(10, 0)]))
        command = [self.exe, "-i", self.src, "-map", "0:0", "-map", "0:1", "-f", "sync", self.dst]
        r = subprocess.run(command, preexec_fn=limit, capture_output=True, timeout=10)
        self.assertEqual(r.returncode, 3, r)
        self.assertEqual(list(self.folder.iterdir()), [self.src])
        with subprocess.Popen(command, stderr=subprocess.PIPE) as a, \
             subprocess.Popen(command, stderr=subprocess.PIPE) as b:
            self.assertEqual(sorted([a.wait(timeout=15), b.wait(timeout=15)]), [0, 3])
        self.assertEqual(set(self.folder.iterdir()), {self.src, self.dst})
        self.assertEqual((self.dst/"video.yuv").stat().st_size, 3*384)
        self.assertEqual((self.dst/"audio.wav").stat().st_size, 44+20)
        self.assertEqual(len((self.dst/"timeline.jsonl").read_text().splitlines()), 5)

    @unittest.skipUnless(os.environ.get("RATTLE_FIXTURES"), "enable live encoder fixtures")
    def test_flash_impulse(self):
        for fps, rate, delay, extra in [(30000, 48000, 3, -509), (24000, 44100, 0, 323)]:
            with self.subTest(fps=fps):
                self.src = self.folder/f"{fps}.mp4"
                self.dst = self.folder/str(fps)
                count, bright, peaks, samples = flashes(self.folder, self.src, fps, rate, delay, extra)
                h, rows, tail, yuv, pcm = self.invoke(maps=(1, 0))
                self.assertEqual((h["rate"], h["audio_frames"]), (rate, samples))
                self.assertEqual(len(pcm), samples*2)
                frames = [r for r in rows if r["kind"] == "frame"]
                self.assertEqual(len(frames), count)
                self.assertEqual([r["frame"] for r in frames if yuv[r["offset"]] > 200], list(bright))
                for i, row in enumerate(frames):
                    self.assertEqual(Fraction(row["start"], h["timescale"]), Fraction((delay+i)*1001, fps))
                    self.assertEqual(Fraction(row["end"], h["timescale"]), Fraction((delay+i+1)*1001, fps))
                signal = [abs(x) for x, in struct.iter_unpack("<h", pcm)]
                for flash, peak in zip(bright, peaks):
                    row = frames[flash]
                    lo, hi = row["audio_start"], row["audio_end"]
                    self.assertTrue(lo <= peak < hi)
                    self.assertGreater(signal[peak], 10000)
                    self.assertEqual(max(range(lo, hi), key=signal.__getitem__), peak)
                self.assertEqual(tail["audio_end"]-tail["audio_start"], max(0, extra))
                self.assertEqual(rows[-1]["silence"], max(0, -extra))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--demo":
        dest = Path(sys.argv[2])
        if dest.exists():
            raise SystemExit("Choose a new MP4 name")
        with tempfile.TemporaryDirectory() as tmp:
            flashes(Path(tmp), dest, 30000, 48000, 3, -509)
    else:
        Timeline.exe = Path(sys.argv.pop(1)).resolve()
        unittest.main()
