"""한 번에 설치하고 실행한다: python run.py

처음에는 Discord 토큰을 묻고, 맞는지 확인한 뒤 .env에 저장한다.
Blizzard 키는 캐릭터 기능에만 쓰므로 Enter로 건너뛸 수 있다. 없으면 던전과 아이템 조회만 켜진다.
    python run.py --setup   값을 다시 입력 (Enter는 지금 값 유지, Blizzard 키를 나중에 넣을 때도 이것)
    python run.py --check   설정만 확인하고 끝내기
"""
import base64
import getpass
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".env"
VENV = ROOT / ".venv"
DISCORD = "https://discord.com/api/v10"
BLIZZARD = "https://oauth.battle.net/token"
REQUIRED = ("DISCORD_TOKEN",)
OPTIONAL = ("BLIZZARD_CLIENT_ID", "BLIZZARD_CLIENT_SECRET")  # 캐릭터 조회와 장비 기반 추천에만 쓴다
FIELDS = {
    "DISCORD_TOKEN": "Discord 봇 토큰",
    "BLIZZARD_CLIENT_ID": "Blizzard Client ID",
    "BLIZZARD_CLIENT_SECRET": "Blizzard Client Secret",
}
WHERE = {
    "DISCORD_TOKEN": "https://discord.com/developers/applications > 앱 선택 > Bot > Reset Token",
    "BLIZZARD_CLIENT_ID": "https://develop.battle.net > API Access > 클라이언트 선택",
    "BLIZZARD_CLIENT_SECRET": "같은 화면의 Client Secret",
}


def call(url, headers=None, data=None):
    """(상태 코드, JSON). 네트워크가 끊기면 상태 코드는 0."""
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "DiscordBot (triptoWOW, 1.0)", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, {}
    except (OSError, ValueError):
        return 0, {}


def check_discord(token):
    """(결과, 앱 ID). 결과는 True, False(값이 틀림), None(확인 불가)."""
    code, app = call(f"{DISCORD}/oauth2/applications/@me", {"Authorization": f"Bot {token}"})
    return (True, app["id"]) if code == 200 else (False if code == 401 else None, None)


def check_blizzard(cid, secret):
    auth = base64.b64encode(f"{cid}:{secret}".encode()).decode()
    code, _ = call(BLIZZARD, {"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"},
                   b"grant_type=client_credentials")
    return True if code == 200 else False if code in (400, 401) else None


def read_env():
    out = {}
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8-sig").splitlines():
            key, eq, value = line.partition("=")
            if eq and not key.lstrip().startswith("#"):
                out[key.strip()] = value.strip().strip("\"'")
    return out


def write_env(values):
    tmp = ENV.with_name(".env.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.writelines(f"{k}={v}\n" for k, v in values.items())
    tmp.replace(ENV)


def ask(key, keep=None, optional=False):
    """keep이 있으면 Enter는 그 값을 쓴다. optional이면 Enter는 빈 값(건너뛰기)."""
    print(f"\n{FIELDS[key]}\n  찾는 곳: {WHERE[key]}")
    if keep:
        print("  이미 저장된 값이 있습니다. 그대로 쓰려면 Enter만 누르세요.")
    elif optional:
        print("  없으면 Enter만 누르세요. 캐릭터 기능만 빠지고 봇은 켜집니다.")
    while True:
        value = getpass.getpass("  붙여 넣고 Enter (화면에는 보이지 않습니다): ").strip().strip("\"'")
        if not value and (keep or optional):
            return keep or ""
        if value and not any(c.isspace() for c in value):
            return value
        print("  비어 있거나 공백이 섞여 있습니다. 다시 붙여 넣으세요.")


def has_blizzard(env):
    return all(env.get(k) for k in OPTIONAL)


NO_BLIZZARD = ("Blizzard 키 없이 시작합니다. 던전, 레벨, 아이템 찾기는 그대로 되고 캐릭터 조회만 꺼집니다.\n"
               "  나중에 넣으려면 python run.py --setup 을 실행하세요. Discord 토큰은 Enter로 그대로 둘 수 있습니다.")


def configure(force=False):
    """빠진 값만 물어본다. 확인된 값과 초대 주소를 돌려준다.

    Blizzard 키는 선택이다. .env에 두 줄이 모두 비어 있으면 건너뛴 것으로 보고 다시 묻지 않는다.
    --setup(force)은 모두 다시 묻되, Enter를 누르면 지금 값을 그대로 둔다.
    """
    saved = read_env()
    env = {} if force else dict(saved)
    keep = saved if force else {}
    app_id, changed = None, force
    while True:
        if not env.get("DISCORD_TOKEN"):
            env["DISCORD_TOKEN"], changed = ask("DISCORD_TOKEN", keep.pop("DISCORD_TOKEN", None)), True
        ok, app_id = check_discord(env["DISCORD_TOKEN"])
        if ok is not False:
            print("Discord 토큰: " + ("정상" if ok else "지금은 확인할 수 없어 그대로 사용합니다"))
            break
        print("Discord 토큰: 올바르지 않습니다. 다시 입력하세요.")
        env.pop("DISCORD_TOKEN")
    # 두 줄이 모두 비어 있게 저장돼 있으면 예전에 건너뛴 것이다. --setup이 아니면 다시 묻지 않는다
    skipped = not force and all(k in env and not env[k] for k in OPTIONAL)
    while not skipped:
        for key in OPTIONAL:
            if not env.get(key):
                env[key], changed = ask(key, keep.pop(key, None), optional=True), True
                if not env[key]:
                    break  # ID를 건너뛰면 Secret은 묻지 않는다
        if not has_blizzard(env):
            env.update(dict.fromkeys(OPTIONAL, ""))
            break
        ok = check_blizzard(env["BLIZZARD_CLIENT_ID"], env["BLIZZARD_CLIENT_SECRET"])
        if ok is not False:
            print("Blizzard 키: " + ("정상" if ok else "지금은 확인할 수 없어 그대로 사용합니다"))
            break
        print("Blizzard 키: ID나 Secret이 올바르지 않습니다. 다시 입력하거나 Enter로 건너뛰세요.")
        env.pop("BLIZZARD_CLIENT_ID")
        env.pop("BLIZZARD_CLIENT_SECRET")
    if not has_blizzard(env):
        print(NO_BLIZZARD)
    if changed:
        write_env(env)
        print(".env에 저장했습니다. 이 파일은 남에게 보내지 마세요.")
    if app_id:
        # 채널 보기(1024) + 메시지 보내기(2048)만 요청한다
        q = urllib.parse.urlencode({"client_id": app_id, "scope": "bot applications.commands", "permissions": 3072})
        print(f"\n서버에 초대하는 주소 (이미 초대했다면 무시)\n  https://discord.com/oauth2/authorize?{q}")
    return env


def in_venv():
    return Path(sys.prefix).resolve() == VENV.resolve()


def bootstrap():
    """가상 환경을 만들고 필요한 패키지를 설치한 뒤, 그 안에서 다시 실행한다."""
    python = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    stamp, want = VENV / ".installed", (ROOT / "requirements.txt").read_text(encoding="utf-8")
    if not python.exists():
        print("처음 실행이라 필요한 것을 설치합니다. 1~2분 걸립니다.")
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
    if not stamp.exists() or stamp.read_text(encoding="utf-8") != want:
        subprocess.run([str(python), "-m", "pip", "install", "-q", "--disable-pip-version-check",
                        "-r", str(ROOT / "requirements.txt")], check=True)
        stamp.write_text(want, encoding="utf-8")
    try:
        return subprocess.run([str(python), str(ROOT / "run.py"), *sys.argv[1:]]).returncode
    except KeyboardInterrupt:
        return 0


def refresh_names():
    """한국어 이름을 일주일에 한 번 새로 받는다. 실패해도 저장소에 든 이름으로 계속한다."""
    state = Path(os.getenv("STATE_DIR") or ROOT / "var")
    mark = state / "names_synced"
    if mark.exists() and time.time() - mark.stat().st_mtime < 7 * 86400:
        return
    print("\n한국어 이름을 새로 받는 중입니다.")
    done = subprocess.run([sys.executable, str(ROOT / "tools/sync_korean.py")]).returncode == 0
    if done:
        state.mkdir(parents=True, exist_ok=True)
        mark.touch()
    else:
        print("받지 못해 저장된 이름을 씁니다. 봇은 정상으로 동작합니다.")


def main():
    if sys.version_info < (3, 11):
        raise SystemExit("Python 3.11 이상이 필요합니다. https://www.python.org/downloads/")
    if not in_venv() and not os.getenv("NO_VENV"):
        return bootstrap()
    env = {**read_env(), **{k: os.environ[k] for k in FIELDS if os.getenv(k)}}
    if all(env.get(k) for k in REQUIRED) and not sys.stdin.isatty() and "--check" not in sys.argv:
        if not has_blizzard(env):  # 서버나 컨테이너: 토큰만 있으면 묻지 않는다
            print(NO_BLIZZARD)
    else:
        try:
            env = configure(force="--setup" in sys.argv)
        except (EOFError, KeyboardInterrupt):
            print("\n설정을 마치지 않았습니다. 다시 실행하면 이어서 할 수 있습니다.")
            return 1
    if "--check" in sys.argv:
        return 0
    refresh_names()
    os.environ.update({k: env[k] for k in FIELDS if env.get(k)})
    print("\n봇을 시작합니다. 끄려면 Ctrl+C를 누르세요.\n'준비 완료'가 나오면 Discord 채널에서 /패널설치 를 입력하세요.\n")
    sys.path.insert(0, str(ROOT))
    import bot
    bot.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
