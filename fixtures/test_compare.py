"""Regression tests for strict differential checks. No media tools required."""

import copy
import json
import subprocess
import unittest
from unittest.mock import patch

import compare


def result(stdout=b"", code=0, stderr=b""):
    return subprocess.CompletedProcess([], code, stdout, stderr)


def output(obj):
    return json.dumps(obj).encode() + b"\n"


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.name = "pair-front.mp4"
        self.cases = compare.parse(compare.SNAPSHOT.read_bytes())["cases"]
        self.case = self.cases[self.name]
        self.expected = self.case["stdout"]

    def test_changed_expected_value(self):
        changed = copy.deepcopy(self.case)
        changed["stdout"]["streams"][1]["duration_ts"] += 1
        live = self.expected
        replies = [live, live, {"format": live["format"]}, {"streams": live["streams"]}]
        with patch.object(compare.Path, "is_file", return_value=True), patch.object(
                compare, "run", side_effect=[result(output(obj)) for obj in replies]):
            errors = list(compare.compare("probe", self.name, changed))
        self.assertEqual(errors, [
            "ffprobe vs snapshot $.streams[1].duration_ts: expected 48001, actual 48000",
        ])

    def test_missing_and_extra_fields(self):
        actual = copy.deepcopy(self.expected)
        del actual["streams"][0]["width"]
        actual["streams"][1]["width"] = None
        self.assertEqual(list(compare.differences(self.expected, actual)), [
            "$.streams[0].width: expected 160, actual <missing>",
            "$.streams[1].width: expected <missing>, actual null",
        ])

    def test_types_and_precision(self):
        for expected, actual in ((1, True), (1, 1.0), ("48000", 48000),
                                 ("1.000000", "1.000001"), ("0x1", "0x01")):
            with self.subTest(value=actual):
                self.assertTrue(list(compare.differences(expected, actual)))

    def test_order_and_length(self):
        streams = self.expected["streams"]
        differences = list(compare.differences(streams, streams[::-1]))
        self.assertIn('$[0].id: expected "0x1", actual "0x2"', differences)
        self.assertIn("$[1].index: expected 1, actual 0", differences)
        self.assertIn("actual <missing>", next(compare.differences(streams, streams[:1])))

    def test_success_requires_clean_output(self):
        valid = output(self.expected)
        for run in (result(valid, 1), result(valid[:-1]), result(valid, stderr=b"warning")):
            self.assertTrue(list(compare.check_output(run, self.case, self.expected)))
        for invalid in (b'{"k":1,"k":2}', b'{"k":NaN}', b'{}{}', b'\xff'):
            with self.assertRaises(ValueError):
                compare.parse(invalid)

    def test_error_status_and_diagnostics(self):
        case = self.cases["fragmented.mp4"]
        message = b"rattleprobe: unsupported: fragmented MP4\n"
        self.assertEqual(list(compare.check_output(result(b"", 5, message), case, {})), [])
        for run in (result(b"", 4, message), result(b"{}", 5, message), result(b"", 5),
                    result(b"", 5, message * 2), result(b"", 5, message.rstrip()),
                    result(b"", 5, b"rattleprobe: unsupported: \n")):
            self.assertTrue(list(compare.check_output(run, case, {})))

    def test_selector_matrix_and_reference_projection(self):
        live = {**self.expected, "programs": [], "stream_groups": []}
        fmt = {"format": self.expected["format"]}
        streams = {"streams": self.expected["streams"]}
        with patch.object(compare.Path, "is_file", return_value=True), patch.object(
                compare, "run", side_effect=[result(output(x)) for x in
                                              (live, self.expected, fmt, streams)]) as run:
            self.assertEqual(list(compare.compare("probe", self.name, self.case)), [])
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(commands[0][0], "ffprobe")
        self.assertTrue(all(cmd[-1] == self.name for cmd in commands))
        self.assertEqual([cmd[3:-3] for cmd in commands[1:]], [
            ["-show_format", "-show_streams"], ["-show_format"], ["-show_streams"],
        ])

    def test_unselected_keys_are_rejected(self):
        with patch.object(compare.Path, "is_file", return_value=True), patch.object(
                compare, "run", return_value=result(output(self.expected))):
            errors = list(compare.compare("probe", self.name, self.case))
        self.assertEqual(len(errors), 2)
        self.assertIn("-show_format $.streams: expected <missing>", errors[0])
        self.assertIn("-show_streams $.format: expected <missing>", errors[1])


if __name__ == "__main__":
    unittest.main()
