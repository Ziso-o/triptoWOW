"""페르소나 4명의 사용 시나리오. python simulator/scenarios.py 를 실행하면 실제 봇 화면을 replay.json으로 기록한다.

사람, 캐릭터, 생각은 모두 지어낸 것이고, 화면은 봇 코드가 실제로 만든 것이다.
"""
import asyncio
import json
from pathlib import Path

from engine import World, ui

PERSONAS = [
    {"id": "miran", "name": "정미란", "age": 39, "hue": 12, "char": "포근 담요", "job": "인간 사제", "level": "9 → 14",
     "who": "게임 자체가 처음", "device": "거실 노트북",
     "about": "친구들이 하자고 해서 시작했다. '던전', '드롭' 같은 말부터 낯설고, 잘못 누르면 남에게 폐가 될까 걱정한다.",
     "goal": "무슨 말인지 이해하고 첫 던전이 언제인지 알기"},
    {"id": "taesik", "name": "오태식", "age": 41, "hue": 205, "char": "묵직 망치", "job": "드워프 전사", "level": "18",
     "who": "예전에 전략 게임만 해 봄", "device": "휴대폰",
     "about": "퇴근길에 휴대폰으로만 접속한다. 긴 글은 넘기고, 띄어쓰기는 거의 하지 않는다.",
     "goal": "오늘 밤 갈 던전 하나 정하기"},
    {"id": "jihoon", "name": "한지훈", "age": 38, "hue": 140, "char": "재빠른 여우", "job": "나이트 엘프 사냥꾼", "level": "24",
     "who": "10년 만에 돌아온 경험자", "device": "듀얼 모니터 PC",
     "about": "파티를 이끈다. 버튼보다 명령어가 편하고, 근거가 없는 추천은 믿지 않는다.",
     "goal": "파티원에게 보여 줄 드롭 정보를 빨리 공유하기"},
    {"id": "yura", "name": "서유라", "age": 40, "hue": 280, "char": "차가운 커피", "job": "노움 마법사", "level": "16",
     "who": "모바일 게임을 여러 개 해 봄", "device": "태블릿",
     "about": "빨리빨리 누르고 안 되면 바로 다른 걸 눌러 본다. 부캐릭터도 키운다.",
     "goal": "반지 구하기, 본캐와 부캐를 오가며 쓰기"},
]
EXPERTS = [
    {"id": "E1", "name": "강도현", "age": 45, "hue": 30, "job": "봇 운영, 보안 엔지니어", "years": "17년",
     "view": "밤에 혼자 켜 두어도 되는가. 비밀 값이 새지 않고, 고장 나면 이유를 말하는가.",
     "verdict": "켜 두어도 된다. 다만 실제 Discord에서 첫 접속을 지켜본 뒤 맡길 것."},
    {"id": "E2", "name": "문서영", "age": 37, "hue": 260, "job": "와우 공격대장, 장비 이론 연구", "years": "클래식부터 14년",
     "view": "이 추천을 초보에게 그대로 믿으라고 해도 되는가. 직업별로 틀린 장비를 권하지 않는가.",
     "verdict": "레벨업 구간의 길잡이로는 충분하다. 60레벨 장비 선택의 최종 근거로는 쓰지 말 것."},
    {"id": "E3", "name": "이선주", "age": 52, "hue": 330, "job": "중장년 사용성, 접근성 연구", "years": "20년",
     "view": "처음 보는 사람이 휴대폰에서 읽고, 다음에 할 일을 스스로 찾는가.",
     "verdict": "첫 화면에서 할 일을 찾을 수 있다. 던전 화면은 여전히 길어 실제 초보자의 관찰이 필요하다."},
]
PEOPLE = {p["id"]: p["name"] for p in PERSONAS} | {"admin": "길드장"}


class Recorder:
    def __init__(self, user):
        self.w, self.user, self.steps = World(), user, []

    def snap(self, act, think, see="", fix=None, press=None, typed=None):
        st = self.w.state(self.user)
        st["messages"] = st["messages"][-5:] if len(st["messages"]) > 5 else st["messages"]
        self.steps.append({"act": act, "think": think, "see": see, "fix": fix, "press": press, "typed": typed, **st})

    async def press(self, label, option=None, **kw):
        m, c, values = self.w.find(self.user, label, option)
        self.steps[-1]["next"] = {"msg": m.id, "id": c.custom_id}
        await self.w.act(self.user, m.id, c.custom_id, values)
        self.snap(f"{option} 선택" if option else f"'{label}' 누름", **kw)

    async def type(self, text, **kw):
        self.steps[-1]["typed"] = text
        await self.w.submit(self.user, text)
        self.snap(f"'{text}' 입력", **kw)

    async def command(self, name, arg=None, **kw):
        self.w.say(self.user, f"/{name}" + (f" 이름:{arg}" if arg else ""))
        await self.w.command(self.user, name, arg)
        self.snap(f"/{name} {arg or ''}".strip(), **kw)


async def miran():
    r = Recorder("miran")
    w = r.w
    w.armory.hidden.add("포근-담요")
    await w.command("admin", "패널설치")
    w.say("jihoon", "미란아 채널 맨 위에 있는 버튼만 누르면 돼")
    r.snap("채널에 들어옴", "버튼이 다섯 개네. '던전이 처음이라면'이 나한테 하는 말 같다.", "명령어를 몰라도 첫 화면에서 할 일을 찾았다.")
    await r.press("용어 보기", think="탱커가 맞아 주고 힐러가 채워 준다. 사제면 내가 힐러구나. '입찰'은 게임에서 본 글자다.",
                  see="게임 창의 버튼 이름과 같은 말이라 바로 연결됐다.", fix="P-04")
    await r.press("레벨 입력", think="내 레벨은 아는 거니까 이건 할 수 있다.", see="입력 칸이 하나뿐이라 망설이지 않았다.")
    await r.type("9", think="아직 못 가는구나. 4레벨만 더 올리면 된다니 목표가 생겼다.",
                 see="못 가는 이유와 다음 목표를 함께 알려 줬다.", fix="L-04")
    await r.press("내 캐릭터", think="이름을 넣으라는 거지? 예시처럼 띄어서.", see="예시를 보고 형식을 이해했다.")
    await r.type("포근 담요", think="내가 뭘 잘못 눌렀나? 아, 10레벨이 넘어야 하는구나. 내 잘못은 아니네.",
                 see="실패했지만 조건을 설명해 자책하지 않았다. '다시 입력'으로 돌아갈 수 있다.", fix="C-04")
    w.armory.hidden.clear()
    getattr(w.armory, 'misses', {}).clear()  # 며칠이 지났다
    w.say("miran", "저 14레벨 됐어요!")
    r.snap("며칠 뒤 14레벨이 되어 돌아옴", "이제 될까?")
    await r.press("다시 입력", think="아까 그 창에서 그대로 하면 되네.")
    await r.type("포근 담요", think="내 캐릭터다! 빈 칸이 이렇게 많았구나.",
                 see="비어 있는 부위를 처음 알았다. 신성 특성을 보고 역할이 힐러로 잡혀 있다.", fix="U-04")
    await r.press("던전을 골라 추천 아이템 보기", "영주의 전당", think="여기서 나오는 걸 보면 되는구나. 목걸이부터 노려 볼까.",
                  see="보스와 아이템 이름이 모두 한국어다. 능력치 자료가 없는 것은 '비교해 볼 만함'으로 구분했다.", fix="X-03")
    return r.steps


async def taesik():
    r = Recorder("taesik")
    w = r.w
    await w.command("admin", "패널설치")
    r.snap("퇴근길에 휴대폰으로 접속", "글은 됐고 맨 위에 초록 버튼.", "가장 위의 초록 버튼을 읽지 않고 눌렀다.")
    await r.press("내 캐릭터", think="이름 넣으라고? 묵직망치.")
    await r.type("묵직망치", think="오, 바로 나오네.", see="띄어쓰기를 빼먹었는데도 찾았다. 호드 도시 안의 던전은 추천에서 빠졌다.", fix="C-02")
    await r.press("던전을 골라 추천 아이템 보기", "죽음의 폐광", think="폐광은 들어 봤다. 해머 좋네. 여기로 가자.",
                  see="맨 위가 전사용 해머다. 이전 버전에서는 지능 지팡이도 함께 추천했다.", fix="U-01")
    await r.press("보스 고르기", "에드윈", think="마지막 보스가 뭘 주는지만 보면 된다.", see="보스를 바꾸자 목록이 짧아졌다.")
    await r.press("파티에 공유", think="애들한테 보여 줘야지.", see="공유한 화면은 모두에게 보이고, 눌러서 바꿀 수 있는 버튼은 빠져 있다.")
    return r.steps


async def jihoon():
    r = Recorder("jihoon")
    w = r.w
    await w.command("admin", "패널설치")
    r.snap("채널에 들어옴", "명령어가 있겠지.")
    await r.command("캐릭터", "재빠른 여우", think="장비 레벨 21이면 대충 맞네. 사격 특성도 나온다.",
                    see="명령어 한 번으로 조회했다. 등록은 따로 눌러야 한다.")
    await r.press("내 캐릭터로 등록", think="매번 이름 치기는 귀찮으니까.")
    await r.command("던전", "폐광", think="민첩 +6이면 바꿀 만하지. 숫자가 보이니까 납득이 간다.",
                    see="추천마다 능력치 차이가 나와 근거를 확인했다.")
    await r.press("다음", think="나머지도 훑어보자.")
    await r.command("아이템", "활", think="종류로도 찾아지네. 사냥꾼이 쓸 수 있다고도 나온다.",
                    see="이름 대신 종류로 찾았다. 이전 버전에서는 이름에 '활'이 들어간 것만 나왔다.", fix="I-02")
    w.armory.cache.clear()
    w.armory.fail = "down"
    await r.command("던전", "통곡", think="비교가 안 뜨는데... 아, 서버 문제라고 적혀 있네.",
                    see="Blizzard 서버가 멈춘 상황. 이유를 밝히고 드롭 목록은 그대로 보여 줬다.", fix="A-04")
    w.armory.fail = None
    await r.command("캐릭터", think="복구됐다. 폐광 말고 통곡의 동굴도 괜찮겠네.")
    await r.press("파티에 공유", think="이거 보고 정하자고 해야지.")
    return r.steps


async def yura():
    r = Recorder("yura")
    w = r.w
    await w.command("admin", "패널설치")
    r.snap("채널에 들어옴", "반지가 하나도 없는데, 어디서 나오지?")
    await r.press("아이템 찾기", think="반지라고 치면 되겠지.")
    await r.type("반지", think="많다. 45레벨짜리는 나한테 필요 없는데.",
                 see="봇이 아직 유라의 레벨을 몰라 순서가 뒤죽박죽이다.", fix="I-02")
    await r.press("내 캐릭터", think="그럼 캐릭터를 등록해 보자.")
    await r.type("차가운 커피", think="던전을 추천해 주네. 그럼 반지는?")
    await r.press("아이템 찾기", think="아까 거 다시.")
    await r.type("반지", think="이제 내 레벨 반지부터 나온다. 이거지.",
                 see="등록한 뒤에는 입을 수 있고 레벨이 가까운 것부터 나온다.", fix="U-02")
    await r.press("내 캐릭터", think="새로고침은 뭐지?")
    await r.press("새로고침", think="안 바뀌네. 아, 로그아웃해야 바뀐다고 바로 위에 써 있구나.",
                  see="연달아 눌러도 서버를 다시 부르지 않는다. 로그아웃 안내를 버튼 바로 위로 옮겨 한 번에 알아챘다.", fix="A-05")
    await r.press("캐릭터 변경", think="부캐도 넣어 보자.")
    await r.type("몰래 간식", think="도적으로 바뀌었다. 역할도 알아서 바뀌네.", see="마법사의 역할이 도적에게 남지 않았다.")
    await r.press("던전 고르기", think="도적은 폐광에서 뭐가 나오지?")
    await r.press("레벨 13~29", "죽음의 폐광", think="해머는 내가 못 쓰니까 안 나오네. 좋다.")
    w.restart()
    r.snap("그사이 봇이 재시작됨", "다음 쪽도 봐야지.")
    await r.press_dead("다음", think="오래된 창이라고? 위에서 다시 열면 되는구나.",
                       see="예전에는 '상호작용 실패'만 떴을 상황이다. 다시 여는 방법을 안내했다.", fix="P-03")
    return r.steps


async def press_dead(self, label, **kw):
    """재시작으로 끊긴 창의 버튼을 누른다."""
    def scan(n):
        if n.get("label") == label:
            return n["custom_id"]
        for c in [*n.get("components", []), *([n["accessory"]] if n.get("accessory") else [])]:
            if hit := scan(c):
                return hit
    for m in reversed(self.w.seen_by(self.user)):
        for n in m.tree or []:
            if cid := scan(n):
                self.steps[-1]["next"] = {"msg": m.id, "id": cid}
                await self.w.act(self.user, m.id, cid)
                self.snap(f"'{label}' 누름", **kw)
                return
Recorder.press_dead = press_dead


async def main():
    out = {"people": PEOPLE, "imported": ui.db.imported, "personas": [], "experts": EXPERTS}
    for p, run in zip(PERSONAS, (miran, taesik, jihoon, yura)):
        steps = await run()
        out["personas"].append({**p, "steps": steps})
        print(p["name"], len(steps), "단계")
    path = Path(__file__).parent / "replay.json"
    path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(path.name, f"{path.stat().st_size / 1024:.0f}KB")
    for p in out["personas"]:
        for s in p["steps"]:
            t = "".join(json.dumps(s["messages"][-1], ensure_ascii=False))
            print(p["name"], "|", s["act"], "|", (s["modal"] or {}).get("title", ""), "|", t[60:60] )


if __name__ == "__main__":
    asyncio.run(main())
