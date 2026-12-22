"""run.py 설정 과정 시험. python tests/setup_test.py"""
import base64
import contextlib
import io
import json
import os
import stat
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import run  # noqa: E402

GOOD = {"t": "good.token.value", "id": "goodid", "sec": "goodsecret"}
MODE = {"down": False}


class H(BaseHTTPRequestHandler):
    def reply(self, code, data):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        ok = self.headers["Authorization"] == f"Bot {GOOD['t']}"
        self.reply(503 if MODE["down"] else 200 if ok else 401, {"id": "1234"})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        want = "Basic " + base64.b64encode(f"{GOOD['id']}:{GOOD['sec']}".encode()).decode()
        self.reply(503 if MODE["down"] else 200 if self.headers["Authorization"] == want else 401, {"access_token": "x"})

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


def main():
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    run.DISCORD = run.BLIZZARD = f"http://127.0.0.1:{srv.server_port}"
    run.ENV = Path(tempfile.mkdtemp()) / ".env"

    env, out = go(["wrong", " ", f'"{GOOD["t"]}"', "badid", "badsecret", GOOD["id"], GOOD["sec"]])
    assert env["DISCORD_TOKEN"] == GOOD["t"] and env["BLIZZARD_CLIENT_SECRET"] == GOOD["sec"]
    assert "client_id=1234" in out and "permissions=3072" in out and "applications.commands" in out
    assert not any(v in out for v in GOOD.values() if v != "goodid"), "비밀 값이 화면에 나옴"
    if os.name != "nt":
        assert stat.S_IMODE(run.ENV.stat().st_mode) == 0o600
    print("통과 틀린 값은 다시 묻고, 맞는 값만 저장하고, 화면에 드러내지 않는다")

    env, _ = go([])
    assert env["BLIZZARD_CLIENT_ID"] == GOOD["id"]
    print("통과 두 번째 실행은 아무것도 묻지 않는다")

    run.ENV.write_text("\ufeff# 메모\r\nDISCORD_TOKEN = \"good.token.value\"\r\nBLIZZARD_CLIENT_ID=goodid\r\nBLIZZARD_CLIENT_SECRET=\r\n", encoding="utf-8")
    env, _ = go([GOOD["sec"]])
    assert env["DISCORD_TOKEN"] == GOOD["t"]
    print("통과 메모장으로 직접 채운 .env를 읽고 빠진 값만 묻는다")

    MODE["down"] = True
    env, out = go([])
    assert "확인할 수 없어" in out
    print("통과 확인 서버가 멈춰도 저장된 값으로 계속한다")


if __name__ == "__main__":
    main()
