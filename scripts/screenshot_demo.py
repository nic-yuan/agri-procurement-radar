# -*- coding: utf-8 -*-
"""对构建产物截图 + 收集 console 错误。"""
import asyncio
import pathlib
import sys

from playwright.async_api import async_playwright

ROOT = pathlib.Path(r"C:\Work\Projects\agri-procurement-radar")
HTML = (ROOT / "docs" / "index.html").as_uri()
OUT = ROOT / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)


async def main():
    errors = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)

        # ---------- 桌面：浅色 ----------
        page = await browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page.on("console", lambda m: errors.append("%s: %s" % (m.type, m.text)) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append("pageerror: %s" % e))
        await page.goto(HTML, wait_until="load")
        await page.wait_for_selector(".card", timeout=20000)
        await page.wait_for_timeout(1200)
        await page.screenshot(path=str(OUT / "01-desktop-light.png"))
        print("卡片数:", await page.locator(".card").count())

        # ---------- 桌面：暗色 ----------
        await page.click("#themeBtn")
        await page.wait_for_timeout(900)
        await page.screenshot(path=str(OUT / "02-desktop-dark.png"))
        await page.click("#themeBtn")
        await page.wait_for_timeout(600)

        # ---------- 详情弹窗 ----------
        await page.locator(".card").first.click()
        await page.wait_for_selector("#mask.on", timeout=10000)
        await page.wait_for_timeout(1400)
        await page.screenshot(path=str(OUT / "03-modal-light.png"))

        # 弹窗内做一次到货价定位
        await page.fill("#myPrice", "2.35")
        await page.click("#locBtn")
        await page.wait_for_timeout(700)
        await page.screenshot(path=str(OUT / "04-modal-locate.png"))

        # ---------- 移动端 ----------
        m = await browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        await m.goto(HTML, wait_until="load")
        await m.wait_for_selector(".card", timeout=20000)
        await m.wait_for_timeout(1200)
        await m.screenshot(path=str(OUT / "05-mobile.png"))

        # ---------- 筛选交互 ----------
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(300)
        await page.click('#lvlChips .chip[data-lvl="低位"]')
        await page.wait_for_timeout(500)
        await page.screenshot(path=str(OUT / "06-filter-low.png"))
        print("筛选后卡片数:", await page.locator(".card").count())

        await browser.close()

    print("\n生成截图：")
    for f in sorted(OUT.glob("*.png")):
        print("  %-24s %6.1f KB" % (f.name, f.stat().st_size / 1024))
    if errors:
        print("\n控制台错误 %d 条：" % len(errors))
        for e in errors[:10]:
            print("  -", e)
        return 1
    print("\n控制台：无错误")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
