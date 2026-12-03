from __future__ import annotations

import json
import unittest

from bilibili_drops_miner.client_parts.models import TaskProgress, TaskCheckpointProgress
from bilibili_drops_miner.gui_parts.progress_insights import ProgressInsights, insight_details


class ProgressInsightsTest(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.monitor = ProgressInsights(lambda: self.now)
        self.monitor.start()

    def sample(self, time, value=0, target=60, status=1):
        self.now = time
        self.monitor.observe([TaskProgress("task", "观看任务", status, value, target)], ["task"], 30)
        return self.monitor.snapshot()

    def test_requires_three_samples_and_one_minute(self):
        self.assertIsNone(self.sample(0, 10)["next_eta_seconds"])
        self.assertIsNone(self.sample(30, 11)["next_eta_seconds"])
        result = self.sample(60, 12)
        self.assertEqual(result["state"], "progressing")
        self.assertEqual(result["next_eta_seconds"], 1440)
        self.assertEqual(result["rows"][0]["gain"], 2)

    def test_first_response_timeout_is_not_indefinitely_waiting(self):
        self.assertEqual(self.monitor.snapshot()["state"], "waiting")
        self.now = 91
        self.assertEqual(self.monitor.snapshot()["state"], "unavailable")

    def test_tiny_delta_does_not_break_eta(self):
        self.sample(0, 0)
        self.sample(30, 0)
        result = self.sample(60, 5e-324)
        self.assertIsNone(result["next_eta_seconds"])

    def test_stall_only_with_fresh_successful_samples(self):
        for time in range(0, 301, 30):
            result = self.sample(time)
        self.assertEqual(result["state"], "stalled")
        self.assertIsNone(result["next_eta_seconds"])
        self.assertEqual(self.sample(330, 1)["state"], "progressing")

    def test_stale_and_errors_are_not_stalls(self):
        self.sample(0)
        self.now = 301
        self.assertEqual(self.monitor.snapshot()["state"], "unavailable")
        self.monitor.observe(None, ["task"], 30)
        self.assertEqual(self.monitor.snapshot()["failed_refreshes"], 1)
        result = self.sample(330)
        self.assertEqual(result["state"], "sampling")
        self.assertIsNone(result["next_eta_seconds"])

    def test_regression_and_target_change_reset_baseline(self):
        self.sample(0, 10)
        self.sample(30, 11)
        self.sample(60, 12)
        for time, value, target, resets in [(90, 0, 60, 1), (120, 2, 120, 2)]:
            result = self.sample(time, value, target)
            self.assertEqual(result["rows"][0]["gain"], 0)
            self.assertEqual(result["rows"][0]["resets"], resets)
            self.assertIsNone(result["next_eta_seconds"])

    def test_missing_response_does_not_claim_all_complete(self):
        self.monitor.observe([TaskProgress("task", "", 6, 60, 60)], ["task", "missing"], 30)
        self.assertEqual(self.monitor.snapshot()["state"], "partial")
        self.monitor.observe([], ["task"], 30)
        result = self.monitor.snapshot()
        self.assertEqual(result["state"], "partial")
        self.assertEqual(result["rows"], [])

    def test_checkpoints_and_claimed_status(self):
        task = TaskProgress("task", "parent", 6, 60, 60, [
            TaskCheckpointProgress("a", "first", 6, 0, 0),
            TaskCheckpointProgress("b", "second", 1, 5, 60),
        ])
        self.monitor.observe([task], ["task"], 30)
        result = self.monitor.snapshot()
        self.assertEqual(len(result["rows"]), 2)
        self.assertEqual(result["rows"][0]["state"], "claimed")
        self.assertNotEqual(result["state"], "complete")
        self.assertEqual(self.sample(30, 60)["state"], "complete")

    def test_invalid_numbers_and_zero_target(self):
        for value in (float("nan"), float("inf"), -1, "bad", None):
            self.assertEqual(self.sample(0, value)["state"], "partial")
        self.assertEqual(self.sample(30, 0, 0)["rows"][0]["state"], "unknown")

    def test_stop_freezes_and_restart_discards_previous_session(self):
        self.sample(0, 10)
        self.sample(30, 11)
        self.now = 60
        self.monitor.stop()
        before = self.monitor.snapshot()
        self.sample(999, 60)
        self.assertEqual(self.monitor.snapshot(), before)
        self.monitor.start()
        self.assertEqual(self.monitor.snapshot()["rows"], [])
        self.assertEqual(self.monitor.snapshot()["elapsed_seconds"], 0)

    def test_report_has_no_raw_remote_strings(self):
        secret = "SESSDATA=private; DedeUserID=42"
        self.monitor.observe([TaskProgress(secret, secret, 1, 1, 10)], [secret], 30)
        self.monitor.observe(None, [secret], 30)
        report = self.monitor.export_report()
        text = json.dumps(report, allow_nan=False)
        self.assertNotIn(secret, text)
        self.assertNotIn("name", report["rows"][0])
        self.assertEqual(report["rows"][0]["target_number"], 1)

    def test_large_interval_does_not_prematurely_stall(self):
        for time in (0, 180, 360):
            self.now = time
            self.monitor.observe([TaskProgress("task", "", 1, 0, 60)], ["task"], 180)
        self.assertEqual(self.monitor.snapshot(180)["state"], "sampling")
        self.now = 540
        self.monitor.observe([TaskProgress("task", "", 1, 0, 60)], ["task"], 180)
        self.assertEqual(self.monitor.snapshot(180)["state"], "stalled")

    def test_sample_memory_is_bounded_and_details_render(self):
        for time in range(1000):
            self.sample(time, time, 2000)
        self.assertLessEqual(len(next(iter(self.monitor.tracks.values())).samples), 60)
        self.assertIn("本观察段", insight_details(self.monitor.snapshot()))


if __name__ == "__main__":
    unittest.main()
