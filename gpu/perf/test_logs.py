# SPDX-License-Identifier: GPL-3.0-or-later
import unittest

from logs import format_report, parse


SAMPLE = [
    "D/IDroid: gpu calls: 19 in 1000 ms took 409.4 ms (longest 55.0); "
    "of them 19 creates and destroys, 409.4 ms; host pid 100, longest selector 0x105, 0 failed",
    "D/IDroid: calls: backboardd: 19 in 1.00 s, 409.4 ms here; "
    "1/0x105:19x409.4ms; submits by type 525:11 529:2 531:6; "
    "asleep for completions: 1/0x107:1x8.0ms",
    "D/IDroid: the GPU: backboardd: 4 command buffers in 1.00 s, 84.8 ms of the GPU's time "
    "(longest 16.0); posted 19 (512 KiB): 3 render passes, 10 draws, 2 blit and "
    "0 compute encoders, 0 dispatches",
    "D/IDroid: delivery (an upper bound: a buffer split between encoders counts its later parts): "
    "backboardd: 4 completions over a 1.00 s window, the GPU ran 84.8 ms of them, each seen this "
    "long after the GPU ended it: p50 1 ms, p95 4 ms, p99 4 ms, max 55 ms, mean 5 ms",
    "I reims_vgpu::graphics::answers: kept pipeline answers: 42 of earlier runs read from /data/cache/reims-vgpu/abcd",
    "D/IDroid: pipeline answers: 42 from earlier runs, 48 kept",
    "D/IDroid: pipeline answers stopped at 64 (result -1, count 0)",
    "WARN reims_vgpu::graphics::answers: a kept pipeline answer could not be written to its file: it is kept in memory alone",
    "2026-12-16T21:51:28.892740Z reims-vgpu: degradation counts: "
    "pipeline-create-replies 8462, pipeline-create-replies-over-16ms 656, "
    "pipeline-create-reply-max-ns 670349307, pipeline-create-waiting-ns 48890677681, "
    "rt-pipelines-created 295, rt-pipeline-creation-ns 48642575221, "
    "rt-translations 1574, rt-translations-loaded 158, rt-translation-ns 35918179310, "
    "rt-first-use-unfinished-waits 12, rt-first-use-unfinished-wait-ns 1439183152, "
    "rt-first-use-unfinished-wait-max-ns 307165923, rt-first-use-variant-waits 3, "
    "rt-first-use-variant-wait-ns 1548736538, rt-first-use-variant-wait-max-ns 760418846, "
    "rt-render-records-read 321, rt-render-records-stale 4, "
    "rt-render-translation-ns 2000000000, rt-fragment-lowerings 8, "
    "rt-fragment-lowering-ns 1000000000, rt-render-content-makes 10, "
    "rt-front-libraries-made 10, rt-front-libraries-found 5, "
    "rt-back-libraries-made 10, rt-back-libraries-found 4, rt-pipelines-linked 9, "
    "rt-libraries-made 20, rt-cache-bytes-written 123456, rt-cache-writes-dropped 2, "
    "rt-pipeline-caches-replaced 0, rt-pipeline-cache-writes-skipped 0, "
    "rt-pipeline-cache-looks-skipped 1, rt-creations-before-seed 3, "
    "rt-pipeline-cache-bytes-most 1146624, "
    "rt-private-pool-bytes-most-at-take 369098752, "
    "rt-texture-block-held-bytes-most 134217728, rt-private-take-bytes-most 52428800, "
    "rt-host-bytes-most 83886080, rt-copied-live-most-kib 17664, "
    "rt-shared-flushes 1651, rt-shared-flushed-bytes 1178623232, "
    "rt-shared-flush-ns 250000000, rt-shared-invalidates 8, "
    "rt-shared-invalidated-bytes 117627136, rt-shared-invalidate-ns 50000000",
]


class GpuLogTests(unittest.TestCase):
    def test_separates_host_calls_gpu_time_and_delivery(self):
        data = parse(SAMPLE)
        self.assertEqual(len(data["kernel_gpu_calls"]), 1)
        self.assertEqual(data["kernel_gpu_calls"][0]["host_ms"], 409.4)
        self.assertEqual(data["kernel_gpu_calls"][0]["lifecycle_count"], 19)
        self.assertEqual(data["client_calls"][0]["methods"][0]["kind"], "object_lifecycle")
        self.assertEqual(data["client_calls"][0]["methods"][1]["kind"], "completion_wait")
        self.assertEqual(
            data["client_calls"][0]["submits_by_type"],
            [
                {"type": 525, "name": "RENDER_PIPELINE_CREATE", "count": 11},
                {"type": 529, "name": "FENCE_CREATE", "count": 2},
                {"type": 531, "name": "LIBRARY_LOOKUP", "count": 6},
            ],
        )
        self.assertEqual(data["gpu_execution"][0]["gpu_ms"], 84.8)
        self.assertEqual(data["completion_delivery"][0]["p95"], 4)
        self.assertTrue(data["completion_delivery"][0]["is_upper_bound"])
        self.assertEqual(len(data["degradation_counts"]), 1)
        metrics = data["degradation_counts"][0]["metrics"]
        self.assertEqual(metrics["rt-pipelines-created"], 295)
        self.assertEqual(metrics["pipeline-create-replies-over-16ms"], 656)
        self.assertEqual(metrics["rt-render-records-read"], 321)
        self.assertEqual(metrics["rt-render-records-stale"], 4)
        self.assertEqual(metrics["rt-fragment-lowerings"], 8)

    def test_report_does_not_call_object_lifecycle_time_gpu_time(self):
        report = format_report(parse(SAMPLE))
        self.assertIn("object create/destroy calls: 409.4 ms", report)
        self.assertIn("84.8 ms GPU time", report)
        self.assertIn("do not add them", report)
        self.assertNotIn("409.4 ms GPU time", report)

    def test_report_separates_pipeline_creation_and_first_use_waits(self):
        report = format_report(parse(SAMPLE))
        self.assertIn("295 Vulkan pipelines created", report)
        self.assertIn("656 took at least 16 ms", report)
        self.assertIn("12 unfinished", report)
        self.assertIn("760.4 ms max", report)
        self.assertIn("1119.8 KiB", report)
        self.assertIn("321 records reused; 4 stale records", report)
        self.assertIn("render translation: 2000.0 ms", report)
        self.assertIn("8 fragment functions lowered in 1000.0 ms", report)
        self.assertIn("front libraries 10 made/5 reused", report)
        self.assertIn("runtime cache writes: 120.6 KiB; 2 writes dropped", report)
        self.assertIn("3 Vulkan pipeline creations preceded cache seeding", report)

    def test_report_separates_memory_peaks_and_cumulative_flushes(self):
        report = format_report(parse(SAMPLE))
        self.assertIn("Private pool at take high-water: 352.00 MiB", report)
        self.assertIn("Texture blocks held peak: 128.00 MiB", report)
        self.assertIn("Private blocks taken peak: 50.00 MiB", report)
        self.assertIn("Runtime host memory peak: 80.00 MiB", report)
        self.assertIn("Live copied buffers peak: 17.25 MiB", report)
        self.assertIn("Shared memory flushed (cumulative): 1124.02 MiB", report)
        self.assertIn("different scopes; do not sum", report)
        self.assertIn("can miss a texture-only peak", report)

    def test_report_breaks_out_noncoherent_shared_memory_maintenance(self):
        report = format_report(parse(SAMPLE))
        self.assertIn("1651 flush calls; 1124.02 MiB total; 697.2 KiB/call", report)
        self.assertIn("time inside flush calls: 250.0 ms (0.151 ms/call)", report)
        self.assertIn("8 invalidate calls; 112.18 MiB total; 14.02 MiB/call", report)
        self.assertIn("time inside invalidate calls: 50.0 ms (6.250 ms/call)", report)

    def test_pipeline_answer_cache_hit_and_failure_reporting(self):
        data = parse(SAMPLE)
        self.assertEqual(data["pipeline_answer_store"][0]["loaded"], 42)
        self.assertEqual(data["pipeline_answer_store"][0]["path"], "/data/cache/reims-vgpu/abcd")
        self.assertFalse(data["pipeline_answer_store"][0]["warning"])
        self.assertEqual(data["pipeline_answer_seeds"][0], {"from_earlier_runs": 42, "kept": 48})
        self.assertEqual(data["pipeline_answer_stopped"][0]["at"], 64)
        self.assertEqual(len(data["pipeline_answer_warnings"]), 1)
        report = format_report(data)
        self.assertIn("42 answers loaded from previous runs", report)
        self.assertIn("42 answers from earlier runs seeded the host table", report)
        self.assertIn("seeding stopped at 64", report)
        self.assertIn("could not be persisted", report)

    def test_pipeline_answer_store_write_warning(self):
        data = parse(["kept pipeline answers: 0 of earlier runs read from /tmp/cache (it could not be written)"])
        self.assertTrue(data["pipeline_answer_store"][0]["warning"])
        self.assertIn("store not writable", format_report(data))

    def test_ignores_unrelated_lines(self):
        data = parse(["I/ActivityManager: Start proc 123", "plain text"])
        self.assertTrue(all(not records for records in data.values()))

    def test_multiple_windows_are_preserved(self):
        data = parse(SAMPLE + SAMPLE)
        self.assertEqual(len(data["gpu_execution"]), 2)
        self.assertEqual(len(data["completion_delivery"]), 2)


if __name__ == "__main__":
    unittest.main()
