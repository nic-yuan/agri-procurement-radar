# -*- coding: utf-8 -*-
"""生成三套风格变体并截图对比（不进仓库，输出到临时目录）。

用法：
    python scripts/variant_preview.py
"""
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "scraper"))

import build_demo as B  # noqa: E402
import db  # noqa: E402

THEMES = ["swiss", "editorial", "terminal"]
OUT = pathlib.Path(tempfile.gettempdir()) / "agri-variants"


def build_variants() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    print("[*] 构建数据 …")
    payload = B.build_payload(pathlib.Path(db.DEFAULT_DB), 120)
    base = B.render(payload, inline_echarts=True)
    print("    基础页 %.2f MB" % (len(base.encode("utf-8")) / 1024 / 1024))

    paths = {}
    for name in THEMES:
        css_path = ROOT / "web" / "themes" / ("%s.css" % name)
        if not css_path.exists():
            print("    [跳过] 缺少 %s" % css_path.name)
            continue
        css = css_path.read_text(encoding="utf-8")
        html = base.replace(
            "</head>",
            '<style data-variant="%s">\n%s\n</style>\n</head>' % (name, css),
            1,
        )
        out = OUT / ("%s.html" % name)
        out.write_text(html, encoding="utf-8")
        paths[name] = out
        print("    %-10s %.2f MB" % (name, len(html.encode("utf-8")) / 1024 / 1024))
    return paths


def shoot(paths: dict) -> None:
    from playwright.sync_api import sync_playwright

    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        for name, path in paths.items():
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("pageerror", lambda e, n=name: errors.append("%s: %s" % (n, e)))
            page.goto(path.as_uri(), wait_until="load")
            page.wait_for_selector(".card", timeout=20000)
            page.wait_for_timeout(1000)
            page.screenshot(path=str(OUT / ("%s-desktop.png" % name)))
            page.locator(".card").first.click()
            page.wait_for_selector("#mask.on", timeout=10000)
            page.wait_for_timeout(1300)
            page.screenshot(path=str(OUT / ("%s-modal.png" % name)))
            page.close()
        browser.close()

    print("\n输出目录：%s" % OUT)
    for f in sorted(OUT.glob("*.png")):
        print("  %-26s %6.1f KB" % (f.name, f.stat().st_size / 1024))
    if errors:
        print("\n页面错误：")
        for e in errors[:6]:
            print("  -", e)


if __name__ == "__main__":
    shoot(build_variants())
