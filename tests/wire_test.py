"""discord.py 실제 접속 시험. python tests/wire_test.py"""
import asyncio
import json
import logging
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.getenv("BOT_DIR") or str(Path(__file__).resolve().parent.parent))
sys.path.insert(1, str(Path(__file__).resolve().parent))
sys.path.insert(2, str(Path(__file__).resolve().parent.parent / "simulator"))
os.environ["DISCORD_TOKEN"] = "fake.token.for-tests"
os.environ.pop("GUILD_ID", None)
from fake_discord import GUILD, TOKEN, FakeDiscord, pick  # noqa: E402

import blizzard  # noqa: E402
import bot as botmod  # noqa: E402
import ui  # noqa: E402
from engine import sample_characters  # noqa: E402

RESULT = []


def step(name):
    def deco(fn):
        RESULT.append((name, fn))
        return fn
    return deco


class Ctx:
    pass


@step("로그인하고 서버에 명령 4개를 등록한다")
async def _(c):
    for _i in range(300):
        if c.fd.commands:
            break
        await asyncio.sleep(.01)
    path, cmds = next(iter(c.fd.commands.items()))
    assert GUILD in path, f"서버가 아니라 전체 명령으로 등록됨(반영이 늦음): {path}"
    assert {x["name"] for x in cmds} == {"캐릭터", "던전", "아이템", "패널설치"}
    panel = next(x for x in cmds if x["name"] == "패널설치")
    assert str(panel["default_member_permissions"]) == "32", "패널설치는 서버 관리 권한 필요"


@step("메시지 내용 권한(특수 권한)을 요구하지 않는다")
async def _(c):
    assert not c.fd.intents & ((1 << 15) | (1 << 1) | (1 << 8)), c.fd.intents


@step("/패널설치가 공개 메시지로 패널을 올린다")
async def _(c):
    s = await c.fd.interact(2, {"id": "500", "name": "패널설치", "type": 1, "guild_id": GUILD})
    c.panel = c.fd.message(s["ack"]["data"])
    assert not s["ack"]["data"]["flags"] & 64


@step("재시작 뒤 처음 보는 패널의 버튼도 동작한다 (고정 custom_id)")
async def _(c):
    b = pick(c.panel["components"], "내 캐릭터")
    old = {**c.panel, "id": "777"}  # 이 봇 프로세스가 보낸 적 없는 메시지
    c.modal = await c.fd.interact(3, {"custom_id": b["custom_id"], "component_type": 2}, message=old)
    assert c.modal["ack"]["type"] == 9


@step("입력창을 제출하면 먼저 응답하고 캐릭터 창을 보낸다")
async def _(c):
    m = c.modal["ack"]["data"]
    box = m["components"][0]["component"]
    s = await c.fd.interact(5, {"custom_id": m["custom_id"], "components": [
        {"type": 18, "id": 1, "component": {"type": 4, "id": 2, "custom_id": box["custom_id"], "value": "묵직망치"}}]})
    assert s["ack"]["type"] == 5 and s["ack"]["data"]["flags"] & 64, "본인에게만 보여야 함"
    body = await c.fd.settle(s)
    assert "묵직 망치" in json.dumps(body, ensure_ascii=False)
    c.mine = s["sent"]


@step("방금 받은 창의 메뉴로 던전 화면을 연다")
async def _(c):
    sel = pick(c.mine["components"], "던전을 골라")
    s = await c.fd.interact(3, {"custom_id": sel["custom_id"], "component_type": 3, "values": [sel["options"][0]["value"]]}, message=c.mine)
    assert s["ack"]["type"] == 7
    c.dungeon = {**c.mine, "components": s["ack"]["data"]["components"]}


@step("공유 버튼은 공개 메시지를 새로 올린다")
async def _(c):
    b = pick(c.dungeon["components"], "파티에 공유")
    s = await c.fd.interact(3, {"custom_id": b["custom_id"], "component_type": 2}, message=c.dungeon)
    assert s["ack"]["type"] == 4 and not s["ack"]["data"]["flags"] & 64


@step("/던전 자동 완성과 실행")
async def _(c):
    opt = {"name": "이름", "type": 3, "value": "폐광", "focused": True}
    s = await c.fd.interact(4, {"id": "501", "name": "던전", "type": 1, "guild_id": GUILD, "options": [opt]})
    ch = s["ack"]["data"]["choices"]
    assert ch and "죽음의 폐광" in ch[0]["name"], ch
    s = await c.fd.interact(2, {"id": "501", "name": "던전", "type": 1, "guild_id": GUILD, "options": [{**opt, "value": ch[0]["value"], "focused": False}]})
    assert "죽음의 폐광" in json.dumps(await c.fd.settle(s), ensure_ascii=False)


@step("사라진 창의 버튼을 누르면 3초 안에 다시 여는 방법을 안내한다")
async def _(c):
    s = await c.fd.interact(3, {"custom_id": "0" * 32, "component_type": 2}, message={**c.panel, "id": "888"})
    assert "다시 열어" in json.dumps(s["ack"], ensure_ascii=False)


@step("코드에서 예상 못한 오류가 나도 사용자에게 안내한다")
async def _(c):
    real = ui.db.search_dungeons
    ui.db.search_dungeons = lambda *_a, **_k: 1 / 0
    try:
        s = await c.fd.interact(2, {"id": "501", "name": "던전", "type": 1, "guild_id": GUILD, "options": [{"name": "이름", "type": 3, "value": "폐광"}]})
    finally:
        ui.db.search_dungeons = real
    assert "문제가 생겼" in json.dumps(s["ack"], ensure_ascii=False)
    build = ui.ListView.__init__
    ui.ListView.__init__ = lambda *_a, **_k: 1 / 0
    try:
        b = pick(c.panel["components"], "던전 고르기")
        s = await c.fd.interact(3, {"custom_id": b["custom_id"], "component_type": 2}, message=c.panel)
    finally:
        ui.ListView.__init__ = build
    assert "문제가 생겼" in json.dumps(s["ack"], ensure_ascii=False)


@step("새 서버에 초대되면 재시작 없이 명령을 등록한다")
async def _(c):
    joined = c.fd.guild("2222") | {"channels": []}
    joined.pop("unavailable")  # 새로 초대된 서버에는 이 값이 없다
    await c.fd.emit("GUILD_CREATE", joined)
    for _i in range(300):
        if any("2222" in p for p in c.fd.commands):
            return
        await asyncio.sleep(.01)
    raise AssertionError("명령이 등록되지 않음")


@step("로그에 토큰과 키가 남지 않는다")
async def _(c):
    text = c.logs.getvalue()
    assert text and TOKEN not in text and "secret-for-tests" not in text


async def main():
    import io
    c = Ctx()
    c.logs = io.StringIO()
    logging.basicConfig(stream=c.logs, level=logging.DEBUG, force=True)
    os.environ.update(BLIZZARD_CLIENT_ID="id-for-tests", BLIZZARD_CLIENT_SECRET="secret-for-tests")
    people = sample_characters()

    async def fetch(self, path):
        from urllib.parse import unquote
        await asyncio.sleep(.8)  # 느린 API
        name, _, tail = unquote(path).partition("/")
        who = people.get(name, {})
        return (200, who[tail]) if tail in who else (404, None)

    async def login(self):
        self.token, self.token_until = "x", 9e12
    blizzard.Armory._fetch, blizzard.Armory._login = fetch, login
    ui.PROFILE = Path(tempfile.mkdtemp()) / "profiles.json"
    c.fd = FakeDiscord()
    await c.fd.start()
    client = botmod.bot
    task = asyncio.create_task(client.start(TOKEN))
    try:
        await asyncio.wait_for(c.fd.ready.wait(), 10)
    except TimeoutError:
        if task.done():
            task.result()
        print(c.logs.getvalue()[-3000:], *[x[1:3] for x in c.fd.log], sep="\n")
        raise
    bad = 0
    rows = []
    for name, fn in RESULT:
        try:
            await fn(c)
            ok, note = True, ""
        except Exception as e:  # noqa: BLE001
            ok, note, bad = False, f"{type(e).__name__}: {e}"[:300], bad + 1
        rows.append({"title": name, "ok": ok, "note": note})
        print("통과" if ok else "실패", name, note)
    await client.close()
    await asyncio.gather(task, return_exceptions=True)
    await c.fd.stop()
    print(f"\n{len(RESULT) - bad}/{len(RESULT)} 통과")
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return bad


if __name__ == "__main__":
    sys.exit(1 if asyncio.run(main()) else 0)
