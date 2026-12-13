#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
补抓「往年同期窗口」，让季节分位数生效。

为什么需要单独一个脚本：
    季节窗口锚定的是**库里最后一个有数据的日子**，不是今天。
    所以必须先更新当期数据，再按新锚点补往年 ±21 天；
    如果反过来补，窗口会对不上，季节分位数仍然不生效。

为什么不直接抓满三年：
    逐日抓 1000+ 天会让库涨到 100 MB 量级。而季节判据只用到
    「同期 ±21 天」，补窗口比补全年省一个数量级。

用法：
    python scraper/backfill_season.py --dry-run          # 先看要抓哪些天
    python scraper/backfill_season.py --years 3          # 补三年同期窗口
    python scraper/backfill_season.py --years 2 --workers 6 --delay 0.3
    python scraper/backfill_season.py --anchor 2026-10-21 --years 3
                                                         # 指定锚点（默认取库内最新日期）

补三年可获得 ~129 个同期样本，置信度才能到「高」（阈值 ≥100）。
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from pathlib import Path

import db
import fetch_xinfadi as F


def anchor_date(conn: sqlite3.Connection, override: str | None) -> date:
    if override:
        return datetime.strptime(override, "%Y-%m-%d").date()
    row = conn.execute("SELECT MAX(pub_date) FROM prices").fetchone()
    if not row or not row[0]:
        raise SystemExit("[x] 库是空的，先跑 fetch_xinfadi.py 建库")
    return date.fromisoformat(row[0][:10])


def season_window(anchor: date, years: int, half_window: int) -> list[date]:
    """返回往年同期窗口内的日期（按年份分组）。"""
    today = date.today()
    out: list[date] = []
    for offset in range(1, years + 1):
        try:
            center = anchor.replace(year=anchor.year - offset)
        except ValueError:      # 2 月 29 日
            center = anchor.replace(year=anchor.year - offset, day=28)
        for delta in range(-half_window, half_window + 1):
            d = center + timedelta(days=delta)
            if d < today:
                out.append(d)
    return sorted(set(out))


def main() -> int:
    parser = argparse.ArgumentParser(description="补抓往年同期窗口（季节分位数前提）")
    parser.add_argument("--anchor", help="窗口锚点 YYYY-MM-DD，默认取库内最新日期")
    parser.add_argument("--years", type=int, default=3, help="回溯年数，默认 3")
    parser.add_argument("--half-window", type=int, default=21, help="同期半窗天数，默认 21")
    parser.add_argument("--workers", type=int, default=4, help="并发线程数，默认 4")
    parser.add_argument("--delay", type=float, default=0.4, help="每次完成后的间隔秒数，默认 0.4")
    parser.add_argument("--proxy", default="auto",
                        help="网络通道：auto（默认）/ none / env / URL")
    parser.add_argument("--dry-run", action="store_true", help="只预览，不抓取")
    parser.add_argument("--db", default=str(F.DEFAULT_DB), help="SQLite 数据库路径")
    args = parser.parse_args()

    conn = db.init_db(Path(args.db))
    try:
        anchor = anchor_date(conn, args.anchor)
        targets = season_window(anchor, args.years, args.half_window)
        done = F.get_done_dates(conn)
        pending = [d for d in targets if d.isoformat() not in done]

        by_year: dict[int, int] = {}
        for d in targets:
            by_year[d.year] = by_year.get(d.year, 0) + 1

        print("[*] 数据库 : %s" % args.db)
        print("[*] 锚点   : %s（库里最新有数据的日子）" % anchor)
        print("[*] 窗口   : 往年同期 ±%d 天，共 %d 年" % (args.half_window, args.years))
        print("[*] 各年天数: %s" % "，".join("%d 年 %d 天" % (y, n) for y, n in sorted(by_year.items())))
        print("[*] 目标 %d 天，已完成 %d，待抓取 %d" % (len(targets), len(targets) - len(pending), len(pending)))

        if args.dry_run:
            print("[*] --dry-run：仅预览，未抓取")
            return 0
        if not pending:
            print("[✓] 同期窗口已全部补齐")
            return 0

        session, transport = F.build_session(args.proxy)
        print("[*] 网络通道: %s" % transport)

        ok = fail = 0
        failed: list[str] = []
        t0 = time.time()

        def work(day: date):
            return day, F.fetch_one_day(session, day)

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = [pool.submit(work, d) for d in pending]
            for idx, fut in enumerate(as_completed(futures), start=1):
                try:
                    day, records = fut.result()
                    F.write_day(conn, day, records)
                    ok += 1
                except Exception as exc:  # noqa: BLE001
                    fail += 1
                    failed.append("%s: %s" % (exc, "")[:100])
                if idx % 20 == 0 or idx == len(pending):
                    print("    进度 %d/%d  成功 %d  失败 %d  %.0fs"
                          % (idx, len(pending), ok, fail, time.time() - t0))

        print("\n[✓] 补抓完成：成功 %d 天，失败 %d 天，用时 %.0fs" % (ok, fail, time.time() - t0))
        if failed:
            print("[!] 失败明细（前 3 条）：")
            for msg in failed[:3]:
                print("   ", msg)
            print("    提示：重跑本脚本即可断点续传")

        total = conn.execute("SELECT COUNT(*) FROM prices").fetchone()[0]
        lo, hi = conn.execute("SELECT MIN(pub_date), MAX(pub_date) FROM prices").fetchone()
        print("[*] 库内合计 %s 行，区间 %s ~ %s" % (format(total, ","), lo, hi))
        return 0 if fail == 0 else 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
