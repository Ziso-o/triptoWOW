"""Discord 없이 봇의 실제 화면 코드를 돌리는 모의 채팅 서버 엔진.

ui.py, bot.py의 진짜 콜백을 가짜 interaction으로 호출하고, 보내는 화면마다 Discord 제한을 검사한다.
가짜인 것은 채팅 서버와 캐릭터 API 응답뿐이다.
"""
import asyncio
import importlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
BOT_DIR = Path(os.getenv("BOT_DIR", HERE.parent)).resolve()
sys.path.insert(0, str(BOT_DIR))
ui = importlib.import_module("ui")
bot = importlib.import_module("bot")
blizzard = importlib.import_module("blizzard")


class SimError(Exception):
    """실제 Discord라면 '상호작용 실패'나 API 오류가 났을 상황."""


# ---------- 가짜 캐릭터 API ----------
def _piece(slot, iid, name, lv, inv="X", dps=None, armor=None, **stats):
    out = {"item": {"id": iid}, "slot": {"type": slot}, "name": name, "level": {"value": lv},
           "inventory_type": {"type": inv}, "stats": [{"type": {"type": k}, "value": v} for k, v in stats.items()]}
    if dps:
        out["weapon"] = {"dps": {"value": dps}}
    if armor:
        out["armor"] = {"value": armor}
    return out


def _char(name, level, race, cid, cname, ilvl, gear, spec=None, points=0, guild="퇴근 후 던전", faction="ALLIANCE"):
    first, last = name.split()
    return {"": {"name": first, "surname": last, "level": level, "equipped_item_level": ilvl, "race": {"name": race},
                 "faction": {"type": faction}, "character_class": {"id": cid, "name": cname}, "guild": {"name": guild}},
            "equipment": {"equipped_items": gear},
            "specializations": {"specialization_groups": [{"is_active": True, "specializations": [
                {"specialization_name": spec, "spent_points": points}] if spec else []}]}}


def sample_characters():
    """네 페르소나의 캐릭터. 모두 지어낸 값이다."""
    p = _piece
    return {
        "포근-담요": _char("포근 담요", 14, "인간", 5, "사제", 9, [
            p("CHEST", 1, "수련사제의 로브", 5, armor=9), p("LEGS", 2, "해진 천 바지", 10, armor=12),
            p("MAIN_HAND", 3, "수련생의 지팡이", 9, "TWOHWEAPON", dps=5.2, INTELLECT=1), p("FEET", 4, "천 덧신", 8, armor=7)],
            "신성", 5),
        "묵직-망치": _char("묵직 망치", 18, "드워프", 1, "전사", 15, [
            p("HEAD", 5, "녹슨 투구", 14, armor=80), p("CHEST", 6, "이음매 사슬 조끼", 16, armor=140, STAMINA=2),
            p("LEGS", 7, "사슬 다리보호구", 15, armor=118, STRENGTH=1), p("WAIST", 8, "사슬 허리띠", 14, armor=70),
            p("MAIN_HAND", 9, "무거운 망치", 17, "TWOHWEAPON", dps=11.4, STRENGTH=2), p("BACK", 10, "여행자 망토", 12, armor=11)],
            "무기", 9),
        "재빠른-여우": _char("재빠른 여우", 24, "나이트 엘프", 3, "사냥꾼", 21, [
            p("CHEST", 11, "추적자의 조끼", 22, armor=88, AGILITY=5, STAMINA=2), p("LEGS", 12, "추적자의 다리보호구", 21, armor=76, AGILITY=4),
            p("HANDS", 13, "사냥 장갑", 20, armor=52, AGILITY=3), p("FEET", 14, "가벼운 가죽 장화", 18, armor=55, AGILITY=2),
            p("MAIN_HAND", 15, "숲 창", 22, "TWOHWEAPON", dps=15.1, AGILITY=4), p("RANGED", 16, "느릅나무 장궁", 20, "RANGED", dps=10.2),
            p("FINGER_1", 17, "은가락지", 18, AGILITY=1), p("BACK", 18, "이끼 망토", 19, armor=16, AGILITY=1)], "사격", 15),
        "차가운-커피": _char("차가운 커피", 16, "노움", 8, "마법사", 14, [
            p("CHEST", 19, "초보 마법사 로브", 14, armor=16, INTELLECT=2), p("LEGS", 20, "마법사 바지", 13, armor=14),
            p("MAIN_HAND", 21, "참나무 지팡이", 15, "TWOHWEAPON", dps=8.1, INTELLECT=2, SPIRIT=1), p("RANGED", 22, "약한 마법봉", 12, "RANGEDRIGHT", dps=11.0)],
            "냉기", 7),
        "몰래-간식": _char("몰래 간식", 22, "인간", 4, "도적", 18, [
            p("CHEST", 23, "그늘 조끼", 19, armor=80, AGILITY=3), p("MAIN_HAND", 24, "날카로운 단검", 20, "WEAPON", dps=11.0),
            p("OFF_HAND", 25, "작은 단검", 17, "WEAPON", dps=9.0), p("FEET", 26, "살금살금 장화", 18, armor=54, AGILITY=2)], "전투", 13),
        "성난-도끼": _char("성난 도끼", 17, "오크", 1, "전사", 14, [p("CHEST", 27, "늑대 가죽 조끼", 14, armor=120)],
                      "분노", 8, "다른 길드", "HORDE"),
    }


class FakeArmory(blizzard.Armory):
    def __init__(self, world):
        super().__init__()
        self.world, self.people = world, sample_characters()
        self.hidden = set()     # 아직 10레벨이 안 됐거나 비공개인 캐릭터
        self.fail = None        # None, "down", "equipment", "expired"
        self.calls = 0
        self.late = []          # 응답(ack) 전에 API를 부른 경우

    def ready(self):
        return True  # 가짜 로그인을 쓰므로 Blizzard 키가 설정된 봇으로 본다

    async def _login(self):
        self.token, self.token_until = "new", time.time() + 3600
        if self.fail == "expired":
            self.fail = None

    async def _fetch(self, path):
        from urllib.parse import unquote
        self.calls += 1
        it = self.world.current
        if it and not it.acked:
            self.late.append(path)
        await asyncio.sleep(self.world.latency)
        if self.fail == "down":
            return 503, None
        if self.fail == "expired":
            return 401, None
        name, _, tail = unquote(path).partition("/")
        who = None if name in self.hidden else self.people.get(name)
        if who is None or tail not in who:
            return 404, None
        if self.fail == "equipment" and tail == "equipment":
            return 503, None
        return 200, who[tail]

    async def _get(self, path):
        """옛 버전 봇에는 _fetch 이음매가 없어서 같은 규칙으로 흉내 낸다."""
        if hasattr(blizzard.Armory, "_fetch"):
            return await blizzard.Armory._get(self, path)
        code, data = await self._fetch(path)
        if code == 404:
            return None
        if code == 401:
            self.token_until = 0
        if code != 200:
            raise blizzard.CharacterError(f"Blizzard 서버가 응답하지 않습니다 (코드 {code}).\n잠시 뒤 다시 시도하세요.")
        return data


# ---------- Discord 제한 검사 ----------
def validate(view):
    tree, count = view.to_components(), 0
    ids = []

    def walk(n):
        nonlocal count
        count += 1
        if n["type"] == 2 and not 1 <= len(n.get("label") or "") <= 80:
            raise SimError("버튼 글자 길이")
        if n["type"] == 3:
            o = n["options"]
            if not 1 <= len(o) <= 25 or len({x["value"] for x in o}) != len(o):
                raise SimError("선택 메뉴 항목 수 또는 중복 값")
        if n["type"] == 10 and not n["content"].strip():
            raise SimError("빈 글")
        if n.get("custom_id"):
            ids.append(n["custom_id"])
        for c in n.get("components", []):
            walk(c)
        if n.get("accessory"):
            walk(n["accessory"])
    for n in tree:
        walk(n)
    if count > 40:
        raise SimError(f"구성요소 {count}개 (한도 40)")
    if view.content_length() > 4000:
        raise SimError(f"글자 {view.content_length()}자 (한도 4000)")
    if len(ids) != len(set(ids)):
        raise SimError("custom_id 중복")
    return tree


# ---------- 가짜 interaction ----------
class FakeInteraction:
    def __init__(self, world, user, message=None):
        self.world, self.user, self.message = world, SimpleNamespace(id=user), message
        self.acked, self.kind, self.placeholder = False, None, None
        self.response = SimpleNamespace(send_message=self._send, edit_message=self._edit, defer=self._defer,
                                        send_modal=self._modal, is_done=lambda: self.acked)
        self.followup = SimpleNamespace(send=self._follow)

    def _ack(self, kind):
        if self.acked:
            raise SimError("한 상호작용에 두 번 응답")
        self.acked, self.kind = True, kind

    async def _send(self, content=None, *, view=None, ephemeral=False):
        self._ack("send")
        self.world.post(self.user.id, content, view, ephemeral)

    async def _edit(self, *, view):
        self._ack("edit")
        if self.message is None:
            raise SimError("수정할 메시지가 없음")
        self.world.replace(self.message, view)

    async def _defer(self, *, ephemeral=False, thinking=False):
        self._ack("think" if thinking else "defer")
        if thinking:
            self.placeholder = self.world.post(self.user.id, "봇이 생각하고 있습니다", None, ephemeral, pending=True)

    async def _modal(self, modal):
        self._ack("modal")
        self.world.modals[self.user.id] = modal

    async def _follow(self, content=None, *, view=None, ephemeral=False):
        if not self.acked:
            raise SimError("응답 전에 후속 메시지 전송")
        if self.placeholder:
            self.world.messages.remove(self.placeholder)
            self.placeholder = None
        self.world.post(self.user.id, content, view, ephemeral)

    async def edit_original_response(self, *, view):
        if self.kind not in ("defer", "think"):
            raise SimError("원본 응답이 없음")
        self.world.replace(self.placeholder or self.message, view)


class World:
    def __init__(self, latency=0.0):
        self.latency, self.messages, self.modals, self.seq = latency, [], {}, 0
        self.current = None
        self.armory = FakeArmory(self)
        self.profile = Path(tempfile.mkdtemp()) / "profiles.json"
        self.activate()

    def activate(self):
        ui.armory, ui.PROFILE = self.armory, self.profile

    # 메시지
    def post(self, to, content, view, ephemeral, pending=False, author="bot"):
        self.seq += 1
        m = SimpleNamespace(id=self.seq, author=author, content=content, view=view, to=to if ephemeral else None,
                            by=to, pending=pending, tree=validate(view) if view else None)
        self.messages.append(m)
        return m

    def replace(self, message, view):
        message.view, message.tree, message.pending = view, validate(view), False
        message.content = None

    def say(self, user, text):
        return self.post(user, text, None, False, author=user)

    def seen_by(self, user):
        return [m for m in self.messages if m.to in (None, user)]

    def restart(self):
        """봇 재시작: 고정 패널만 되살아나고 열려 있던 개인 창은 끊긴다."""
        for m in self.messages:
            if m.view:
                m.view = ui.PanelView() if m.view.is_persistent() and "던전 드롭 안내" in json.dumps(m.tree, ensure_ascii=False) else None

    # 조작
    async def _run(self, it, coro):
        self.activate()
        self.current = it
        try:
            await coro
        finally:
            self.current = None
        if not it.acked:
            raise SimError("봇이 응답하지 않음 (상호작용 실패)")
        return it

    async def command(self, user, name, arg=None):
        it = FakeInteraction(self, user)
        cmd = bot.bot.tree.get_command(name)
        args = [arg] if any(p.required for p in cmd.parameters) or (arg is not None and cmd.parameters) else []
        return await self._run(it, cmd.callback(it, *args))

    async def act(self, user, mid, custom_id, values=None):
        m = next((x for x in self.seen_by(user) if x.id == mid), None)
        if m is None or (m.view is None and not hasattr(bot, "expired")):
            raise SimError("상호작용 실패: 만료된 창")
        if m.view is None:
            it = FakeInteraction(self, user, m)
            return await self._run(it, bot.expired(it))
        item = next((c for c in m.view.walk_children() if getattr(c, "custom_id", None) == custom_id), None)
        if item is None:
            raise SimError("상호작용 실패: 바뀐 화면의 버튼")
        if getattr(item, "disabled", False):
            raise SimError("비활성 버튼")
        if values is not None:
            allowed = {o.value for o in item.options}
            if not set(values) <= allowed:
                raise SimError("없는 선택지")
            item._values = list(values)
        it = FakeInteraction(self, user, m)
        return await self._run(it, item.callback(it))

    async def submit(self, user, text):
        modal = self.modals.pop(user, None)
        if modal is None:
            raise SimError("열린 입력창이 없음")
        box = next(c for c in modal.walk_children() if isinstance(c, ui.ui.TextInput))
        if box.required and not text:
            self.modals[user] = modal
            raise SimError("필수 입력")
        box._value = text[:box.max_length] if box.max_length else text
        return await self._run(it := FakeInteraction(self, user), modal.on_submit(it))

    # 사람처럼 '보이는 글자'로 찾아 누르기
    def find(self, user, label, option=None):
        for m in reversed(self.seen_by(user)):
            for c in m.view.walk_children() if m.view else ():
                if option is None and isinstance(c, ui.ui.Button) and c.label == label and c.custom_id:
                    return m, c, None
                if option is not None and isinstance(c, ui.ui.Select) and c.placeholder == label:
                    o = next((o for o in c.options if option in o.label), None)
                    if o:
                        return m, c, [o.value]
        raise SimError(f"화면에 없음: {label} {option or ''}")

    async def press(self, user, label, option=None):
        m, c, values = self.find(user, label, option)
        return await self.act(user, m.id, c.custom_id, values)

    def text(self, user):
        """사용자가 가장 최근에 받은 봇 화면의 글자 전체."""
        m = next(m for m in reversed(self.seen_by(user)) if m.author == "bot")
        if not m.tree:
            return m.content or ""
        return "\n".join(re.findall(r'"content": "((?:[^"\\]|\\.)*)"', json.dumps(m.tree, ensure_ascii=False))).replace("\\n", "\n")

    def state(self, user):
        modal = self.modals.get(user)
        out = [{"id": m.id, "author": m.author, "text": m.content, "tree": m.tree, "private": m.to is not None,
                "pending": m.pending, "dead": bool(m.tree) and m.view is None} for m in self.seen_by(user)]
        box = None
        if modal:
            d = modal.to_dict()
            f = d["components"][0]
            box = {"title": d["title"], "label": f["label"], "placeholder": f["component"].get("placeholder", ""),
                   "max": f["component"].get("max_length")}
        return {"messages": out, "modal": box}
