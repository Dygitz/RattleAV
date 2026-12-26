"""Check complete sample handoff, including FFmpeg slice boundary comparisons."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from writer.inputs import box, entry, header, rows, stream
from avc.check import escape, pack, picture, record, sequence, ue
from intra.inputs import se


def prefix(data, width=4):
    return len(data).to_bytes(width, "big") + data


def vcl(frame=0, *, idr=True, pic=0, pps=0, kind=None, start=0, delta=0,
        payload="1", marking=None):
    if kind is None:
        kind = 7 if idr else 5
    if marking is None:
        marking = "00" if idr else "000"
    bits = ue(start) + ue(kind) + ue(pps) + f"{frame:04b}"
    bits += (ue(pic) if idr else "") + marking + se(delta) + ue(1)
    return (b"\x65" if idr else b"\x41") + escape(pack(bits + payload + "1"))


SPS = sequence(poc=2, crop=(1, 2, 3, 4))
CONFIG = record(SPS)
IDR = prefix(vcl())
P = prefix(vcl(1, idr=False))


def movie(*samples, config=CONFIG, sync=(1,), extra=b""):
    positions = [8 + len(b"".join(samples[:i])) for i in range(len(samples))]
    table = rows(b"stss", [(i,) for i in sync], "I")
    video = stream(17, positions, [len(s) for s in samples],
                   description=entry(b"avc1", box(b"avcC", config)), extra=table + extra)
    return box(b"mdat", b"".join(samples)) + header(video)


def inspect(exe, path, failure=False):
    r = subprocess.run([exe, path], timeout=20, text=True, capture_output=True)
    assert r.returncode == int(failure), (r.returncode, r.stderr, r.stdout[:250])
    if failure:
        assert r.stderr.startswith(("Syntax(", "Malformed", "Limit")), r.stderr
    else:
        assert not r.stderr, r.stderr
    units = []
    for line in r.stdout.splitlines():
        field, *values = line.split()
        if field == "config":
            units.append({"nal": [], "slice": []})
        nums = tuple(map(int, values))
        if field in ("nal", "slice"):
            units[-1][field].append(nums)
        else:
            units[-1][field] = nums
    return units


def synthetic(exe, path):
    for width in (1, 2, 4):
        conf = record(SPS, length=251 + width)
        units = [prefix(vcl(), width)]
        units += [prefix(vcl(i % 16, idr=False), width) for i in range(1, 18)]
        units += [prefix(vcl(pic=1), width) + prefix(vcl(pic=1, start=30), width)]
        offsets = rows(b"ctts", [(len(units), 5)], "II")
        path.write_bytes(movie(*units, config=conf, sync=(1, len(units)), extra=offsets))
        out = inspect(exe, path)
        assert len(out) == len(units)
        at = 8
        for i, (u, sample) in enumerate(zip(out, units)):
            assert u["config"] == (17, 90000, 31, 0, 0, 4, width, 160, 96, 2, 6, 154, 82, 26, 0)
            key = i in (0, 18)
            assert u["packet"] == (i, i + 5, 1, int(key), at, len(sample))
            assert u["slice"][0][2:5] == (0, 0 if key else i % 16, i // 18 if key else 65536)
            at += len(sample)
        assert out[-1]["slice"][1][2:5] == (30, 0, 1)
    # Supported geometry and NAL count at their inclusive limits.
    sei = prefix(b"\x06\x05\x01\x01\x80")
    path.write_bytes(movie(sei * 255 + IDR, config=record(sequence(poc=2, columns=120, rows=68))))
    u, = inspect(exe, path)
    assert len(u["nal"]) == 256 and u["config"][7:9] == (1920, 1088)
    aud = prefix(b"\x09\x10")
    for leading in (aud + sei, sei + aud):
        path.write_bytes(movie(leading + IDR))
        assert len(inspect(exe, path)[0]["nal"]) == 3
    rejected = 0

    def reject(blob, count=0):
        nonlocal rejected
        path.write_bytes(blob)
        try:
            assert len(inspect(exe, path, True)) == count
        except AssertionError as err:
            raise AssertionError(f"rejection {rejected} failed") from err
        rejected += 1

    for bad in (sequence(77, poc=2), sequence(100, poc=2), sequence(poc=0),
                sequence(poc=2, fields=True), sequence(poc=2, columns=121),
                sequence(poc=2, rows=69), sequence(poc=2, crop=(0, 80, 0, 0))):
        reject(movie(IDR, config=record(bad)))
    for bad in (record(SPS, pps=(picture(0),)), record(SPS, pps=(picture(), picture())),
                record(SPS, length=254), record(SPS, extra=b"\x01"),
                record(SPS, pps=(b"\x68\xf0",))):
        reject(movie(IDR, config=bad))
    for n in range(1, len(CONFIG)):
        reject(movie(IDR, config=CONFIG[:n]))
    for n in range(1, len(IDR)):
        reject(movie(IDR[:n]))
    filler = prefix(b"\x0c\xff\x80")
    for valid in (filler, prefix(b"\x0c\x80")):
        path.write_bytes(movie(IDR + valid))
        assert len(inspect(exe, path)[0]["nal"]) == 2
    for bad in (filler + IDR, IDR + filler + filler, IDR + prefix(b"\x0c\x00\x80"),
                IDR + prefix(b"\x0c\xff"), IDR + prefix(b"\x2c\x80")):
        reject(movie(bad))
    for bad in (bytes(4), prefix(b"\x65"), b"\xff" * 4 + b"abc", IDR + b"\x01",
                prefix(vcl() + b"\0\0\3"), prefix(vcl() + b"\0"), prefix(vcl(payload="")),
                prefix(vcl(start=1)), prefix(vcl(1)), prefix(vcl(kind=1)), prefix(vcl(delta=26)),
                prefix(vcl(pps=1)), prefix(vcl(marking="01")), IDR + IDR,
                IDR + prefix(vcl(start=60)), IDR + prefix(vcl(start=30, pic=1)),
                IDR + prefix(vcl(start=12)) + prefix(vcl(start=11)),
                IDR + prefix(vcl(1, idr=False, start=30)), prefix(b"\xe5\xff"),
                prefix(b"\x06\x01\x04\x80") + IDR, sei, sei * 256 + IDR,
                aud + aud + IDR, IDR + aud, IDR + prefix(SPS), bytes(4_194_305)):
        reject(movie(bad))
    for bad in (prefix(sequence(poc=2)) + P, prefix(picture()) + P, P + prefix(picture()),
                P + b"\0", prefix(vcl(3, idr=False)), prefix(vcl(1, idr=False, marking="001")),
                prefix(vcl(1, idr=False, pps=2)), IDR):
        reject(movie(IDR, bad), 1)
    reject(movie(IDR, P, config=record(sequence(poc=2, refs=0))), 1)
    reject(movie(IDR, config=record(sequence(poc=2, refs=2))))
    reject(movie(P, sync=()))
    reject(movie(IDR, sync=()))
    print(f"Checked AVC length widths, crop, frame wrap, multiple slices and {rejected} rejections.")


def trace(path):
    # trace_headers numbers bits from the start of the NAL header. The decoder
    # cursor starts in the unescaped payload, eight bits later.
    run = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "info", "-i", path, "-map", "0:v",
        "-c", "copy", "-bsf:v", "trace_headers", "-f", "null", "-",
    ], capture_output=True, text=True, check=True, timeout=20)
    packets = []
    params = {}
    for line in run.stderr.splitlines():
        if "trace_headers" not in line:
            continue
        if "Packet:" in line:
            packets.append([])
        field = re.search(r"\]\s+(\d+)\s+(\w+)\s+([01]+)\s+=\s+(-?\d+)", line)
        if not field:
            continue
        at, name, code, value = field.groups()
        if not packets:
            params[name] = int(value)
        else:
            if name == "nal_unit_type":
                packets[-1].append({})
            if packets[-1]:
                nal = packets[-1][-1]
                nal[name] = int(value)
                if name in ("slice_qp_delta", "disable_deblocking_filter_idc", "slice_beta_offset_div2"):
                    nal["start_bit"] = int(at) + len(code) - 8
    return params, packets


def reference(exe, path, size, count, slices, audio):
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi",
               "-i", f"testsrc2=s={size}:r=25"]
    if audio:
        command += ["-i", audio, "-map", "1:a", "-map", "0:v", "-c:a", "copy",
                    "-movflags", "+faststart"]
    command += ["-frames:v", str(count), "-c:v", "libx264", "-threads:v", "1",
                "-profile:v", "baseline", "-refs", "1", "-bf", "0", "-sc_threshold", "0",
                "-g", "19", "-x264-params", f"slices={slices}:aud=1",
                "-video_track_timescale", "90000", path]
    subprocess.run(command, timeout=20, check=True)
    meta = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v", "-show_packets",
        "-show_entries", "stream=id,width,height,time_base,level:packet=dts,pts,duration,flags,pos,size",
        "-of", "json", path,
    ], timeout=20))
    video, = meta["streams"]
    assert video["time_base"] == "1/90000"
    params, traces = trace(path)
    out = inspect(exe, path)
    assert len(out) == len(meta["packets"]) == len(traces) == count
    data = path.read_bytes()
    for u, packet, nals in zip(out, meta["packets"], traces):
        assert u["config"] == (
            int(video["id"], 0), 90000, video["level"], params["seq_parameter_set_id"],
            params["pic_parameter_set_id"], params["log2_max_frame_num_minus4"] + 4, 4,
            16 * (params["pic_width_in_mbs_minus1"] + 1), 16 * (params["pic_height_in_map_units_minus1"] + 1),
            2 * params.get("frame_crop_left_offset", 0), 2 * params.get("frame_crop_top_offset", 0),
            video["width"], video["height"], 26 + params["pic_init_qp_minus26"],
            params["chroma_qp_index_offset"])
        pos, size = int(packet["pos"]), int(packet["size"])
        assert u["packet"] == (packet["dts"], packet["pts"], packet["duration"],
                               int("K" in packet["flags"]), pos, size)
        payload = data[pos:pos + size]
        assert len(u["nal"]) == len(nals)
        cursor = 0
        expected = []
        for n, ref in zip(u["nal"], nals):
            length = int.from_bytes(payload[cursor:cursor + 4], "big")
            start = cursor + 4
            cursor = start + length
            assert n == (start, cursor, payload[start])
            assert payload[start] & 31 == ref["nal_unit_type"]
            if ref["nal_unit_type"] in (1, 5):
                rbsp = payload[start + 1:cursor].replace(b"\x00\x00\x03", b"\x00\x00")
                end_bit = 8 * len(rbsp) - (rbsp[-1] & -rbsp[-1]).bit_length()
                expected.append((start, cursor, ref["first_mb_in_slice"], ref["frame_num"],
                                 ref.get("idr_pic_id", 65536), u["config"][13] + ref["slice_qp_delta"],
                                 ref.get("disable_deblocking_filter_idc", 0),
                                 ref.get("slice_alpha_c0_offset_div2", 0),
                                 ref.get("slice_beta_offset_div2", 0), ref["start_bit"], end_bit))
        assert cursor == size and len(expected) == slices
        assert u["slice"] == expected, (u["slice"], expected)
    print(f"{count} access units and {count * slices} slice boundaries matched ffprobe and trace_headers.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "stream.mp4"
        synthetic(sys.argv[1], target)
        if len(sys.argv) > 2:
            reference(sys.argv[1], target, "318x182", 23, 2, Path(sys.argv[2]) / "audio-front.mp4")
            reference(sys.argv[1], target, "640x360", 6, 1, None)
            reference(sys.argv[1], target, "1920x1080", 3, 3, None)
