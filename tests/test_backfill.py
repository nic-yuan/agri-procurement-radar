# -*- coding: utf-8 -*-
"""backfill_season.py 的纯逻辑测试（不联网、不碰数据库）。"""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scraper"))

import backfill_season as B  # noqa: E402


class TestSeasonWindow(unittest.TestCase):
    def test_only_past_dates(self):
        anchor = date.today() - timedelta(days=1)
        days = B.season_window(anchor, years=3, half_window=21)
        self.assertTrue(days, "窗口不应为空")
        self.assertTrue(all(d < date.today() for d in days))

    def test_contains_prior_year_center(self):
        anchor = date(2026, 12, 13)
        days = B.season_window(anchor, years=3, half_window=21)
        self.assertIn(date(2025, 12, 13), days)
        self.assertIn(date(2024, 12, 13), days)
        self.assertIn(date(2023, 12, 13), days)

    def test_window_width(self):
        anchor = date(2026, 12, 13)
        days = B.season_window(anchor, years=1, half_window=21)
        # 一年窗口 = 43 天（±21），边界日期必须都在
        self.assertIn(date(2025, 11, 22), days)
        self.assertIn(date(2026, 1, 3), days)
        self.assertEqual(len([d for d in days if d.year == 2025 and d.month == 12]), 31)

    def test_leap_day_does_not_crash(self):
        days = B.season_window(date(2028, 2, 29), years=2, half_window=3)
        self.assertTrue(days)

    def test_deduplicated_and_sorted(self):
        days = B.season_window(date(2026, 12, 13), years=3, half_window=21)
        self.assertEqual(days, sorted(set(days)))
        self.assertEqual(len(days), len(set(days)))


class TestAnchor(unittest.TestCase):
    def test_anchor_uses_max_pub_date(self):
        import sqlite3

        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE prices (pub_date TEXT)")
        conn.executemany("INSERT INTO prices VALUES (?)",
                         [("2026-10-01",), ("2026-10-21",), ("2026-09-30",)])
        self.assertEqual(B.anchor_date(conn, None), date(2026, 10, 21))
        conn.close()

    def test_anchor_override_wins(self):
        self.assertEqual(B.anchor_date(None, "2025-06-01"), date(2025, 6, 1))


if __name__ == "__main__":
    unittest.main()
