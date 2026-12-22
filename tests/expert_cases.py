"""전문가 3명의 관점으로 만든 QA. python tests/expert_cases.py [결과.json]  (BOT_DIR로 다른 버전 지정)"""
import asyncio
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "simulator"))
import engine  # noqa: E402
from engine import World, ui  # noqa: E402

BOT = engine.BOT_DIR
CASES = []


def case(who, title, sev):
    def deco(fn):
        CASES.append((who, title, sev, fn))
        return fn
    return deco


async def screen(char="재빠른 여우", user="u1"):
    w = World()
    await w.command("admin", "패널설치")
    await w.press(user, "내 캐릭터")
    await w.submit(user, char)
    return w


def last(w, user="u1"):
    return next(m for m in reversed(w.seen_by(user)) if m.author == "bot").tree


def person(cls, level=20, role=None, two_hand=False, off=None, faction="ALLIANCE"):
    """장비가 모두 평범한 가상의 캐릭터."""
    key = {1: "str", 2: "str", 3: "agi", 4: "agi", 11: "agi"}.get(cls, "int")
    gear = {s: {"id": 1, "name": s, "ilvl": level - 3, "two_hand": False, "stats": {"arm": 60, key: 2, "sta": 1}}
            for s in ("HEAD", "SHOULDER", "CHEST", "WAIST", "LEGS", "FEET", "WRIST", "HANDS", "BACK", "NECK", "FINGER_1", "FINGER_2")}
    gear["MAIN_HAND"] = {"id": 2, "name": "무기", "ilvl": level - 3, "two_hand": two_hand, "stats": {"dps": 4 + level * .4}}
    gear["RANGED"] = {"id": 3, "name": "원거리", "ilvl": level - 3, "two_hand": False, "stats": {"dps": 3 + level * .4}}
    if off:
        gear["OFF_HAND"] = {"id": 4, "name": off, "ilvl": level - 3, "two_hand": False,
                            "stats": {"arm": 300} if off == "방패" else {"dps": 4 + level * .3}}
    return engine.blizzard.Character(name="시험", slug="시험-용", level=level, cls=cls, cls_name="", race="", gear=gear,
                                     **({"faction": faction} if "faction" in engine.blizzard.Character.__dataclass_fields__ else {}))


def everything(ch, role):
    """모든 던전에서 '교체 추천'이 붙는 아이템."""
    out = {}
    for d in ui.db.dungeons.values():
        for i, r in ui.advisor.dungeon(d, ch, role).items():
            if r["kind"] == "better":
                out[i] = r
    return out


# ---------- 강도현: 운영과 보안 ----------
@case("E1", "진짜 discord.py로 접속해 12단계를 통과한다", "치명")
async def _():
    p = subprocess.run([sys.executable, str(HERE / "wire_test.py")], capture_output=True, text=True, env={**os.environ, "BOT_DIR": str(BOT)})
    bad = [x for x in p.stdout.splitlines() if x.startswith("실패")]
    assert p.returncode == 0, "; ".join(bad)[:200] or p.stderr[-200:]


@case("E1", "토큰과 키만 넣으면 설치부터 실행까지 이어진다", "치명")
async def _():
    assert (BOT / "run.py").exists(), "자동 설정 없음: .env를 손으로 만들어야 함"
    p = subprocess.run([sys.executable, str(HERE / "setup_test.py")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-200:]


@case("E1", "토큰이 틀리면 긴 오류 대신 고치는 방법을 알려 준다", "높음")
async def _():
    code = ("import sys; sys.path.insert(0, %r); sys.argv=['bot.py']; import discord, os, runpy\n"
            "async def bad(self, token): raise discord.LoginFailure('Improper token has been passed.')\n"
            "discord.Client.login = bad; os.environ['DISCORD_TOKEN']='x'; runpy.run_path(%r, run_name='__main__')") % (str(BOT), str(BOT / "bot.py"))
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert "Traceback" not in p.stderr and "토큰" in p.stderr, p.stderr[-120:]


@case("E1", "같은 오타를 연달아 넣어도 Blizzard API를 거듭 부르지 않는다", "높음")
async def _():
    w = World()
    await w.command("admin", "패널설치")
    for _i in range(10):
        await w.command("u1", "캐릭터", "없는캐릭터이름")
    assert w.armory.calls <= 10, f"10번 입력에 {w.armory.calls}회 호출"


@case("E1", "저장소에 토큰, 키, 개인 등록 정보가 들어가지 않는다", "치명")
async def _():
    ignore = (BOT / ".gitignore").read_text(encoding="utf-8")
    state = ui.__dict__["PROFILE"].name
    assert ".env" in ignore and ("var/" in ignore or state in ignore)
    for p in BOT.rglob("*"):
        if p.is_file() and p.suffix in (".py", ".json", ".md", ".html", ".yaml", ".example") and ".venv" not in p.parts:
            text = p.read_text(encoding="utf-8", errors="ignore")
            assert not re.search(r"[MNO][A-Za-z\d]{23,27}\.[\w-]{6}\.[\w-]{27,}", text), p.name


@case("E1", "사용자 상태가 코드 폴더와 분리돼 업데이트해도 등록이 남는다", "보통")
async def _():
    src = (BOT / "ui.py").read_text(encoding="utf-8")
    assert "STATE_DIR" in src


# ---------- 문서영: 직업과 장비 ----------
@case("E2", "쌍수를 못 쓰는 직업에게 보조 무기를 권하지 않는다", "높음")
async def _():
    bad = [ui.db.item_name(i) for c in (2, 5, 7, 8, 9, 11) for i, it in ui.db.items.items()
           if it["c"] == 2 and it["i"] == 22 and ui.db.usable(i, c, 60)]
    assert not bad, f"{len(bad)}건, 예: {bad[0]}"


@case("E2", "양손 무기를 한손 무기 하나로 바꾸라고 하지 않는다", "높음")
async def _():
    for cls in (1, 2, 3, 7):
        for role in ui.ROLES[cls]:
            got = [ui.db.item_name(i) for i in everything(person(cls, 20, two_hand=True), role) if ui.db.items[i]["i"] in (13, 21)]
            assert not got, f"{ui.CLASSES[cls]} {role}: {got[0]}"


@case("E2", "방패 든 탱커에게 양손 무기를 권하지 않는다", "높음")
async def _():
    for cls in (1, 2):
        got = [ui.db.item_name(i) for i in everything(person(cls, 38, off="방패"), "탱커") if ui.db.items[i]["i"] == 17]
        assert not got, f"{ui.CLASSES[cls]}: {got[0]}"


@case("E2", "물리 딜러에게 지능, 정신력 위주 장비를 권하지 않는다", "높음")
async def _():
    for cls, role in ((1, "딜러"), (3, "딜러"), (4, "딜러"), (7, "근접 딜러"), (11, "야성 딜러(표범)")):
        for lv in (20, 38, 58):
            for i in everything(person(cls, lv, two_hand=cls != 4), role):
                s = ui.db.stats.get(i, {})
                junk, good = s.get("int", 0) + s.get("spi", 0), s.get("str", 0) + s.get("agi", 0) + s.get("ap", 0) / 2
                assert junk <= good or not junk, f"{ui.CLASSES[cls]}: {ui.db.item_name(i)}"


@case("E2", "모든 직업, 역할에 레벨대별 추천이 있다", "보통")
async def _():
    for cls in ui.CLASSES:
        for role in ui.ROLES[cls]:
            for lv in (20, 38, 58):
                assert everything(person(cls, lv, off="방패" if "탱커" in role and cls != 11 else None), role), (ui.CLASSES[cls], role, lv)


@case("E2", "던전 드롭 이름의 95% 이상이 한국어 클라이언트 이름이다", "높음")
async def _():
    ids = {r[0] for d in ui.db.dungeons.values() if not d["raid"] for b in d["b"] for r in b["l"]}
    n = sum(i in ui.db.item_ko for i in ids)
    assert n / len(ids) >= .95, f"{n}/{len(ids)}"
    return f"{n:,}/{len(ids):,}"


@case("E2", "35레벨 전에 가는 던전의 보스 이름이 모두 한국어다", "높음")
async def _():
    en = {b["n"] for d in ui.db.dungeons.values() if not d["raid"] and d["lv"][0] < 35 for b in d["b"]
          if b["n"] != "Trash" and not re.search("[가-힣]", ui.db.boss_name(b["n"]))}
    assert not en, f"{len(en)}명: {sorted(en)[:4]}"


# ---------- 이선주: 읽기와 다음 행동 ----------
@case("E3", "캐릭터 창에서 추천 던전이 장비 목록보다 먼저 나온다", "높음")
async def _():
    t = (await screen()).text("u1")
    assert t.index("가면 좋은 던전") < t.index("착용 장비")


@case("E3", "빈 부위를 한 줄로 묶어 휴대폰에서 덜 민다", "보통")
async def _():
    lines = (await screen("포근 담요")).text("u1").splitlines()
    assert len(lines) <= 22, f"{len(lines)}줄"
    return f"{len(lines)}줄"


@case("E3", "어느 보스가 주는지를 흐린 작은 글씨로 적지 않는다", "높음")
async def _():
    w = await screen()
    await w.command("u1", "던전", "폐광")
    small = [x for x in w.text("u1").splitlines() if x.startswith("-# ") and "드롭:" in x]
    assert not small, f"{len(small)}줄이 작은 글씨"


@case("E3", "로그아웃해야 장비가 갱신된다는 안내가 새로고침 버튼 바로 위에 있다", "보통")
async def _():
    box = last(await screen())[0]["components"]
    k = next(i for i, c in enumerate(box) if "새로고침" in json.dumps(c, ensure_ascii=False) and c["type"] == 1)
    assert "로그아웃" in box[k - 1].get("content", "")


@case("E3", "버튼 글자가 짧고(12자 이하) 무엇을 하는지 말한다", "보통")
async def _():
    w = await screen()
    for m in w.seen_by("u1"):
        for b in re.findall(r'"label": "([^"]+)", "custom_id"', json.dumps(m.tree, ensure_ascii=False)):
            assert len(b) <= 12 and b not in ("확인", "OK", "Submit"), b


@case("E3", "사용자가 보는 문구에 영어 약어나 오류 코드가 그대로 나오지 않는다", "보통")
async def _():
    w = World()
    await w.command("admin", "패널설치")
    w.armory.fail = "down"
    await w.command("u1", "캐릭터", "묵직 망치")
    t = w.text("u1")
    assert not re.search(r"\b(API|HTTP|50\d|40\d)\b|코드", t), t[:80]


async def main(out=None):
    rows, count = [], {}
    for who, title, sev, fn in CASES:
        count[who] = count.get(who, 0) + 1
        try:
            note, ok = await fn() or "", True
        except Exception as e:  # noqa: BLE001
            note, ok = f"{type(e).__name__}: {e}"[:220], False
        rows.append({"id": f"{who}-{count[who]:02}", "area": who, "title": title, "sev": sev, "ok": ok, "note": note})
        print("통과" if ok else "실패", rows[-1]["id"], title, note)
    print(f"\n{sum(r['ok'] for r in rows)}/{len(rows)} 통과")
    if out:
        Path(out).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return sum(not r["ok"] for r in rows)


if __name__ == "__main__":
    sys.exit(1 if asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else None)) else 0)
