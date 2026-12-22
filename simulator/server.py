"""모의 채팅 서버. python simulator/server.py 실행 후 http://localhost:8080

Discord 토큰과 Blizzard 키 없이 봇의 실제 화면 코드를 브라우저에서 눌러 본다. 외부에 공개하지 말 것(로그인이 없다).
"""
import asyncio
import os
from pathlib import Path

from aiohttp import web

import scenarios
from engine import SimError, World, bot

HERE = Path(__file__).parent
USERS = {p["id"] for p in scenarios.PERSONAS}
world, lock = None, asyncio.Lock()


async def reset():
    global world
    world = World(latency=0.25)
    await world.command("admin", "패널설치")


async def api(request):
    body = await request.json()
    user, what = body.get("user"), body.get("do")
    if user not in USERS:
        return web.json_response({"error": "없는 사용자"}, status=400)
    error = None
    async with lock:
        try:
            if what == "act":
                await world.act(user, int(body["msg"]), body["id"], body.get("values"))
            elif what == "submit":
                await world.submit(user, str(body.get("text", ""))[:200])
            elif what == "cancel":
                world.modals.pop(user, None)
            elif what == "say":
                text = str(body.get("text", "")).strip()[:300]
                name, _, arg = text.removeprefix("/").partition(" ")
                arg = arg.removeprefix("이름:").strip() or None
                if text.startswith("/") and name in ("캐릭터", "던전", "아이템"):
                    if name == "아이템" and not arg:
                        raise SimError("아이템 이름을 함께 입력하세요. 예: /아이템 반지")
                    world.say(user, text)
                    await world.command(user, name, arg)
                elif text.startswith("/"):
                    raise SimError("쓸 수 있는 명령: /캐릭터, /던전, /아이템")
                elif text:
                    world.say(user, text)
            elif what == "restart":
                world.restart()
            elif what == "outage":
                world.armory.fail = None if world.armory.fail else "down"
                world.armory.cache.clear()
            elif what == "reset":
                await reset()
        except SimError as e:
            error = str(e)
        return web.json_response({**world.state(user), "error": error, "outage": world.armory.fail == "down"})


async def page(request):
    name = request.match_info.get("name") or "index.html"
    if name not in ("index.html", "replay.json", "qa.json"):
        raise web.HTTPNotFound
    return web.FileResponse(HERE / name)


async def main():
    await reset()
    app = web.Application()
    app.router.add_post("/api", api)
    app.router.add_get("/", page)
    app.router.add_get("/{name}", page)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", "8080"))
    await web.TCPSite(runner, "127.0.0.1", port).start()
    print(f"http://localhost:{port}  (끄기: Ctrl+C)")
    await asyncio.Event().wait()


if __name__ == "__main__":
    assert bot
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
