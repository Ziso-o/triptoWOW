"""자동 QA. python simulator/qa_cases.py [결과.json]   BOT_DIR로 다른 버전의 봇을 지정할 수 있다."""
import asyncio
import json
import random
import sys
from pathlib import Path

import engine
from engine import SimError, World, ui

CASES = []


def case(cid, area, title, sev):
    def deco(fn):
        CASES.append((cid, area, title, sev, fn))
        return fn
    return deco


async def fresh(user="u1", char=None, **kw):
    w = World(**kw)
    await w.command("admin", "패널설치")
    if char:
        await w.press(user, "내 캐릭터")
        await w.submit(user, char)
    return w


def has(w, user, *words):
    t = w.text(user)
    for x in words:
        assert x in t, f"'{x}' 없음: {t[:160]!r}"


def lacks(w, user, *words):
    t = w.text(user)
    for x in words:
        assert x not in t, f"'{x}' 있음"


@case("P-01", "패널", "패널의 다섯 버튼이 모두 응답한다", "치명")
async def _(_):
    w = await fresh()
    for b in ("내 캐릭터", "레벨 입력", "던전 고르기", "아이템 찾기", "용어 보기"):
        await w.press("u1", b)
        w.modals.clear()


@case("P-02", "패널", "봇을 다시 켜도 고정 패널이 동작한다", "치명")
async def _(_):
    w = await fresh()
    w.restart()
    await w.press("u1", "던전 고르기")


@case("P-03", "패널", "봇을 다시 켠 뒤 옛 창을 누르면 다시 여는 방법을 알려 준다", "낮음")
async def _(_):
    w = await fresh()
    await w.press("u1", "던전 고르기")
    m, c, v = w.find("u1", "레벨 13~29", "죽음의 폐광")
    w.restart()
    await w.act("u1", m.id, c.custom_id, v)
    has(w, "u1", "다시 열어")


@case("P-04", "패널", "용어가 한국어 클라이언트의 버튼 이름과 같다 (입찰, 차비)", "보통")
async def _(_):
    w = await fresh()
    await w.press("u1", "용어 보기")
    has(w, "u1", "입찰", "차비")


@case("S-01", "공개 범위", "개인 창은 다른 사람에게 보이지 않는다", "치명")
async def _(_):
    w = await fresh(char="묵직 망치")
    assert not any(m.tree and "묵직" in json.dumps(m.tree, ensure_ascii=False) for m in w.seen_by("u2"))


@case("S-02", "공개 범위", "공유한 화면은 모두에게 보이고 남이 조작할 수 없다", "높음")
async def _(_):
    w = await fresh(char="묵직 망치")
    await w.press("u1", "파티에 공유")
    last = w.seen_by("u2")[-1]
    assert last.to is None and "묵직 망치" in json.dumps(last.tree, ensure_ascii=False)
    assert "custom_id" not in json.dumps(last.tree)


@case("S-03", "공개 범위", "두 사람이 동시에 써도 직업 선택이 섞이지 않는다", "높음")
async def _(_):
    w = await fresh()
    for u, cls in (("u1", "사제"), ("u2", "도적")):
        await w.press(u, "던전 고르기")
        await w.press(u, "레벨 13~29", "죽음의 폐광")
        await w.press(u, "내 직업 고르기", cls)
    has(w, "u1", "사제 기준")
    has(w, "u2", "도적 기준")


@case("L-01", "레벨 입력", "17을 넣으면 맞는 던전 목록이 나온다", "치명")
async def _(_):
    w = await fresh()
    await w.press("u1", "레벨 입력")
    await w.submit("u1", "17")
    has(w, "u1", "죽음의 폐광", "통곡의 동굴")


@case("L-02", "레벨 입력", "0, 61, 글자에는 안내 문구가 나온다", "보통")
async def _(_):
    w = await fresh()
    for bad in ("0", "61", "삼"):
        await w.press("u1", "레벨 입력")
        await w.submit("u1", bad)
        has(w, "u1", "1부터 60")


@case("L-03", "레벨 입력", "'17렙'처럼 단위를 붙여도 받아들인다", "보통")
async def _(_):
    w = await fresh()
    await w.press("u1", "레벨 입력")
    await w.submit("u1", "17렙")
    has(w, "u1", "죽음의 폐광")


@case("L-04", "레벨 입력", "13레벨 전이면 언제부터 갈 수 있는지 알려 준다", "높음")
async def _(_):
    w = await fresh()
    await w.press("u1", "레벨 입력")
    await w.submit("u1", "9")
    has(w, "u1", "13")


@case("L-05", "레벨 입력", "13부터 60까지 모든 레벨에 갈 던전이 있다", "높음")
async def _(_):
    empty = [lv for lv in range(13, 61) if not ui.db.for_level(lv)]
    assert not empty, empty


@case("C-01", "캐릭터", "한 번 등록하면 다음에는 바로 열린다", "치명")
async def _(_):
    w = await fresh(char="묵직 망치")
    has(w, "u1", "묵직 망치", "레벨 18")
    await w.press("u1", "내 캐릭터")
    assert not w.modals
    has(w, "u1", "묵직 망치")


@case("C-02", "캐릭터", "띄어쓰기를 빼먹어도 찾아낸다", "높음")
async def _(_):
    w = await fresh(char="묵직망치")
    has(w, "u1", "레벨 18")


@case("C-03", "캐릭터", "10레벨 미만이면 이유와 조건을 알려 준다", "높음")
async def _(_):
    w = await fresh()
    w.armory.hidden.add("포근-담요")
    await w.press("u1", "내 캐릭터")
    await w.submit("u1", "포근 담요")
    has(w, "u1", "10레벨", "로그아웃")


@case("C-04", "캐릭터", "조회에 실패하면 그 자리에서 다시 입력할 수 있다", "보통")
async def _(_):
    w = await fresh(char="없는 사람")
    last = w.seen_by("u1")[-1]
    assert "custom_id" in json.dumps(last.tree), "다시 입력 버튼 없음"


@case("C-05", "캐릭터", "직업이 다른 캐릭터로 바꾸면 역할도 맞게 바뀐다", "높음")
async def _(_):
    w = await fresh(char="차가운 커피")
    await w.press("u1", "캐릭터 변경")
    await w.submit("u1", "몰래 간식")
    has(w, "u1", "도적", "가면 좋은 던전 (딜러)")


@case("C-06", "캐릭터", "상대 진영 도시 안의 던전은 추천하지 않는다", "높음")
async def _(_):
    w = await fresh(char="묵직 망치")
    lacks(w, "u1", "성난불길 협곡", "로데론의 폐허")
    w = await fresh(char="성난 도끼")
    lacks(w, "u1", "스톰윈드 지하감옥", "영주의 전당")


@case("C-07", "캐릭터", "추천 아이템은 지금 레벨로 착용할 수 있다", "치명")
async def _(_):
    for slug in engine.sample_characters():
        w = await fresh()
        ch = await w.armory.get(slug.replace("-", " "))
        for role in ui.ROLES[ch.cls]:
            for d in ui.db.dungeons.values():
                for iid in ui.advisor.dungeon(d, ch, role):
                    assert ui.db.items[iid]["r"] <= ch.level and ui.db.usable(iid, ch.cls, ch.level), iid


@case("C-08", "캐릭터", "남의 캐릭터를 조회해도 내 등록은 그대로다", "높음")
async def _(_):
    w = await fresh(char="묵직 망치")
    await w.command("u1", "캐릭터", "재빠른 여우")
    has(w, "u1", "재빠른 여우")
    await w.command("u1", "캐릭터")
    has(w, "u1", "묵직 망치")


@case("C-09", "캐릭터", "역할을 바꾸면 추천 기준도 바뀐다", "낮음")
async def _(_):
    w = await fresh(char="묵직 망치")
    await w.press("u1", "내 역할", "탱커")
    has(w, "u1", "가면 좋은 던전 (탱커)")


@case("D-01", "던전", "직업을 고르면 착용할 수 없는 장비가 빠진다", "치명")
async def _(_):
    w = await fresh()
    await w.press("u1", "던전 고르기")
    await w.press("u1", "레벨 13~29", "죽음의 폐광")
    await w.press("u1", "보스 고르기", "에드윈")
    await w.press("u1", "내 직업 고르기", "사제")
    has(w, "u1", "해적의 셔츠")
    lacks(w, "u1", "검은 데피아즈단 갑옷", "섬뜩한 갈고리검")


@case("D-02", "던전", "첫 쪽과 끝 쪽에서 이전, 다음 버튼이 잠긴다", "보통")
async def _(_):
    w = await fresh()
    await w.press("u1", "던전 고르기")
    await w.press("u1", "레벨 13~29", "죽음의 폐광")
    m, prev, _v = w.find("u1", "이전")
    assert prev.disabled
    for _i in range(50):
        if w.find("u1", "다음")[1].disabled:
            break
        await w.press("u1", "다음")
    else:
        raise AssertionError("끝나지 않음")


@case("D-03", "던전", "37개 던전, 보스, 직업의 모든 조합이 Discord 제한 안에 든다", "치명")
async def _(_):
    n = 0
    for d in ui.db.dungeons.values():
        for cls in (None, *ui.CLASSES):
            for b in (None, *(x["n"] for x in d["b"])):
                engine.validate(ui.DungeonView(d["id"], 0, boss=b, cls=cls))
                n += 1
    return f"{n:,}가지 화면"


@case("D-04", "던전", "캐릭터를 등록하면 던전 목록으로 들어가도 추천이 먼저 나온다", "보통")
async def _(_):
    w = await fresh(char="재빠른 여우")
    await w.press("u1", "던전 고르기")
    await w.press("u1", "레벨 13~29", "죽음의 폐광")
    has(w, "u1", "교체 추천", "재빠른 여우")


@case("I-01", "아이템 찾기", "한국어 이름 일부로 찾는다", "치명")
async def _(_):
    w = await fresh()
    await w.press("u1", "아이템 찾기")
    await w.submit("u1", "데피아즈단")
    has(w, "u1", "에드윈 밴클리프")


@case("I-02", "아이템 찾기", "'지팡이', '반지'처럼 종류로도 찾는다", "높음")
async def _(_):
    w = await fresh()
    for q, want in (("지팡이", "양손 · 지팡이"), ("반지", "손가락")):
        assert len(ui.db.search(q)) >= 10, f"'{q}' 결과 {len(ui.db.search(q))}개뿐"
        await w.press("u1", "아이템 찾기")
        await w.submit("u1", q)
        has(w, "u1", want)


@case("I-03", "아이템 찾기", "없는 이름이면 다음에 할 일을 알려 준다", "보통")
async def _(_):
    w = await fresh()
    await w.press("u1", "아이템 찾기")
    await w.submit("u1", "전설의치킨")
    has(w, "u1", "찾는 아이템이 없습니다")


@case("I-04", "아이템 찾기", "입력한 서식 기호와 멘션이 그대로 글자로만 나온다", "보통")
async def _(_):
    w = await fresh()
    await w.press("u1", "아이템 찾기")
    await w.submit("u1", "**@everyone** [x](http://a.b)")
    lacks(w, "u1", "**@everyone**", "](http://a.b)")


@case("I-05", "아이템 찾기", "등록한 캐릭터가 입을 수 있는지 알려 준다", "보통")
async def _(_):
    w = await fresh(char="차가운 커피")
    await w.press("u1", "아이템 찾기")
    await w.submit("u1", "섬뜩한")
    has(w, "u1", "마법사 착용 가능")
    await w.press("u1", "아이템 찾기")
    await w.submit("u1", "검은 데피아즈단 갑옷")
    has(w, "u1", "착용할 수 없")


@case("U-01", "페르소나 발견", "전사에게 지능 지팡이를 추천하지 않는다", "높음")
async def _(_):
    w = await fresh()
    ch = await w.armory.get("묵직 망치")
    assert ui.advisor.compare(5201, ch, "딜러") is None, "붉은 석탄 지팡이 추천됨"
    assert ui.advisor.compare(7230, ch, "딜러"), "스마이트의 거대한 해머는 추천돼야 함"


@case("U-02", "페르소나 발견", "종류로 찾으면 내 레벨에 가까운 것부터 끝까지 넘겨 본다", "높음")
async def _(_):
    w = await fresh(char="차가운 커피")
    await w.press("u1", "아이템 찾기")
    await w.submit("u1", "반지")
    lacks(w, "u1", "착용 레벨 45")
    await w.press("u1", "다음")
    has(w, "u1", "2/")


@case("U-03", "페르소나 발견", "추천 이유가 없는 '교체 추천 부위 0곳' 문구가 나오지 않는다", "낮음")
async def _(_):
    w = await fresh(char="차가운 커피")
    lacks(w, "u1", "부위 0곳")


@case("U-04", "페르소나 발견", "특성을 보고 사제의 기본 역할을 힐러로 잡는다", "보통")
async def _(_):
    w = await fresh(char="포근 담요")
    has(w, "u1", "가면 좋은 던전 (힐러)")


@case("A-01", "API 장애", "캐릭터를 조회하기 전에 먼저 응답해 3초 제한을 지킨다", "치명")
async def _(_):
    w = await fresh(char="묵직 망치")
    w.armory.cache.clear()
    await w.press("u1", "던전 고르기")
    await w.press("u1", "레벨 13~29", "죽음의 폐광")
    await w.command("u1", "던전", "폐광")
    await w.press("u1", "내 캐릭터")
    await w.press("u1", "새로고침")
    assert not w.armory.late, w.armory.late


@case("A-02", "API 장애", "장비 조회만 실패하면 엉뚱한 추천 대신 오류를 알린다", "높음")
async def _(_):
    w = await fresh()
    w.armory.fail = "equipment"
    await w.press("u1", "내 캐릭터")
    await w.submit("u1", "묵직 망치")
    has(w, "u1", "장비 정보를 받지 못했습니다")


@case("A-03", "API 장애", "인증이 만료되면 스스로 다시 로그인한다", "높음")
async def _(_):
    w = await fresh(char="묵직 망치")
    w.armory.cache.clear()
    w.armory.fail = "expired"
    await w.press("u1", "내 캐릭터")
    has(w, "u1", "레벨 18")


@case("A-04", "API 장애", "Blizzard 서버가 멈추면 던전 화면이 이유를 밝히고 일반 목록을 보여 준다", "보통")
async def _(_):
    w = await fresh(char="묵직 망치")
    w.armory.cache.clear()
    w.armory.fail = "down"
    await w.press("u1", "던전 고르기")
    await w.press("u1", "레벨 13~29", "죽음의 폐광")
    has(w, "u1", "캐릭터 정보를 불러오지 못해")


@case("A-05", "API 장애", "새로고침을 연달아 눌러도 API를 반복 호출하지 않는다", "보통")
async def _(_):
    w = await fresh(char="묵직 망치")
    before = w.armory.calls
    for _i in range(5):
        await w.press("u1", "새로고침")
    assert w.armory.calls - before <= 4, f"{w.armory.calls - before}회 호출"


@case("R-01", "저장", "저장 파일이 깨져도 원본을 남긴다", "보통")
async def _(_):
    w = await fresh(char="묵직 망치")
    w.profile.write_text('{"u2": {"char": "재빠른-여우"', encoding="utf-8")
    await w.press("u1", "레벨 입력")
    ui.save_profile("u1", cls=1)
    kept = [p for p in w.profile.parent.iterdir() if "재빠른-여우" in p.read_text(encoding="utf-8")]
    assert kept, "깨진 파일을 덮어써 다른 사람의 등록이 사라짐"


@case("M-01", "무작위", "네 명이 무작위로 3,000번 눌러도 오류가 없다", "치명")
async def _(_):
    rnd, w = random.Random(7), await fresh()
    words = ["묵직 망치", "차가운 커피", "17", "검", "", "없는 사람", "60", "재빠른여우", "반지"]
    for _i in range(3000):
        u = f"u{rnd.randint(1, 4)}"
        if u in w.modals:
            try:
                await w.submit(u, rnd.choice(words))
            except SimError as e:
                if str(e) != "필수 입력":
                    raise
            continue
        pool = [(m, c) for m in w.seen_by(u)[-3:] + w.messages[:1] if m.view for c in m.view.walk_children()
                if getattr(c, "custom_id", None) and not getattr(c, "disabled", False)]
        m, c = rnd.choice(pool)
        await w.act(u, m.id, c.custom_id, [rnd.choice(c.options).value] if isinstance(c, ui.ui.Select) else None)
        if len(w.messages) > 60:
            del w.messages[1:20]


async def main(out=None):
    rows = []
    for cid, area, title, sev, fn in CASES:
        note = ""
        try:
            note, ok = await fn(None) or "", True
        except Exception as e:  # noqa: BLE001 - 어떤 예외든 실패로 기록한다
            note, ok = f"{type(e).__name__}: {e}"[:220], False
        rows.append({"id": cid, "area": area, "title": title, "sev": sev, "ok": ok, "note": note})
        print("통과" if ok else "실패", cid, title, "" if ok else f"\n      {note}")
    print(f"\n{sum(r['ok'] for r in rows)}/{len(rows)} 통과")
    if out:
        Path(out).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return sum(not r["ok"] for r in rows)


if __name__ == "__main__":
    files = [a for a in sys.argv[1:] if not a.startswith("--")]
    failed = asyncio.run(main(files[0] if files else None))
    sys.exit(1 if failed and "--strict" in sys.argv else 0)
