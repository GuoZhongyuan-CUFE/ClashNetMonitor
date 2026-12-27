"""Unit tests for the 5-hour quota refresh progress indicator and colored rendering."""

from __future__ import annotations

import unittest
from unittest.mock import patch

import main


BASE_NOW = 1_700_000_000.0
FIVE_HOURS = main.FIVE_HOUR_WINDOW_SECONDS


class FiveHourRefreshProgressTests(unittest.TestCase):
    def test_zero_percent_when_just_reset(self) -> None:
        result = main.calculate_five_hour_refresh_progress(
            resets_at=BASE_NOW + FIVE_HOURS,
            now=BASE_NOW,
        )
        self.assertEqual(result, 0)
        self.assertEqual(main.format_five_hour_refresh_progress(result), "0%")

    def test_sixty_percent_when_two_hours_remaining(self) -> None:
        result = main.calculate_five_hour_refresh_progress(
            resets_at=BASE_NOW + 2 * 3600,
            now=BASE_NOW,
        )
        self.assertEqual(result, 60)
        self.assertEqual(main.format_five_hour_refresh_progress(result), "60%")

    def test_hundred_percent_and_reset_transition(self) -> None:
        at_reset = main.calculate_five_hour_refresh_progress(
            resets_at=BASE_NOW,
            now=BASE_NOW,
        )
        self.assertEqual(at_reset, 100)
        self.assertEqual(main.format_five_hour_refresh_progress(at_reset), "100%")

        almost_reset = main.calculate_five_hour_refresh_progress(
            resets_at=BASE_NOW + 15,
            now=BASE_NOW,
        )
        self.assertEqual(almost_reset, 100)
        self.assertEqual(main.format_five_hour_refresh_progress(almost_reset), "100%")

        after_reset = main.calculate_five_hour_refresh_progress(
            resets_at=BASE_NOW + FIVE_HOURS,
            now=BASE_NOW,
        )
        self.assertEqual(after_reset, 0)

    def test_rounding_boundaries(self) -> None:
        # 50.5% elapsed -> half-up rounds to 51%
        half_up = main.calculate_five_hour_refresh_progress(
            resets_at=BASE_NOW + FIVE_HOURS * 0.495,
            now=BASE_NOW,
        )
        self.assertEqual(half_up, 51)

        # 50.4% elapsed -> rounds down to 50%
        round_down = main.calculate_five_hour_refresh_progress(
            resets_at=BASE_NOW + FIVE_HOURS * 0.496,
            now=BASE_NOW,
        )
        self.assertEqual(round_down, 50)

    def test_anomalous_values_return_none_and_log_warning(self) -> None:
        invalid_cases = [
            ("missing_reset_time", None, BASE_NOW, FIVE_HOURS),
            ("negative_reset_time", -1, BASE_NOW, FIVE_HOURS),
            ("zero_reset_time", 0, BASE_NOW, FIVE_HOURS),
            ("nan_reset_time", float("nan"), BASE_NOW, FIVE_HOURS),
            ("bool_reset_time", True, BASE_NOW, FIVE_HOURS),
            ("clock_skew_negative_remaining", BASE_NOW - 30, BASE_NOW, FIVE_HOURS),
            ("clock_skew_negative_progress", BASE_NOW + FIVE_HOURS + 60, BASE_NOW, FIVE_HOURS),
            ("zero_window_seconds", BASE_NOW + 3600, BASE_NOW, 0),
            ("negative_window_seconds", BASE_NOW + 3600, BASE_NOW, -60),
        ]
        for label, resets_at, now, window_seconds in invalid_cases:
            with self.subTest(case=label):
                with self.assertLogs("ClashNetMonitor", level="WARNING") as captured:
                    result = main.calculate_five_hour_refresh_progress(
                        resets_at=resets_at,
                        now=now,
                        window_seconds=window_seconds,
                    )
                self.assertIsNone(result)
                self.assertTrue(captured.output)
        self.assertEqual(main.format_five_hour_refresh_progress(None), "—")


class StatusSegmentsAndRenderingTests(unittest.TestCase):
    def test_compact_spacing_and_fixed_green_codex_segments(self) -> None:
        cases = (
            (162, "#d29922"),
            (310, "#f85149"),
            (None, "#8b949e"),
        )
        for latency_ms, expected_main_color in cases:
            snapshot = main.Snapshot(
                name="洛杉矶",
                latency_ms=latency_ms,
                up_bps=0,
                down_bps=0,
                memory_percent=87,
                codex_running=True,
                codex_five_hour_remaining_percent=73,
                codex_weekly_remaining_percent=80,
                codex_five_hour_refresh_progress_percent=60,
            )
            with self.subTest(latency_ms=latency_ms, dock_mode="above_taskbar"):
                segments = main.format_status_segments(snapshot, "above_taskbar")
                self.assertEqual(len(segments), 2)
                self.assertEqual(segments[0][1], expected_main_color)
                self.assertEqual(segments[1], ("   60%   73%   80%", "#3fb950"))
                text = main.format_status_text(snapshot, "above_taskbar")
                self.assertTrue(text.endswith("87%   60%   73%   80%"))
                self.assertNotIn("刷新进度", text)
                self.assertNotIn("约", text)
            with self.subTest(latency_ms=latency_ms, dock_mode="taskbar_manual"):
                segments = main.format_status_segments(snapshot, "taskbar_manual")
                self.assertEqual(len(segments), 2)
                self.assertEqual(segments[0][1], expected_main_color)
                self.assertEqual(segments[1], ("  60%  73%  80%", "#3fb950"))
                text = main.format_status_text(snapshot, "taskbar_manual")
                self.assertTrue(text.endswith("87%  60%  73%  80%"))

    def test_codex_fields_hidden_when_codex_not_running(self) -> None:
        snapshot = main.Snapshot(
            name="洛杉矶",
            latency_ms=52,
            up_bps=0,
            down_bps=0,
            memory_percent=87,
            codex_running=False,
            codex_five_hour_remaining_percent=73,
            codex_weekly_remaining_percent=80,
            codex_five_hour_refresh_progress_percent=60,
        )
        segments = main.format_status_segments(snapshot, "above_taskbar")
        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0][1], "#3fb950")
        text = main.format_status_text(snapshot, "above_taskbar")
        self.assertNotIn("60%", text)
        self.assertNotIn("73%", text)
        self.assertNotIn("80%", text)
        self.assertTrue(text.endswith("87%"))

    def test_error_state_displays_em_dash_in_green_without_affecting_quotas(self) -> None:
        snapshot = main.Snapshot(
            name="洛杉矶",
            latency_ms=280,
            up_bps=0,
            down_bps=0,
            memory_percent=87,
            codex_running=True,
            codex_five_hour_remaining_percent=73,
            codex_weekly_remaining_percent=80,
            codex_five_hour_refresh_progress_percent=None,
        )
        segments = main.format_status_segments(snapshot, "above_taskbar")
        self.assertEqual(segments[0][1], "#f85149")
        self.assertEqual(segments[1], ("   —   73%   80%", "#3fb950"))

    def test_rasterize_segments_produces_distinct_segment_colors(self) -> None:
        bgra, width, height = main.AlphaTextOverlay.rasterize_segments(
            (("162ms", "#d29922"), ("   60%   73%   80%", "#3fb950")),
            dpi=120,
        )
        self.assertEqual(len(bgra), width * height * 4)
        yellow_x = []
        green_x = []
        clickable_bg_count = 0
        for y in range(height):
            row_offset = y * width * 4
            for x in range(width):
                idx = row_offset + x * 4
                b, g, r, a = bgra[idx], bgra[idx + 1], bgra[idx + 2], bgra[idx + 3]
                if a == 1 and r == 0 and g == 0 and b == 0:
                    clickable_bg_count += 1
                elif a > 128:
                    # Yellow (#d29922) has R > G; green (#3fb950) has G > R.
                    if r > g + 20:
                        yellow_x.append(x)
                    elif g > r + 40:
                        green_x.append(x)
        self.assertGreater(clickable_bg_count, 0)
        self.assertTrue(yellow_x)
        self.assertTrue(green_x)
        self.assertLess(max(yellow_x), min(green_x))

    def test_fetch_remaining_percentages_and_usage_details(self) -> None:
        client = main.CodexUsageClient()
        payload = {
            "rateLimitsByLimitId": {
                "codex": {
                    "primary": {
                        "usedPercent": 27,
                        "resetsAt": 1_700_007_200,
                        "windowDurationMins": 300,
                    },
                    "secondary": {
                        "usedPercent": 20,
                        "resetsAt": 1_700_500_000,
                        "windowDurationMins": 10080,
                    },
                }
            }
        }
        with patch.object(client, "start"), patch.object(client, "_request", return_value=payload):
            self.assertEqual(client.fetch_remaining_percentages(), (73, 80))
            self.assertEqual(
                client.fetch_usage_details(),
                (73, 80, 1_700_007_200, 300),
            )

    def test_fetch_usage_details_handles_missing_reset_fields(self) -> None:
        client = main.CodexUsageClient()
        payload = {
            "rateLimits": {
                "primary": {"usedPercent": 40},
                "secondary": {"usedPercent": 63},
            }
        }
        with patch.object(client, "start"), patch.object(client, "_request", return_value=payload):
            self.assertEqual(client.fetch_usage_details(), (60, 37, None, None))


if __name__ == "__main__":
    unittest.main()
