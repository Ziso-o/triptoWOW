"""Blizzard 키 없이 Discord 토큰만으로 설치하고 실행하는 경우의 시험. python tests/token_only_test.py

1부는 run.py 설정 과정, 2부는 진짜 discord.py 클라이언트를 가짜 Discord에 붙여 화면을 누른다.
"""
import asyncio
import contextlib
import io
import json
import logging
import os
import sys
import tempfile
import threading
import types
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(1, str(HERE))
for k in ("BLIZZARD_CLIENT_ID", "BLIZZARD_CLIENT_SECRET", "GUILD_ID"):
    os.environ.pop(k, None)

import run  # noqa: E402

TOKEN_OK = "good.token.value"
RESULT = []


def step(name):
    def deco(fn):
        RESULT.append((name, fn))
        return fn
    return deco


# ---------- 1부: run.py ----------
class H(BaseHTTPRequestHandler):
    def reply(self, code, data):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        self.reply(200 if self.headers["Authorization"] == f"Bot {TOKEN_OK}" else 401, {"id": "1234"})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.reply(200, {"access_token": "x"})

    def log_message(self, *_):
        pass


def go(answers, force=False):
    typed = iter(answers)
    run.getpass.getpass = lambda *_a: next(typed)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        env = run.configure(force)
    assert next(typed, None) is None, "묻지 않은 값이 남음"
    return env, out.getvalue()


def setup_part():
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    run.DISCORD = run.BLIZZARD = f"http://127.0.0.1:{srv.server_port}"
    run.ENV = Path(tempfile.mkdtemp()) / ".env"

    env, out = go([TOKEN_OK, ""])  # 토큰만 넣고 Blizzard Client ID에서 Enter
    assert env["DISCORD_TOKEN"] == TOKEN_OK and not run.has_blizzard(env)
    assert "--setup" in out and "아이템" in out, "건너뛴 뒤 무엇이 되고 어떻게 추가하는지 알려야 함"
    saved = run.read_env()
    assert saved["DISCORD_TOKEN"] == TOKEN_OK and saved["BLIZZARD_CLIENT_ID"] == saved["BLIZZARD_CLIENT_SECRET"] == ""
    print("통과 토큰만 넣고 Enter로 Blizzard 키를 건너뛰면 저장하고 넘어간다")

    go([])
    print("통과 건너뛴 뒤 다시 실행하면 Blizzard 키를 또 묻지 않는다")

    env, out = go(["", "newid", "newsecret"], force=True)  # --setup: 토큰은 Enter로 유지, 키만 추가
    assert env["DISCORD_TOKEN"] == TOKEN_OK and env["BLIZZARD_CLIENT_ID"] == "newid"
    assert run.read_env()["BLIZZARD_CLIENT_SECRET"] == "newsecret" and "정상" in out
    print("통과 --setup에서 토큰은 Enter로 두고 Blizzard 키만 나중에 추가한다")

    env, _ = go(["", "", ""], force=True)  # --setup에서 모두 Enter면 지금 값을 그대로 둔다
    assert env["BLIZZARD_CLIENT_ID"] == "newid" and env["DISCORD_TOKEN"] == TOKEN_OK
    print("통과 --setup에서 Enter만 누르면 저장된 값을 지우지 않는다")

    run.ENV.write_text(f"DISCORD_TOKEN={TOKEN_OK}\n", encoding="utf-8")
    go([""])  # 키 줄이 아예 없는 .env: 한 번 묻고, Enter면 넘어간다
    print("통과 토큰만 적은 .env는 Blizzard 키를 한 번만 묻는다")

    # 서버나 컨테이너처럼 입력 창이 없을 때: 묻지 않고 바로 봇을 켠다
    started = {}
    fake = types.ModuleType("bot")
    fake.main = lambda: started.update({k: os.getenv(k) for k in run.FIELDS})
    sys.modules["bot"] = fake
    real_stdin, real_refresh = run.sys.stdin, run.refresh_names
    run.sys.stdin, run.refresh_names = io.StringIO(), lambda: None
    os.environ["NO_VENV"] = "1"
    run.getpass.getpass = lambda *_a: (_ for _ in ()).throw(AssertionError("입력 창이 없는데 물어봄"))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            assert run.main() == 0
    finally:
        run.sys.stdin, run.refresh_names = real_stdin, real_refresh
        del sys.modules["bot"]
        os.environ.pop("NO_VENV")
    assert started["DISCORD_TOKEN"] == TOKEN_OK and not started["BLIZZARD_CLIENT_ID"]
    for k in run.FIELDS:
        os.environ.pop(k, None)
    print("통과 입력 창이 없는 서버에서도 토큰만으로 묻지 않고 봇을 켠다")
    srv.shutdown()


# ---------- 2부: 봇 화면 ----------
class Ctx:
    pass


def text(slot):
    return json.dumps(slot, ensure_ascii=False)


@step("토큰만으로 로그인하고 명령 4개를 등록한다")
async def _(c):
    for _i in range(300):
        if c.fd.commands:
            break
        await asyncio.sleep(.01)
    _path, cmds = next(iter(c.fd.commands.items()))
    assert {x["name"] for x in cmds} == {"캐릭터", "던전", "아이템", "패널설치"}
    s = await c.fd.interact(2, {"id": "500", "name": "패널설치", "type": 1, "guild_id": c.GUILD})
    c.panel = c.fd.message(s["ack"]["data"])


@step("패널의 내 캐릭터 버튼은 입력창 대신 쉬운 안내를 나에게만 보여 준다")
async def _(c):
    b = c.pick(c.panel["components"], "내 캐릭터")
    s = await c.fd.interact(3, {"custom_id": b["custom_id"], "component_type": 2}, message=c.panel)
    assert s["ack"]["type"] == 4 and s["ack"]["data"]["flags"] & 64, s["ack"]["type"]
    body = text(s["ack"])
    assert "켜지지 않았" in body and "--setup" in body and "아이템 찾기는 그대로" in body, body[:400]
    assert "다시 입력" not in body, "키가 없는데 다시 입력하라고 하면 안 된다"


@step("/캐릭터 명령도 같은 안내를 보여 준다 (이름을 붙여도)")
async def _(c):
    for opts in ([], [{"name": "이름", "type": 3, "value": "묵직 망치"}]):
        s = await c.fd.interact(2, {"id": "501", "name": "캐릭터", "type": 1, "guild_id": c.GUILD, "options": opts})
        assert s["ack"]["type"] == 4 and "켜지지 않았" in text(s["ack"])


@step("/던전 자동 완성과 실행이 된다")
async def _(c):
    opt = {"name": "이름", "type": 3, "value": "폐광", "focused": True}
    s = await c.fd.interact(4, {"id": "502", "name": "던전", "type": 1, "guild_id": c.GUILD, "options": [opt]})
    ch = s["ack"]["data"]["choices"]
    assert ch and "죽음의 폐광" in ch[0]["name"], ch
    s = await c.fd.interact(2, {"id": "502", "name": "던전", "type": 1, "guild_id": c.GUILD,
                                "options": [{**opt, "value": ch[0]["value"], "focused": False}]})
    assert "죽음의 폐광" in text(await c.fd.settle(s))


@step("/아이템으로 어느 보스가 주는지 찾는다")
async def _(c):
    s = await c.fd.interact(2, {"id": "503", "name": "아이템", "type": 1, "guild_id": c.GUILD,
                                "options": [{"name": "이름", "type": 3, "value": "지팡이"}]})
    assert s["ack"]["type"] == 4 and "지팡이" in text(s["ack"])


@step("패널의 던전 고르기와 레벨 입력이 된다")
async def _(c):
    b = c.pick(c.panel["components"], "던전 고르기")
    s = await c.fd.interact(3, {"custom_id": b["custom_id"], "component_type": 2}, message=c.panel)
    assert s["ack"]["type"] == 4 and "던전" in text(s["ack"])
    b = c.pick(c.panel["components"], "레벨 입력")
    s = await c.fd.interact(3, {"custom_id": b["custom_id"], "component_type": 2}, message=c.panel)
    assert s["ack"]["type"] == 9


@step("예전에 캐릭터를 등록한 사람도 던전 화면은 장비 비교 없이 열린다")
async def _(c):
    c.ui.save_profile(42, char="묵직-망치", cls=11, level=20)
    s = await c.fd.interact(2, {"id": "502", "name": "던전", "type": 1, "guild_id": c.GUILD,
                                "options": [{"name": "이름", "type": 3, "value": "36"}]})
    assert "장비 비교 없이" in text(await c.fd.settle(s))


@step("Blizzard 서버에는 한 번도 접속하지 않는다")
async def _(c):
    assert not c.calls, c.calls


async def bot_part():
    os.environ["DISCORD_TOKEN"] = "fake.token.for-tests"
    sys.path.insert(2, str(HERE.parent / "simulator"))
    from fake_discord import GUILD, TOKEN, FakeDiscord, pick

    import blizzard
    import bot as botmod
    import ui
    c = Ctx()
    c.GUILD, c.pick, c.ui, c.calls = GUILD, pick, ui, []
    logs = io.StringIO()
    logging.basicConfig(stream=logs, level=logging.INFO, force=True)

    async def no_call(self, *_a):
        c.calls.append("blizzard")
        raise AssertionError("키가 없는데 Blizzard에 접속함")
    blizzard.Armory._fetch = blizzard.Armory._login = no_call
    ui.PROFILE = Path(tempfile.mkdtemp()) / "profiles.json"
    c.fd = FakeDiscord()
    await c.fd.start()
    task = asyncio.create_task(botmod.bot.start(TOKEN))
    try:
        await asyncio.wait_for(c.fd.ready.wait(), 10)
    except TimeoutError:
        if task.done():
            task.result()
        print(logs.getvalue()[-3000:])
        raise
    bad = 0
    for name, fn in RESULT:
        try:
            await fn(c)
            ok, note = True, ""
        except Exception as e:  # noqa: BLE001
            ok, note, bad = False, f"{type(e).__name__}: {e}"[:300], bad + 1
        print("통과" if ok else "실패", name, note)
    assert "캐릭터 조회는 꺼져" in logs.getvalue(), "관리자 화면(로그)에 키가 없다고 알려야 함"
    print("통과 시작 로그에 캐릭터 조회가 꺼져 있다고 남긴다")
    await botmod.bot.close()
    await asyncio.gather(task, return_exceptions=True)
    await c.fd.stop()
    print(f"\n{len(RESULT) - bad}/{len(RESULT)} 통과")
    return bad


def main():
    setup_part()
    return 1 if asyncio.run(bot_part()) else 0


if __name__ == "__main__":
    sys.exit(main())
