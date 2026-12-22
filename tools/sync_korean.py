"""한국어 아이템, 보스 이름을 받아 data/synced_names_ko.json에 저장한다. API 키는 필요 없다.

    python tools/sync_korean.py

1순위 wago.tools (게임 클라이언트 원본, 막힌 환경이면 건너뜀)
2순위 QuestieDB  (Forever 클라이언트에서 모은 이름, GitHub)
data/names_ko.json에 직접 적은 이름이 항상 가장 우선한다.
받은 양이 지금보다 크게 줄면 원본에 문제가 생긴 것으로 보고 기존 파일을 지킨다.
"""
import asyncio
import csv
import io
import json
import re
import sys
from pathlib import Path

import aiohttp

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "synced_names_ko.json"
BUILD = "1.60.1.71542"  # 패치 뒤에는 https://wago.tools/builds 의 wowf 최신 번호로 바꾼다
WAGO = f"https://wago.tools/db2/ItemSearchName/csv?build={BUILD}&locale=koKR"
QUESTIE = "https://raw.githubusercontent.com/Questie/QuestieDB/master/"
NPC_IDS = "https://raw.githubusercontent.com/HuzarO/wow_forever_items_finder/HEAD/data/droptables.json"
HANGUL = re.compile("[가-힣]")
# 드롭 표의 이름이 게임 안 NPC 이름과 다른 보스
ALIAS = {
    "Kirtonos": ["Kirtonos the Herald"], "Ras Frostwhisperer": ["Ras Frostwhisper"], "Geilhast": ["Gelihast"],
    "Dreamscythe and Weaver": ["Dreamscythe", "Weaver"], "Morphaz and Hazzas": ["Morphaz", "Hazzas"],
    "Jammal'an and Ogom": ["Jammal'an the Prophet", "Ogom the Wretched"],
}


def lua_names(text, npc=False):
    """[번호] = "이름" 또는 [번호] = {"이름", ...} 줄을 읽는다."""
    head = r"\{" if npc else ""
    rows = re.findall(r'^\s*\[(\d+)\]\s*=\s*' + head + r'"((?:[^"\\]|\\.)*)"', text, re.M)
    return {int(i): re.sub(r"\\(.)", r"\1", n) for i, n in rows}


def english_npcs(text):
    rows = re.findall(r"""^\s*\[(\d+)\]\s*=\s*\{\s*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")""", text, re.M)
    return {int(i): re.sub(r"\\(.)", r"\1", a or b) for i, a, b in rows}


async def fetch(http, url, required=True):
    for wait in (2, 5, None):
        try:
            async with http.get(url) as r:
                r.raise_for_status()
                return (await r.read()).decode("utf-8-sig")
        except (aiohttp.ClientError, TimeoutError) as e:
            if wait is None or not required:
                if required:
                    raise SystemExit(f"받지 못함: {url}\n{e}\n기존 이름은 그대로 둡니다.") from e
                return None
            await asyncio.sleep(wait)


def match_bosses(bosses, english, korean):
    ids = {}
    for i, n in english:
        ids.setdefault(n.lower(), []).append(i)

    def one(name):
        return next((korean[i] for i in ids.get(name.lower(), []) if HANGUL.search(korean.get(i, ""))), None)
    out = {}
    for b in bosses:
        parts = [one(x) for x in ALIAS.get(b, [b])]
        if all(parts):
            out[b] = ", ".join(parts)
    return out


async def main():
    loot = json.loads((DATA / "loot.json").read_text(encoding="utf-8"))
    wanted = {int(i) for i in loot["items"]}
    bosses = sorted({b["n"] for d in loot["dungeons"] for b in d["b"]} - {"Trash"})
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=180),
                                     headers={"User-Agent": "triptoWOW-bot/1.0"}) as http:
        base = QUESTIE + "l10n/Forever/"
        item0, item1, npc0, npc1, npc_en, npc_ids, wago = await asyncio.gather(
            fetch(http, base + "lookupItems/koKR.lua"), fetch(http, base + "traces/lookupItems/koKR.lua"),
            fetch(http, base + "lookupNpcs/koKR.lua"), fetch(http, base + "traces/lookupNpcs/koKR.lua"),
            fetch(http, QUESTIE + "data/Forever/foreverNpcDB.lua"), fetch(http, NPC_IDS),
            fetch(http, WAGO, required=False))
    names = {**lua_names(item0), **lua_names(item1)}
    if wago:
        for row in csv.DictReader(io.StringIO(wago)):
            if row.get("ID", "").isdigit() and HANGUL.search(row.get("Display_lang") or ""):
                names[int(row["ID"])] = row["Display_lang"]
    items = {str(i): names[i] for i in sorted(wanted) if HANGUL.search(names.get(i, ""))}
    english = [*english_npcs(npc_en).items(), *((int(i), v["n"]) for i, v in json.loads(npc_ids)["npcs"].items())]
    found = match_bosses(bosses, english, {**lua_names(npc0, True), **lua_names(npc1, True)})

    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"items": {}, "bosses": {}}
    if len(items) < len(old["items"]) * .9 or len(found) < len(old["bosses"]) * .9:
        raise SystemExit(f"받은 이름이 크게 줄었습니다 (아이템 {len(old['items'])} -> {len(items)}, "
                         f"보스 {len(old['bosses'])} -> {len(found)}). 기존 파일을 그대로 둡니다.")
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps({"items": items, "bosses": found}, ensure_ascii=False, indent=0), encoding="utf-8")
    tmp.replace(OUT)
    manual = json.loads((DATA / "names_ko.json").read_text(encoding="utf-8"))
    extra = json.loads((DATA / "wowf_io.json").read_text(encoding="utf-8"))
    have_i = set(items) | set(manual["items"]) | set(extra["item_names"])
    have_b = set(found) | set(manual["bosses"]) | set(extra["bosses"])
    print(f"wago.tools: {'사용' if wago else '접속 불가, QuestieDB만 사용'}")
    print(f"아이템 {len(have_i & set(map(str, wanted)))}/{len(wanted)}, 보스 {len(have_b & set(bosses))}/{len(bosses)}")
    if "--missing" in sys.argv:
        for i in sorted(wanted):
            if str(i) not in have_i:
                print(i, loot["items"][str(i)]["n"] or "(이름 자료 없음)")
        print(*[b for b in bosses if b not in have_b], sep="\n")


if __name__ == "__main__":
    asyncio.run(main())
