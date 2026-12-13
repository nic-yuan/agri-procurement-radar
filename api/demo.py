# -*- coding: utf-8 -*-
"""零依赖演示：不装 FastAPI、不起服务，也能看到这个工具的全部结论。

用法：
    python api/demo.py
    python api/demo.py --top 15 --cat 蔬菜 --cat 水果
    python api/demo.py --alerts        # 只看波动预警

为什么要有它：面试官/接手人不会为了看一眼项目去 pip install。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analytics as A  # noqa: E402


def _line(char: str = "─", width: int = 78) -> str:
    return char * width


def show_meta(meta: dict) -> None:
    print(_line("="))
    print("农产品采购决策台 · 演示输出")
    print(_line("="))
    print("数据源    : %s" % meta["source"])
    print("覆盖区间  : %s ~ %s" % (meta["first_date"], meta["last_date"]))
    print("品种/记录 : %d 品种 / %s 条" % (meta["product_count"], format(meta["record_count"], ",")))
    print("参与分析  : %d 品种（目标品类且 ≥60 天）" % meta["analyzed_count"])
    print("生成时间  : %s" % meta["generated_at"])


def show_degraded(advisories: list[dict]) -> None:
    season = sum(1 for a in advisories if a.get("mode") == "season")
    stale = sum(1 for a in advisories if a.get("momentum_stale"))
    total = len(advisories) or 1
    print("\n【口径说明】")
    if season == 0:
        print("  ⚠️ 季节基准未生效：0/%d 个品种有往年同期样本，当前全部为"
              "「近 90 天滚动」降级模式。" % total)
        print("     这不是 bug，是历史数据不足一年——但要知道，此刻它算的是"
              "“近三个月里的位置”，不是“往年同期的位置”。")
    else:
        print("  季节基准生效：%d/%d 个品种有往年同期样本。" % (season, total))
    if stale:
        print("  动量项已剔除：%d/%d 个品种（%.0f%%）近 7 日价格未变动，"
              "动量不提供信息量，权重已并入分位数。" % (stale, total, 100.0 * stale / total))


def show_cheap(advisories: list[dict], top: int) -> None:
    print("\n【最值得加量的品种 · Top %d】按 score 升序，越便宜越靠前" % top)
    print("  %-10s %-6s %8s %8s %8s %6s %s" % ("品种", "品类", "现价", "历史分位", "级别", "倍数", "可信度"))
    print("  " + _line("-", 76))
    for a in advisories[:top]:
        print("  %-10s %-6s %8.2f %8.2f %8s %5.2f× %s" % (
            a["prod_name"][:10], a["prod_cat"][:6], a["current_price"],
            a["hist_quantile"] or 0, a["level"], a["buy_multiplier"], a["confidence"]))


def show_dear(advisories: list[dict], top: int) -> None:
    print("\n【最该压缩采购的品种 · Top %d】按 score 降序" % top)
    print("  %-10s %-6s %8s %8s %8s %6s" % ("品种", "品类", "现价", "历史分位", "级别", "倍数"))
    print("  " + _line("-", 76))
    for a in advisories[-top:][::-1]:
        print("  %-10s %-6s %8.2f %8.2f %8s %5.2f×" % (
            a["prod_name"][:10], a["prod_cat"][:6], a["current_price"],
            a["hist_quantile"] or 0, a["level"], a["buy_multiplier"]))


def show_alerts(alerts: list[dict], top: int) -> None:
    print("\n【异常波动预警 · Top %d】" % top)
    if not alerts:
        print("  最近 5 个交易日无触发。")
        return
    print("  %-11s %-10s %8s %7s %6s %s" % ("日期", "品种", "涨跌", "Z值", "级别", "质量"))
    print("  " + _line("-", 76))
    for a in alerts[:top]:
        z = ("%.1f" % a["z_score"]) if a.get("z_score") is not None else "—"
        print("  %-11s %-10s %7.1f%% %7s %6s %s" % (
            a["date"], a["prod_name"][:10], a["change_pct"], z, a["severity"], a["quality"]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="agri-radar 零依赖演示")
    parser.add_argument("--top", type=int, default=10, help="每节显示条数，默认 10")
    parser.add_argument("--cat", action="append", help="限定品类，可多次，如 --cat 蔬菜")
    parser.add_argument("--alerts", action="store_true", help="只看波动预警")
    parser.add_argument("--db", default=str(A.DEFAULT_DB), help="数据库路径")
    args = parser.parse_args(argv)

    db_path = Path(args.db)
    if not db_path.exists():
        print("找不到数据库：%s" % db_path, file=sys.stderr)
        print("先跑抓取：python scraper/fetch_xinfadi.py", file=sys.stderr)
        return 2

    categories = tuple(args.cat) if args.cat else A.TARGET_CATEGORIES
    payload = A.scan_all(db_path, categories=categories)
    advisories, alerts, meta = payload["advisories"], payload["alerts"], payload["meta"]

    show_meta(meta)
    if not args.alerts:
        show_degraded(advisories)
        show_cheap(advisories, args.top)
        show_dear(advisories, min(args.top, len(advisories)))
    show_alerts(alerts, args.top)

    print("\n" + _line("="))
    print("以上全部由 api/analytics.py 实时计算，可复算；非预生成结果。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
