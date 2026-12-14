# -*- coding: utf-8 -*-
"""用你的到货价，对照行情分布。

为什么需要它：目标用户是生鲜电商的品类采购，到货价来自自有供应商，
和新发地行情不是同一个价。行情的「采购倍数」不能直接套用，
但可以拿你的价去查行情分布，得到一个外部参照位置。

用法：
    python api/locate.py 番茄 2.35
    python api/locate.py 富士 4.2 --cat 水果
    python api/locate.py --list          # 列出可定位的品种
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analytics as A  # noqa: E402


def list_products(db_path: Path) -> int:
    conn = A.db.connect(readonly=True)
    try:
        rows = [p for p in A.list_products(conn) if p["prod_cat"] in A.TARGET_CATEGORIES]
    finally:
        conn.close()
    rows.sort(key=lambda p: (p["prod_cat"], -p["days"]))
    print("可按行情定位的品种（目标品类，共 %d 个）" % len(rows))
    for p in rows:
        print("  %-6s %-10s %s 天" % (p["prod_cat"], p["prod_name"][:12], p["days"]))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="把你的到货价定位到行情分布",
        epilog="示例：python api/locate.py 番茄 2.35")
    parser.add_argument("product", nargs="?", help="品种名，如 番茄")
    parser.add_argument("price", nargs="?", type=float, help="你的到货价（元/斤）")
    parser.add_argument("--cat", default="", help="仅用于展示：品类")
    parser.add_argument("--db", default=str(A.DEFAULT_DB), help="数据库路径")
    parser.add_argument("--list", action="store_true", help="列出可定位的品种")
    args = parser.parse_args(argv)

    db_path = Path(args.db)
    if not db_path.exists():
        print("找不到数据库：%s" % db_path, file=sys.stderr)
        return 2

    if args.list or not args.product:
        return list_products(db_path)
    if args.price is None:
        print("请给出到货价，例如：python api/locate.py %s 2.35" % args.product, file=sys.stderr)
        return 2

    conn = A.db.connect(readonly=True)
    try:
        series = A.load_series(conn, args.product)
        if not series:
            print("库里没有这个品种：%s\n可以先用 --list 看有哪些。" % args.product, file=sys.stderr)
            return 2
        unit, place = A.get_latest_meta(conn, args.product)
    finally:
        conn.close()

    result = A.locate_price(series, args.price, prod_name=args.product,
                            prod_cat=args.cat, unit=unit, place=place)
    if not result.get("ok"):
        print(result["error"], file=sys.stderr)
        return 1

    print("=" * 64)
    print("到货价定位：%s（%s）" % (result["prod_name"], result["prod_cat"] or "未标注品类"))
    print("=" * 64)
    print("你的到货价      : %.2f 元/%s" % (result["my_price"], result["unit"]))
    print("行情中位价      : %.2f 元/%s" % (result["market_median"], result["unit"]))
    print("行情最新价      : %.2f 元/%s" % (result["market_latest"], result["unit"]))
    print("行情区间        : %.2f ~ %.2f 元/%s" % (
        result["market_min"], result["market_max"], result["unit"]))
    print("高于行情中位    : %+.1f%%" % (result["vs_market_median_pct"] or 0))
    print("与行情最新价差  : %+.1f%%" % (result["vs_market_latest_pct"] or 0))
    print("在行情中的位置  : %.0f%% 分位（0=最便宜，100=最贵）" % (result["my_quantile"] * 100))
    print("对应建议        : %s（参考倍数 %.2f×）" % (result["action"], result["buy_multiplier"]))
    print("行情样本        : %d 天" % result["sample_days"])
    if result["out_of_range"] == "above":
        print("⚠️ 你的价超出该品种行情最高价（%.2f，样本 %d 天），分位数已饱和为 100%%——"
              "别把它读成「比历史最贵还贵很多」，实际只比最高价高 %+.1f%%。"
              % (result["market_max"], result["sample_days"],
                 result["vs_market_latest_pct"] or 0))
    elif result["out_of_range"] == "below":
        print("⚠️ 你的价低于该品种行情最低价（%.2f，样本 %d 天），分位数已饱和为 0%%——"
              "这是好消息，但同样不代表相对位置更精确。"
              % (result["market_min"], result["sample_days"]))
    elif abs(result["vs_market_latest_pct"] or 0) < 5:
        print("ℹ️ 你与新发地最新价的差异不足 5%，而源站报价粒度为 0.1 元，"
              "这个差距可能只是报价粒度噪声，别据此调整采购量。")
    print("-" * 64)
    print("⚠️ %s" % result["caveat"])
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
