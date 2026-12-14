# -*- coding: utf-8 -*-
"""analytics.py 的单元测试。

运行：
    python -m unittest discover -s tests -v
"""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

import analytics as A  # noqa: E402


def series_from(prices, start=date(2026, 7, 1), step=1):
    return [A.PricePoint(start + timedelta(days=i * step), float(p))
            for i, p in enumerate(prices)]


def flat_series(n, price=10.0, jitter=0.0):
    """构造 n 个点，jitter=0 时价格完全不变。"""
    if jitter == 0:
        return series_from([price] * n)
    prices = [price + (jitter if i % 2 else 0) for i in range(n)]
    return series_from(prices)


class TestPercentileRank(unittest.TestCase):
    def test_middle(self):
        self.assertAlmostEqual(A.percentile_rank([1, 2, 3, 4], 2.5), 0.5)

    def test_below_all(self):
        self.assertEqual(A.percentile_rank([5, 6, 7], 1), 0.0)

    def test_above_all(self):
        self.assertEqual(A.percentile_rank([5, 6, 7], 99), 1.0)

    def test_ties_get_mid_rank(self):
        # 四个样本全是同一个值：命中值应该在中间
        self.assertAlmostEqual(A.percentile_rank([2, 2, 2, 2], 2), 0.5)

    def test_empty(self):
        self.assertIsNone(A.percentile_rank([], 1))


class TestMomentumStale(unittest.TestCase):
    """近 7 日价格不变时，动量项必须被剔除，不得稀释分位数。"""

    def test_flat_tail_is_stale_and_weight_goes_to_quantile(self):
        s = flat_series(60, price=10.0, jitter=0.5)
        s[-7:] = [A.PricePoint(s[-7].day + timedelta(days=i), 10.0) for i in range(7)]
        advice = A.analyze_timing(s, prod_name="测试")
        self.assertIsNotNone(advice)
        self.assertTrue(advice.momentum_stale)
        # 权重全部并入全历史分位 → score 应当等于分位数
        self.assertAlmostEqual(advice.score, advice.hist_quantile, places=2)
        self.assertIn("动量项已剔除", advice.reason)

    def test_moving_tail_not_stale(self):
        s = flat_series(60, price=10.0, jitter=1.0)
        advice = A.analyze_timing(s, prod_name="测试")
        self.assertIsNotNone(advice)
        self.assertFalse(advice.momentum_stale)

    def test_too_short_returns_none(self):
        self.assertIsNone(A.analyze_timing(flat_series(20), prod_name="测试"))


class TestGapCalendar(unittest.TestCase):
    """缺口判定要按发布日历，而不是自然日。"""

    def setUp(self):
        # 只发周一至周五（模拟水产周末不发）
        days = []
        d = date(2026, 7, 6)  # 周一
        for _ in range(6):
            for i in range(5):
                days.append(A.PricePoint(d + timedelta(days=i), 10.0 + i))
            d += timedelta(days=7)
        self.series = days
        self.profile = A._publish_weekday_profile(days)
        self.typical = A._typical_gap(days)

    def test_weekend_days_are_not_published(self):
        self.assertEqual(self.profile.get(5, 0), 0)   # 周六
        self.assertEqual(self.profile.get(6, 0), 0)   # 周日
        self.assertEqual(self.profile.get(0, 0), 1.0)  # 周一

    def test_friday_to_monday_not_a_break(self):
        fri = date(2026, 7, 10)
        mon = date(2026, 7, 13)
        self.assertFalse(A._is_real_gap(self.profile, self.typical, fri, mon))

    def test_missing_published_weekday_is_a_break(self):
        # 周五 → 下周二：中间的周一本该有报价却没报
        fri = date(2026, 7, 10)
        tue = date(2026, 7, 14)
        self.assertTrue(A._is_real_gap(self.profile, self.typical, fri, tue))

    def test_low_frequency_product_always_counts_as_break(self):
        # 典型间隔已经超过阈值（如粮油三天一报），保持原判据
        self.assertTrue(A._is_real_gap({}, 10.0, date(2026, 7, 1), date(2026, 7, 6)))

    def test_short_gap_never_break(self):
        self.assertFalse(A._is_real_gap(self.profile, self.typical,
                                        date(2026, 7, 6), date(2026, 7, 8)))


class TestLocatePrice(unittest.TestCase):
    def setUp(self):
        self.s = series_from([1.0, 2.0, 3.0, 4.0] * 10)  # 40 点，min1 max4

    def test_position_in_middle(self):
        r = A.locate_price(self.s, 2.5, prod_name="测试")
        self.assertTrue(r["ok"])
        self.assertAlmostEqual(r["my_quantile"], 0.5)
        self.assertEqual(r["level"], "正常")

    def test_out_of_range_above_is_flagged(self):
        r = A.locate_price(self.s, 9.0, prod_name="测试")
        self.assertEqual(r["out_of_range"], "above")
        self.assertEqual(r["my_quantile"], 1.0)
        self.assertAlmostEqual(r["market_max"], 4.0)

    def test_out_of_range_below_is_flagged(self):
        r = A.locate_price(self.s, 0.1, prod_name="测试")
        self.assertEqual(r["out_of_range"], "below")
        self.assertEqual(r["my_quantile"], 0.0)

    def test_cheap_price_gets_bigger_multiplier(self):
        cheap = A.locate_price(self.s, 1.2, prod_name="测试")
        dear = A.locate_price(self.s, 3.8, prod_name="测试")
        self.assertGreater(cheap["buy_multiplier"], dear["buy_multiplier"])

    def test_insufficient_sample(self):
        r = A.locate_price(series_from([1.0] * 10), 1.0)
        self.assertFalse(r["ok"])

    def test_rejects_bad_price(self):
        with self.assertRaises(ValueError):
            A.locate_price(self.s, 0)


class TestAlerts(unittest.TestCase):
    def test_no_alerts_on_flat_series(self):
        self.assertEqual(A.detect_alerts(flat_series(60)), [])

    def test_spike_produces_alert(self):
        prices = [10.0] * 60
        prices.append(20.0)  # 翻倍
        alerts = A.detect_alerts(series_from(prices), prod_name="测试")
        self.assertTrue(alerts)
        self.assertIn(alerts[0].severity, ("red", "orange", "yellow"))


class TestSeasonReference(unittest.TestCase):
    """同期参考区间：详情页「同期分位带」的依据。"""

    def _series_with_seasons(self, years=(2024, 2025), base=10.0):
        pts = []
        start = date(2026, 6, 1)
        # 当期：让 anchor = 2026-10-21 附近
        for i in range(60):
            pts.append(A.PricePoint(date(2026, 9, 1) + timedelta(days=i), base + (i % 3) * 0.5))
        for y in years:
            for i in range(30):
                d = date(y, 10, 5) + timedelta(days=i)
                pts.append(A.PricePoint(d, base + 2 + (i % 4)))
        pts.sort(key=lambda p: p.day)
        return pts

    def test_available_and_ordered(self):
        ref = A.season_reference(self._series_with_seasons())
        self.assertTrue(ref["available"])
        self.assertLessEqual(ref["min"], ref["p25"])
        self.assertLessEqual(ref["p25"], ref["median"])
        self.assertLessEqual(ref["median"], ref["p75"])
        self.assertLessEqual(ref["p75"], ref["max"])
        self.assertGreaterEqual(ref["sample"], 20)

    def test_unavailable_when_few_samples(self):
        s = series_from([1.0 + i * 0.1 for i in range(40)])
        ref = A.season_reference(s)
        self.assertFalse(ref["available"])
        self.assertLess(ref["sample"], 20)

    def test_matches_analyze_timing_window(self):
        s = self._series_with_seasons()
        adv = A.analyze_timing(s, prod_name="测试")
        ref = A.season_reference(s)
        self.assertEqual(adv.mode, "season")
        self.assertEqual(adv.season_sample, ref["sample"])
        # 同期中位数应与 analyze_timing 推导出的基准一致
        # （vs_season_median 保留 1 位小数，故用 0.2% 容差而非精确相等）
        self.assertAlmostEqual(adv.vs_season_median / 100.0 + 1.0,
                               adv.current_price / ref["median"], delta=0.002)


if __name__ == "__main__":
    unittest.main()
