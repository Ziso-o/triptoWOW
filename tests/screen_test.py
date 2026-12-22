"""Discord 접속 없이 모든 화면을 만들어 Discord 제한을 넘지 않는지 확인한다: python tests/screen_test.py"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ui
from loot import CLASSES


def check(view, label):
    payload = view.to_components()
    assert payload, label
    total = 0

    def walk(node):
        nonlocal total
        if isinstance(node, list):
            for n in node:
                walk(n)
        elif isinstance(node, dict):
            if "type" in node:
                total += 1
            for o in node.get("options", []):
                assert 1 <= len(o["label"]) <= 100 and len(o.get("description") or "") <= 100, label
            if node.get("type") == 3:
                assert 1 <= len(node["options"]) <= 25, (label, len(node["options"]))
                assert len({o["value"] for o in node["options"]}) == len(node["options"]), label
                assert sum(o.get("default", False) for o in node["options"]) <= 1, label
            for key in ("components", "accessory"):
                if key in node:
                    walk(node[key])
    walk(payload)
    assert total <= 40, (label, total)
    assert view.content_length() <= 4000, (label, view.content_length())
    return total, view.content_length()


async def clicks():
    """버튼과 메뉴를 실제로 눌러 본다 (가짜 interaction)."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    saved = {}
    ui.save_profile = lambda uid, **kw: saved.update(kw)
    it = SimpleNamespace(user=SimpleNamespace(id=1), response=AsyncMock())
    v = ui.DungeonView("36", 1)
    await v.on_next(it)
    assert v.page == 1
    await v.on_class(it, "4")
    assert v.page == 0 and saved == {"cls": 4}
    await v.on_boss(it, "Edwin VanCleef")
    names = [ui.db.item_name(i) for i, _ in ui.db.drops("36", v.boss, v.cls, 25)]
    assert "섬뜩한 갈고리검" in names, names
    await v.on_share(it)
    check(it.response.send_message.call_args.kwargs["view"], "share")
    await v.on_list(it)
    p = ui.PanelView()
    for h in (p.on_level, p.on_list, p.on_search, p.on_help):
        await h(it)
    check(it.response.send_message.call_args.kwargs["view"], "help")
    print("클릭 시나리오 통과. 도적이 에드윈 밴클리프에게 얻는 것:", names)


def fake_api():
    """Forever 캐릭터 API 응답 모양을 흉내 낸 예시. 장비는 지어낸 것이다."""
    def piece(slot, iid, name, lv, inv="X", dps=None, armor=None, **st):
        return {"item": {"id": iid}, "slot": {"type": slot}, "name": name, "level": {"value": lv},
                "inventory_type": {"type": inv}, "stats": [{"type": {"type": k}, "value": v} for k, v in st.items()],
                **({"weapon": {"dps": {"value": dps}}} if dps else {}), **({"armor": {"value": armor}} if armor else {})}
    base = {"id": 1, "name": "묵직", "surname": "망치", "level": 23, "equipped_item_level": 17,
            "race": {"name": "나이트 엘프"}, "character_class": {"id": 11, "name": "드루이드"}, "guild": {"name": "예시 길드"}}
    gear = {"equipped_items": [
        piece("CHEST", 1, "수습생 조끼", 15, armor=70, AGILITY=2), piece("LEGS", 2, "가죽 바지", 17, armor=60, STAMINA=3),
        piece("BACK", 3, "낡은 망토", 14, armor=15), piece("FINGER_1", 4, "구리 반지", 16, AGILITY=1),
        piece("MAIN_HAND", 5, "나무 지팡이", 18, "TWOHWEAPON", dps=9.5, STRENGTH=3),
        {"item": {"id": 6}, "slot": {"type": "FEET"}, "name": "레벨 정보 없는 장화"}]}
    spec = {"specialization_groups": [{"is_active": True, "specializations": [{"specialization_name": "야성", "spent_points": 14}]}]}
    return {"": base, "/equipment": gear, "/specializations": spec}


async def armory_test():
    import os
    from unittest.mock import patch

    import blizzard
    seen = []

    async def get(self, path):
        seen.append(path)
        name, _, tail = path.partition("/")
        assert name == "%EB%AC%B5%EC%A7%81-%EB%A7%9D%EC%B9%98" or tail == ""
        return fake_api().get(f"/{tail}" if tail else "") if name.startswith("%EB%AC%B5") else None

    async def login(self):
        self.token_until = 9e12
    with patch.object(blizzard.Armory, "_get", get), patch.object(blizzard.Armory, "_login", login):
        a = blizzard.Armory()
        ch = await a.get("묵직 망치")
        n = len(seen)
        assert (await a.get("묵직#망치")) is ch and len(seen) == n, "같은 캐릭터는 캐시를 쓴다"
        for bad in ("묵직", "묵직 망 치", "없는 사람", "a/../b c"):
            try:
                await a.get(bad)
            except blizzard.CharacterError:
                continue
            raise AssertionError(bad)
    env = {k: os.environ.pop(k, None) for k in ("BLIZZARD_CLIENT_ID", "BLIZZARD_CLIENT_SECRET")}
    try:
        await blizzard.Armory().get("묵직 망치")
        raise AssertionError("키 없음 안내가 없다")
    except blizzard.CharacterError as e:
        assert "관리자" in str(e)
    os.environ.update({k: v for k, v in env.items() if v})
    worst = (0, 0)
    for cls in CLASSES:
        for role in ui.ROLES[cls]:
            for level in (10, 23, 45, 60):
                c = blizzard.Character(**{**ch.__dict__, "cls": cls, "level": level})
                for shared in (False, True):
                    worst = tuple(map(max, worst, check(ui.CharacterView(c, 1, role=role, shared=shared), (cls, role))))
                for d in ui.db.dungeons:
                    worst = tuple(map(max, worst, check(ui.DungeonView(d, 1, char=c, role=role), (d, role))))
    print(f"캐릭터 화면 통과. 최대 구성요소 {worst[0]}/40, 최대 글자 {worst[1]}/4000")
    role = ui.role_of(11, None)
    blank = blizzard.Character(**{**ch.__dict__, "gear": {"BACK": {"id": 999999, "name": "모르는 망토", "ilvl": 60, "stats": {}, "two_hand": False}}})
    assert ui.advisor.compare(5193, blank, role) is None, "능력치를 모르는 60짜리 망토를 24짜리로 바꾸라고 하면 안 된다"
    print("예시 드루이드:", role)
    for d, better, maybe in ui.advisor.best_dungeons(ch, role):
        print(" ", d["ko"], "교체 추천 부위", better, "확인", maybe)
    ups = ui.advisor.dungeon(ui.db.dungeons["36"], ch, role)
    for i, r in sorted(ups.items(), key=lambda x: (x[1]["kind"], -x[1]["gain"])):
        print("   ", r["kind"], ui.db.item_name(i), "|", ui.db.item_type(i), "|", r["worn"], "|", r["text"])


async def main():
    worst, n = (0, 0), 0
    ui.get_profile = lambda uid: {}
    for d in ui.db.dungeons.values():
        for cls in (None, *CLASSES):
            for boss in (None, *(b["n"] for b in d["b"])):
                pages = max(1, -(-len(ui.db.drops(d["id"], boss, cls)) // ui.PAGE))
                for page in range(pages):
                    for shared in (False, True):
                        r = check(ui.DungeonView(d["id"], 1, boss=boss, cls=cls, page=page, shared=shared), (d["ko"], boss, cls))
                        worst, n = tuple(map(max, worst, r)), n + 1
    for lv in range(1, 61):
        check(ui.ListView(1, lv), f"level {lv}")
    check(ui.ListView(1), "list")
    check(ui.PanelView(), "panel")
    assert ui.PanelView().is_persistent()
    for word in ("검", "ring", "없는아이템"):
        check(ui.ItemView(ui.db.search(word), word), word)
    ui.LevelModal().to_dict(), ui.SearchModal().to_dict()
    await clicks()
    await armory_test()
    import bot
    print("명령:", [c.to_dict(bot.bot.tree)["name"] for c in bot.bot.tree.get_commands()])
    print(f"던전 화면 {n}개 통과. 최대 구성요소 {worst[0]}/40, 최대 글자 {worst[1]}/4000")
    assert ui.db.usable(5191, 4) and not ui.db.usable(5191, 5), "섬뜩한 갈고리검: 도적 가능, 사제 불가"
    chain = [i for i, _ in ui.db.drops("36", cls=3, level=25) if ui.db.items[i]["c"] == 4 and ui.db.items[i]["s"] == 3]
    assert not chain, "40레벨 전 사냥꾼에게 사슬이 보이면 안 된다"
    assert not ui.db.usable(10399, 8), "가죽 갑옷: 마법사 불가"


asyncio.run(main())
