# SPDX-License-Identifier: GPL-3.0-or-later
import unittest

from logs import format_report, parse


SAMPLE = [
    "D/IDroid: gpu calls: 19 in 1000 ms took 409.4 ms (longest 55.0); "
    "of them 19 creates and destroys, 409.4 ms; host pid 100, longest selector 0x105, 0 failed",
    "D/IDroid: calls: backboardd: 19 in 1.00 s, 409.4 ms here; "
    "1/0x105:19x409.4ms; asleep for completions: 1/0x107:1x8.0ms",
    "D/IDroid: the GPU: backboardd: 4 command buffers in 1.00 s, 84.8 ms of the GPU's time "
    "(longest 16.0); posted 19 (512 KiB): 3 render passes, 10 draws, 2 blit and "
    "0 compute encoders, 0 dispatches",
    "D/IDroid: delivery (an upper bound: a buffer split between encoders counts its later parts): "
    "backboardd: 4 completions over a 1.00 s window, the GPU ran 84.8 ms of them, each seen this "
    "long after the GPU ended it: p50 1 ms, p95 4 ms, p99 4 ms, max 55 ms, mean 5 ms",
]


class GpuLogTests(unittest.TestCase):
    def test_separates_host_calls_gpu_time_and_delivery(self):
        data = parse(SAMPLE)
        self.assertEqual(len(data["kernel_gpu_calls"]), 1)
        self.assertEqual(data["kernel_gpu_calls"][0]["host_ms"], 409.4)
        self.assertEqual(data["kernel_gpu_calls"][0]["lifecycle_count"], 19)
        self.assertEqual(data["client_calls"][0]["methods"][0]["kind"], "object_lifecycle")
        self.assertEqual(data["client_calls"][0]["methods"][1]["kind"], "completion_wait")
        self.assertEqual(data["gpu_execution"][0]["gpu_ms"], 84.8)
        self.assertEqual(data["completion_delivery"][0]["p95"], 4)
        self.assertTrue(data["completion_delivery"][0]["is_upper_bound"])

    def test_report_does_not_call_object_lifecycle_time_gpu_time(self):
        report = format_report(parse(SAMPLE))
        self.assertIn("object create/destroy calls: 409.4 ms", report)
        self.assertIn("84.8 ms GPU time", report)
        self.assertIn("do not add them", report)
        self.assertNotIn("409.4 ms GPU time", report)

    def test_ignores_unrelated_lines(self):
        data = parse(["I/ActivityManager: Start proc 123", "plain text"])
        self.assertTrue(all(not records for records in data.values()))

    def test_multiple_windows_are_preserved(self):
        data = parse(SAMPLE + SAMPLE)
        self.assertEqual(len(data["gpu_execution"]), 2)
        self.assertEqual(len(data["completion_delivery"]), 2)


if __name__ == "__main__":
    unittest.main()
