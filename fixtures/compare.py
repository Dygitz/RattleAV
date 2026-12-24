"""Compare all three rattleprobe selector combinations with live ffprobe metadata."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from generate import CASES, ENTRIES, MEDIA, SNAPSHOT


SELECTORS = (("format", "streams"), ("format",), ("streams",))
MISSING = object()


def display(value):
    if value is MISSING:
        return "<missing>"
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


def differences(expected, actual, path="$"):
    """Compare JSON without treating true, 1 and 1.0 as interchangeable."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(expected.keys() | actual.keys()):
            yield from differences(expected.get(key, MISSING), actual.get(key, MISSING),
                                   f"{path}.{key}")
    elif isinstance(expected, list) and isinstance(actual, list):
        for index in range(max(len(expected), len(actual))):
            left = expected[index] if index < len(expected) else MISSING
            right = actual[index] if index < len(actual) else MISSING
            yield from differences(left, right, f"{path}[{index}]")
    elif type(expected) is not type(actual) or expected != actual:
        yield f"{path}: expected {display(expected)}, actual {display(actual)}"


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def invalid_constant(token):
    raise ValueError(f"invalid JSON number {token}")


def parse(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                      parse_constant=invalid_constant)


def run(command):
    # Both binaries see the exact same basename from the same directory.
    return subprocess.run(command, cwd=MEDIA, capture_output=True, timeout=15)


def reference(name, case):
    result = run(["ffprobe", "-v", "error", "-show_entries", ENTRIES, "-of", "json", name])
    if result.returncode < 0:
        raise ValueError(f"ffprobe terminated by signal {-result.returncode}")
    if case["exit"]:
        # ffprobe may accept a fragment or return zero streams for a truncated movie.
        # Neither result defines the error contract of rattleprobe.
        return None
    if result.returncode or result.stderr:
        raise ValueError(f"ffprobe exit {result.returncode}, stderr {result.stderr!r}")
    data = parse(result.stdout)
    if not isinstance(data, dict):
        raise ValueError(f"ffprobe expected a JSON object, actual {display(data)}")
    # -show_entries selects the agreed fields. Discard ffprobe's unrelated
    # top-level sections only. Missing fields must survive as differences.
    return {key: data[key] for key in ("format", "streams") if key in data}


def check_output(result, case, expected):
    if result.returncode != case["exit"]:
        yield f"exit: expected {case['exit']}, actual {result.returncode}, stderr {result.stderr!r}"
        return
    if case["exit"]:
        if result.stdout:
            yield f"stdout: expected empty, actual {result.stdout!r}"
        prefix = case["stderr_prefix"] + " "
        diagnostic = result.stderr.decode("utf-8")
        if (not diagnostic.startswith(prefix) or not diagnostic[len(prefix):].strip()
                or not diagnostic.endswith("\n") or diagnostic.count("\n") != 1
                or "\r" in diagnostic):
            yield f"stderr: expected one line starting {prefix!r}, actual {diagnostic!r}"
        return
    if result.stderr:
        yield f"stderr: expected empty, actual {result.stderr!r}"
    if not result.stdout.endswith(b"\n"):
        yield "stdout: expected newline after JSON, actual newline missing"
    yield from differences(expected, parse(result.stdout))


def compare(binary, name, case):
    if not (MEDIA / name).is_file():
        raise ValueError("missing fixture, run python3 fixtures/generate.py first")
    live = reference(name, case)
    if live is not None:
        for diff in differences(case["stdout"], live):
            yield f"ffprobe vs snapshot {diff}"
    for keys in SELECTORS:
        flags = ["-show_" + key for key in keys]
        expected = {key: live[key] for key in keys if live is not None and key in live}
        result = run([binary, "-v", "error", *flags, "-of", "json", name])
        try:
            for diff in check_output(result, case, expected):
                yield f"{' '.join(flags)} {diff}"
        except ValueError as error:
            yield f"{' '.join(flags)} invalid output: {error}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, help="path to the built rattleprobe executable")
    args = parser.parse_args()
    binary = args.binary.resolve()
    if not binary.is_file():
        parser.error(f"missing executable {binary}")
    cases = parse(SNAPSHOT.read_bytes())["cases"]
    if cases.keys() != set(CASES) | {"truncated.mp4"}:
        parser.error("expected.json must cover the entire generated corpus")
    failed = False
    for name, case in cases.items():
        try:
            for diff in compare(binary, name, case):
                print(f"{name}: {diff}", file=sys.stderr)
                failed = True
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            print(f"{name}: {error}", file=sys.stderr)
            failed = True
    if failed:
        return 1
    print(f"Checked {len(cases)} fixtures and {len(cases) * len(SELECTORS)} rattleprobe runs.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
