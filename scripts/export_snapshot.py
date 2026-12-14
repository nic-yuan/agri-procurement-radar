#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把后端计算结果导出成静态快照 JSON，供纯静态站点使用。

为什么需要它：
    web/ 那套前端要调 FastAPI。但 GitHub Pages / Cloudflare Pages 只能托管静态文件，
    没有后端。把 scan_all() 的输出 + 每个品种的价格序列预先算好固化成 JSON，
    前端读本地文件即可——这就是「快照法」（见 Reference/站点发布SOP）。

用法：
    python scripts/export_snapshot.py                 # 输出到 site/data/snapshot.json
    python scripts/export_snapshot.py --series-days 180
    python scripts/export_snapshot.py --out site/data/snapshot.json

注意：
    - 输出不含任何密钥、内部运营指标；
    - 页面上必须标注「数据快照，非实时」。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
sys.path.insert(0, str(ROOT / "api"))

import analytics as A  # noqa: E402
import db  # noqa: E402


def _json_default(obj):
    """VolatilityAlert.date 是 datetime.date，json.dumps 默认不认（FastAPI 会自动转，这里要手动）。"""
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    raise TypeError("不可序列化的类型: %s" % type(obj).__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description="导出静态快照 JSON")
    parser.add_argument("--out", default=str(ROOT / "site" / "data" / "snapshot.json"))
    parser.add_argument("--series-days", type=int, default=365,
                        help="每个品种保留多少天价格序列，默认 365")
    parser.add_argument("--min-days", type=int, default=60)
    args = parser.parse_args()

    t0 = time.time()
    print("[*] 扫描全库…")
    payload = A.scan_all(ROOT / "data" / "agri.db", min_days=args.min_days)
    advisories = payload["advisories"]
    alerts = payload["alerts"]
    meta = payload["meta"]
    print("    品种 %d，预警 %d" % (len(advisories), len(alerts)))

    # 逐品种导出价格序列（静态站点没有 /api/series，图表数据必须内置）
    print("[*] 导出价格序列（每品种近 %d 天）…" % args.series_days)
    conn = db.connect(readonly=True)
    series: dict[str, list] = {}
    try:
        for i, adv in enumerate(advisories, 1):
            name = adv["prod_name"]
            pts = A.load_series(conn, name)
            if not pts:
                continue
            tail = pts[-args.series_days:]
            series[name] = [[p.day.isoformat(), round(p.price, 2)] for p in tail]
            if i % 100 == 0:
                print("    进度 %d/%d" % (i, len(advisories)))
    finally:
        conn.close()

    season = sum(1 for a in advisories if a.get("mode") == "season")
    stale = sum(1 for a in advisories if a.get("momentum_stale"))

    snapshot = {
        "snapshot": {
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "data_until": meta["last_date"],
            "data_from": meta["first_date"],
            "note": "静态快照：数据非实时，导出后不再更新。",
            "generator": "scripts/export_snapshot.py",
        },
        "meta": {
            "source": meta["source"],
            "source_url": meta["source_url"],
            "first_date": meta["first_date"],
            "last_date": meta["last_date"],
            "product_count": meta["product_count"],
            "record_count": meta["record_count"],
            "analyzed_count": meta["analyzed_count"],
        },
        "caliber": {
            "total": len(advisories),
            "season": season,
            "hist_baseline": len(advisories) - season,
            "momentum_stale": stale,
        },
        "advisories": advisories,
        "alerts": alerts,
        "series": series,
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    txt = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"),
                     default=_json_default)
    out.write_text(txt, encoding="utf-8")

    kb = out.stat().st_size / 1024
    print("\n[✓] 写出 %s" % out)
    print("    大小 %.1f KB" % kb)
    print("    品种 %d / 序列 %d / 预警 %d" % (len(advisories), len(series), len(alerts)))
    print("    季节基准 %d，仅全历史 %d，动量冻结 %d" % (season, len(advisories) - season, stale))
    print("    用时 %.1fs" % (time.time() - t0))
    if kb > 4096:
        print("[!] 超过 4 MB，建议调小 --series-days 或减少品种")
    return 0


if __name__ == "__main__":
    sys.exit(main())
