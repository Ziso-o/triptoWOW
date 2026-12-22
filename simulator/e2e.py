"""브라우저 시험: 기록을 끝까지 눌러 보고, 직접 써 보기 모드에서 봇을 조작한다. (pip install playwright 필요)
server.py를 켠 뒤 python simulator/e2e.py [주소]"""
import asyncio
import sys

from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080"


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for w, h in ((1440, 900), (390, 844)):
            errors = []
            pg = await b.new_page(viewport={"width": w, "height": h})
            pg.on("pageerror", lambda e: errors.append(str(e)))
            for who in ("miran", "taesik", "jihoon", "yura"):
                await pg.goto(f"{URL}/#{who}")
                await pg.wait_for_selector("#steps [aria-current]")
                total, n = await pg.locator("#steps li").count(), 1
                while n < total:
                    tap = pg.locator(".tap")
                    await (tap.first.click() if await tap.count() else pg.click("#next"))
                    n += 1
                    assert f"{n}/{total}" in await pg.inner_text("#next"), (who, n)
                assert await pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), "가로 넘침"
            await pg.goto(f"{URL}/#taesik")
            await pg.click("[data-m=live]")
            await pg.click("[data-do=reset]")

            async def until(text):
                await pg.wait_for_function("t => document.querySelector('.room').innerText.includes(t)", arg=text, timeout=8000)
            await until("던전 드롭 안내")
            await pg.locator("#log button", has_text="내 캐릭터").first.click()
            await pg.fill("#mt", "묵직망치")
            await pg.click("#modal .dark")
            await until("레벨 18 · 드워프")
            await pg.locator("#log select[aria-label^='던전을 골라']").last.select_option(label="죽음의 폐광")
            await until("스마이트의 거대한 해머")
            await pg.locator("#log button", has_text="파티에 공유").last.click()
            await pg.wait_for_function("!document.querySelector('#log').hasAttribute('aria-busy')")
            await pg.evaluate("location.hash = 'jihoon'")
            await until("묵직 망치 (딜러) 기준")
            assert "나에게만 보임" not in await pg.inner_text("#log"), "남의 개인 창이 보임"
            await pg.fill("#line", "/아이템 <img src=x onerror=alert(1)>")
            await pg.click("#talk button")
            await until("찾는 아이템이 없습니다")
            assert await pg.locator("#log img").count() == 0
            await pg.click("[data-do=restart]")
            await pg.wait_for_timeout(600)
            await pg.locator("#log button", has_text="용어 보기").first.click()
            await until("입찰(Need)")
            assert not errors, errors
            print(f"{w}px 통과")
        await b.close()


asyncio.run(main())
