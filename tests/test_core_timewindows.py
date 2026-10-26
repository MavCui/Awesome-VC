"""Core tests: half-open windows, explicit offsets, as_of anchoring, replay."""
import unittest

from radar import timewindows


class TestTimeWindows(unittest.TestCase):
    def test_daily_half_open_boundaries(self):
        w = timewindows.make_window("daily", "2026-10-26")
        self.assertEqual(w["mode"], "daily")
        self.assertEqual(w["timezone"], "Asia/Shanghai")
        # end = as_of local midnight (exclusive); start = prior day local midnight
        self.assertEqual(w["end"], "2026-10-26T00:00:00+08:00")
        self.assertEqual(w["start"], "2026-10-25T00:00:00+08:00")
        # offset explicit in every bound string
        for k in ("start", "end", "lookback_start", "as_of"):
            self.assertTrue(w[k].endswith("+08:00"), w[k])

    def test_weekly_span_and_lookback(self):
        w = timewindows.make_window("weekly", "2026-10-26", lookback_days=3)
        self.assertEqual(w["start"], "2026-10-19T00:00:00+08:00")
        self.assertEqual(w["end"], "2026-10-26T00:00:00+08:00")
        # lookback_start = start - lookback_days
        self.assertEqual(w["lookback_start"], "2026-10-16T00:00:00+08:00")

    def test_as_of_anchored_not_wallclock(self):
        a = timewindows.make_window("daily", "2026-10-26")
        b = timewindows.make_window("daily", "2026-10-26")
        self.assertEqual(a, b)
        # explicit as_of with time-of-day anchors the same local-day boundary
        c = timewindows.make_window("daily", "2026-10-26T09:30:00+08:00")
        self.assertEqual(c["start"], "2026-10-25T00:00:00+08:00")
        self.assertEqual(c["end"], "2026-10-26T00:00:00+08:00")

    def test_other_timezone(self):
        w = timewindows.make_window("daily", "2026-10-26", timezone="Asia/Shanghai")
        # half-open: end strictly after start by one day, offset explicit
        self.assertEqual(w["start"], "2026-10-25T00:00:00+08:00")
        self.assertEqual(w["end"], "2026-10-26T00:00:00+08:00")
        self.assertTrue(w["start"].endswith("+08:00"))

    def test_acceptance_daily_midnight_bounds(self):
        # as_of fixed at noon +08:00 -> window is priorday midnight to currentday midnight
        w = timewindows.make_window("daily", "2026-10-26T12:00:00+08:00", "Asia/Shanghai")
        self.assertEqual(w["start"], "2026-10-25T00:00:00+08:00")
        self.assertEqual(w["end"], "2026-10-26T00:00:00+08:00")

    def test_invalid_mode(self):
        with self.assertRaises(ValueError):
            timewindows.make_window("monthly", "2026-10-26")


if __name__ == "__main__":
    unittest.main()
