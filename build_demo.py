#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
把「需要后端的看板」构建成「一个自包含 HTML」。

为什么需要它：
    演示场景最怕断网、没 Python、没依赖。构建产物把数据与 echarts 全部内联，
    双击即可打开，同时也能直接扔到任何静态托管上（GitHub Pages / Cloudflare Pages）。

做法：
    web/index.html 是同一份模板，开发时靠 /api/* 取数（EMBEDDED=null），
    构建时把 __DATA__ 与 echarts 内联进去（EMBEDDED=字面量）。

用法：
    python build_demo.py                      # 生成 dist/agri-radar-demo.html
    python build_demo.py --no-echarts         # 不内联 echarts（体积对比用）
    python build_demo.py --check-only         # 只做自检，不写文件
    python build_demo.py --max-points 90      # 每个品种最多保留多少个走势点

输出后自检：无外链脚本、无 CDN、内嵌 JSON 可解析、体积上限。
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "scraper"))

import analytics as A  # noqa: E402
import db  # noqa: E402

TEMPLATE = ROOT / "web" / "index.html"
# 完整版而非 simple 版：simple 不含 markArea/markLine，画不了同期分位带
ECHARTS = ROOT / "web" / "vendor" / "echarts.min.js"
# 直接输出到 docs/：GitHub Pages 选「main /docs」即可上线，无需任何工具链
OUT_DIR = ROOT / "docs"
OUT_FILE = OUT_DIR / "index.html"

ECHARTS_TAG = '<script src="vendor/echarts.min.js"></script>'
# 统一主题：所有站点共用同一份 CSS，构建时内联，保证单文件离线可用
THEME_LINK = '<link rel="stylesheet" href="themes/editorial.css">'
THEME_CSS = ROOT / "web" / "themes" / "editorial.css"
EMBED_ANCHOR = 'const EMBEDDED = window.__DATA__ || null;'
DATA_OPEN, DATA_CLOSE = '/*__DATA__*/', '/*__END__*/'


def downsample(points: list[tuple[str, float]], limit: int) -> list[list]:
    """等距抽样，始终保留最后一个点（当日价最重要）。"""
    if len(points) <= limit:
        picked = points
    else:
        step = len(points) / float(limit)
        picked = [points[int(i * step)] for i in range(limit)]
        if picked[-1] != points[-1]:
            picked[-1] = points[-1]
    return [[d[2:], round(v, 2)] for d, v in picked]  # YY-MM-DD


def build_payload(db_path: Path, max_points: int) -> dict:
    scan = A.scan_all(db_path)
    advisories = scan["advisories"]
    alerts = []
    for a in scan["alerts"]:
        item = dict(a)
        if not isinstance(item.get("date"), str):
            item["date"] = str(item.get("date"))
        alerts.append(item)

    names = [a["prod_name"] for a in advisories]
    series_map, season_map, ladder_map = {}, {}, {}

    conn = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True)
    try:
        for idx, name in enumerate(names, 1):
            rows = conn.execute(
                "SELECT pub_date, avg_price FROM prices WHERE prod_name=? AND avg_price>0 ORDER BY pub_date",
                (name,),
            ).fetchall()
            if rows:
                series_map[name] = downsample([(r[0][:10], r[1]) for r in rows], max_points)
                season_map[name] = A.season_reference(A.load_series(conn, name))
            pairs = conn.execute(
                "SELECT ROUND(avg_price,2) p, COUNT(*) c FROM prices "
                "WHERE prod_name=? AND avg_price>0 GROUP BY p ORDER BY p",
                (name,),
            ).fetchall()
            if pairs:
                ladder_map[name] = [[float(p), int(c)] for p, c in pairs]
            if idx % 100 == 0:
                print("    序列 %d/%d" % (idx, len(names)))
    finally:
        conn.close()

    return {
        "meta": scan["meta"],
        "advisories": advisories,
        "alerts": alerts,
        "series": series_map,
        "season": season_map,
        "ladder": ladder_map,
        "levels": [[t, lv, act, m] for t, lv, act, m in A.LEVELS],
        "built_at": __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def safe_json(obj) -> str:
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str)
    # 防止提前闭合 <script>，并处理 JS 里的行分隔符
    return text.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def render(payload: dict, inline_echarts: bool) -> str:
    html = TEMPLATE.read_text(encoding="utf-8")
    if EMBED_ANCHOR not in html:
        raise SystemExit("[x] 模板里找不到数据锚点，构建中止（模板被改坏了？）")

    html = html.replace(
        EMBED_ANCHOR,
        "const EMBEDDED = %s%s%s;" % (DATA_OPEN, safe_json(payload), DATA_CLOSE),
    )

    if inline_echarts:
        if not ECHARTS.exists():
            raise SystemExit("[x] 缺少 %s，无法内联 echarts" % ECHARTS)
        lib = ECHARTS.read_text(encoding="utf-8")
        if ECHARTS_TAG not in html:
            raise SystemExit("[x] 模板里找不到 echarts 引用标签，构建中止")
        html = html.replace(ECHARTS_TAG, "<script>%s</script>" % lib)
    else:
        html = html.replace(ECHARTS_TAG, "<!-- echarts 未内联（--no-echarts） -->")

    # 内联统一主题
    if THEME_LINK in html:
        if not THEME_CSS.exists():
            raise SystemExit("[x] 缺少主题 %s" % THEME_CSS)
        css = THEME_CSS.read_text(encoding="utf-8")
        html = html.replace(THEME_LINK, '<style data-theme="editorial">\n%s\n</style>' % css)
    return html


def self_check(html: str, payload: dict) -> list[str]:
    problems = []
    size_mb = len(html.encode("utf-8")) / 1024 / 1024
    if size_mb > 3.5:
        problems.append("体积 %.2f MB 超过 3.5 MB" % size_mb)

    # 只在 style/script 之外找外链，否则会把 CSS 注释里的示例代码误判成真引用
    outside = re.sub(r"<style[^>]*>.*?</style>", "", html, flags=re.S | re.I)
    outside = re.sub(r"<script[^>]*>.*?</script>", "", outside, flags=re.S | re.I)
    if re.search(r"<script[^>]+src=", outside):
        problems.append("仍有外链 <script src=...>，离线打开会失败")
    if re.search(r"<link[^>]+rel=[\"']stylesheet", outside):
        problems.append("仍有外链样式表，离线打开会丢样式")
    if "cdn.jsdelivr" in outside:
        problems.append("仍引用 CDN")
    if "cdnjs.cloudflare" in outside:
        problems.append("仍引用 CDN")

    m = re.search(re.escape(DATA_OPEN) + r"(.*)" + re.escape(DATA_CLOSE), html, re.S)
    if not m:
        problems.append("找不到内嵌数据段")
    else:
        try:
            parsed = json.loads(m.group(1).replace("<\\/", "</"))
            for key in ("meta", "advisories", "series", "season", "ladder"):
                if key not in parsed:
                    problems.append("内嵌数据缺少 %s" % key)
            if parsed.get("advisories") and len(parsed["advisories"]) != len(payload["advisories"]):
                problems.append("内嵌 advisories 条数与源数据不一致")
        except Exception as exc:  # noqa: BLE001
            problems.append("内嵌 JSON 不可解析：%s" % exc)
    return problems


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="构建自包含演示页")
    p.add_argument("--db", default=str(db.DEFAULT_DB))
    p.add_argument("--out", default=str(OUT_FILE))
    p.add_argument("--max-points", type=int, default=120, help="每品种走势点上限，默认 120")
    p.add_argument("--no-echarts", action="store_true", help="不内联 echarts（看体积用）")
    p.add_argument("--check-only", action="store_true", help="只构建并自检，不写文件")
    args = p.parse_args(argv)

    db_path = Path(args.db)
    if not db_path.exists():
        print("[x] 数据库不存在: %s" % db_path, file=sys.stderr)
        return 2

    print("[*] 读取数据 …")
    payload = build_payload(db_path, args.max_points)
    print("    品种 %d / 预警 %d / 有走势 %d / 有同期参考 %d"
          % (len(payload["advisories"]), len(payload["alerts"]),
             len(payload["series"]),
             sum(1 for v in payload["season"].values() if v.get("available"))))

    print("[*] 渲染模板 …")
    html = render(payload, inline_echarts=not args.no_echarts)
    problems = self_check(html, payload)

    size_mb = len(html.encode("utf-8")) / 1024 / 1024
    print("[*] 产物体积 %.2f MB" % size_mb)

    if problems:
        print("[!] 自检未通过：")
        for msg in problems:
            print("    - %s" % msg)
        return 1
    print("[✓] 自检通过：无外链、无 CDN、内嵌 JSON 可解析")

    if args.check_only:
        print("[*] --check-only：未写文件")
        return 0

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    # GitHub Pages 默认走 Jekyll，会处理 .md；放空的 .nojekyll 让它原样发布
    nojekyll = out.parent / ".nojekyll"
    if not nojekyll.exists():
        nojekyll.write_text("", encoding="utf-8")
    print("[✓] 已生成 %s" % out)
    print("    本地：双击打开即可（无需网络、无需后端）")
    print("    发布：GitHub 仓库 Settings → Pages → Source 选 main /docs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
