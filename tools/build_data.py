"""공개 저장소에서 드롭 데이터를 모아 data/loot.json을 다시 만든다.

사용법 (빈 폴더에 저장소 5개를 받은 뒤):
    git clone --depth 1 https://github.com/HuzarO/wow_forever_items_finder
    git clone --depth 1 https://github.com/perweum/dungeon-crawler-forever
    git clone --depth 1 https://github.com/Everloot/everloot
    git clone --depth 1 https://github.com/ATTWoWAddon/AllTheThings
    git clone --depth 1 https://github.com/cmangos/classic-db
    python tools/build_data.py <그 폴더>
"""
import gzip
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIN_CORPSES = 10  # 실측 확률로 인정할 최소 처치 수

DUNGEON_KO = {
    33: "그림자송곳니 성채", 34: "스톰윈드 지하감옥", 36: "죽음의 폐광", 43: "통곡의 동굴",
    47: "가시덩굴 우리", 48: "검은심연 나락", 70: "울다만", 90: "놈리건", 109: "가라앉은 사원",
    129: "가시덩굴 구릉", 189: "붉은십자군 수도원", 209: "줄파락", 229: "검은바위 첨탑",
    230: "검은바위 나락", 249: "오닉시아의 둥지", 289: "스칼로맨스", 309: "줄구룹", 329: "스트라솔름",
    349: "마라우돈", 389: "성난불길 협곡", 409: "화산 심장부", 429: "혈투의 전장", 469: "검은날개 둥지",
    509: "안퀴라즈 폐허", 531: "안퀴라즈 사원", 533: "낙스라마스", 2959: "달라란", 2970: "가라앉은 도시",
    2974: "검은아귀 요새", 2981: "하이잘 정상", 2994: "알카즈 섬", 2998: "발굴 현장: 저습지",
    2999: "로데론의 폐허", 3001: "구체자의 정원", 3039: "크롤도크 보루", 3052: "지하굴", 3065: "영주의 전당",
}
WING_KO = {
    "Graveyard": "묘지", "Library": "도서관", "Armory": "무기고", "Cathedral": "대성당",
    "Lower": "하층", "Upper": "상층", "East": "동쪽", "West": "서쪽", "North": "북쪽",
}
ZONE_KO = {
    1411: "듀로타", 1413: "불모의 땅", 1416: "알터랙 산맥", 1418: "황야의 땅", 1420: "티리스팔 숲",
    1421: "은빛소나무 숲", 1422: "서부 역병지대", 1423: "동부 역병지대", 1426: "던 모로",
    1427: "이글거리는 협곡", 1428: "불타는 평원", 1430: "죽음의 고개", 1434: "가시덤불 골짜기",
    1435: "슬픔의 늪", 1436: "서부 몰락지대", 1437: "저습지", 1440: "잿빛 골짜기", 1443: "잊혀진 땅",
    1444: "페랄라스", 1445: "먼지진흙 습지대", 1446: "타나리스", 1447: "아즈샤라", 1449: "운고로 분화구",
    1451: "실리더스", 1453: "스톰윈드", 1454: "오그리마", 1455: "아이언포지", 1458: "언더시티",
}
# 원본이 "클래식 데이터"로 표시한 공격대. Forever 데이터로 확인되지 않아 제외한다
CLASSIC_ONLY = {309, 409, 469, 509, 531, 533}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def unq(s):
    return s.replace("\\'", "'").replace("''", "'").replace('\\"', '"')


def sql_rows(sql, table):
    """MySQL 덤프에서 한 테이블을 dict로 읽는다."""
    part = sql[sql.index(f"CREATE TABLE `{table}`"):]
    cols = re.findall(r"^  `(\w+)`", part[:part.index(") ENGINE")], re.M)
    body = part[part.index("INSERT INTO"):part.index("UNLOCK TABLES")]
    field = re.compile(r"'((?:[^'\\]|\\.|'')*)'|([^,()']+)|([()])")
    row = None
    for m in field.finditer(body):
        if m[3] == "(":
            row = []
        elif m[3] == ")":
            if row is not None and len(row) == len(cols):
                yield dict(zip(cols, row))
            row = None
        elif row is not None:
            row.append(unq(m[1]) if m[1] is not None else m[2])


STAT = {"3": "agi", "4": "str", "5": "int", "6": "spi", "7": "sta"}


def equip_effects(spells, row, out):
    """착용 효과 주문을 능력치로 바꾼다. 해석하지 못하는 발동 효과는 무시한다."""
    for k in range(1, 6):
        sp = spells.get(row[f"spellid_{k}"]) if row[f"spelltrigger_{k}"] == "1" else None
        if not sp:
            continue
        damage = {}
        for e in "123":
            aura, misc = sp[f"EffectApplyAuraName{e}"], int(sp[f"EffectMiscValue{e}"])
            val = int(sp[f"EffectBasePoints{e}"]) + int(sp[f"EffectBaseDice{e}"])
            if val <= 0:
                continue
            key = {"99": "ap", "124": "rap", "135": "heal", "52": "crit", "54": "hit", "57": "scrit", "55": "shit",
                   "49": "dodge", "47": "parry"}.get(aura)
            if aura == "13" and misc & 126:
                key = "sp" if misc & 126 == 126 else "school"
            elif aura == "85" and misc == 0:
                key = "mp5"
            elif aura == "30" and misc == 95:
                key = "def"
            if key:
                damage[key] = max(damage.get(key, 0), val)
        for key, val in damage.items():
            out[key] = out.get(key, 0) + val


def read_items(src):
    """이름, 착용 레벨, 품질, 아이템 레벨, 능력치."""
    info, stats = {}, {}
    sql = gzip.open(next((src / "classic-db/Full_DB").glob("*.sql.gz")), "rt", errors="replace").read()
    spells = {r["Id"]: r for r in sql_rows(sql, "spell_template")}
    for r in sql_rows(sql, "item_template"):
        i = int(r["entry"])
        info[i] = {"n": r["name"], "r": int(r["RequiredLevel"]), "q": int(r["Quality"]), "l": int(r["ItemLevel"])}
        if r["class"] not in ("2", "4"):
            continue
        st = {}
        for k in range(1, 11):
            key = STAT.get(r[f"stat_type{k}"])
            if key and int(r[f"stat_value{k}"]):
                st[key] = int(r[f"stat_value{k}"])
        equip_effects(spells, r, st)
        if int(r["armor"]):
            st["arm"] = int(r["armor"])
        if r["class"] == "2" and int(r["delay"]):
            st["dps"] = round((float(r["dmg_min1"]) + float(r["dmg_max1"])) / 2 / int(r["delay"]) * 1000, 1)
        if st:
            stats[i] = st
    # Forever 자료가 있으면 이름과 레벨을 덮어쓴다
    text = (src / "AllTheThings/.contrib/.db/forever/.config/exports/ItemDB.lua").read_text(encoding="utf-8")
    for i, body in re.findall(r"^\[(\d+)\]=\{(.*)\},?$", text, re.M):
        name = re.search(r'name="((?:[^"\\]|\\.)*)"', body)
        cur = info.setdefault(int(i), {"n": None, "r": 0, "q": None, "l": 0})
        if name:
            cur["n"] = unq(name[1])
        for key, pat in (("r", r"\blvl=(\d+)"), ("q", r"\bq=(\d+)"), ("l", r"\biLvl=(\d+)")):
            m = re.search(pat, body)
            if m:
                cur[key] = int(m[1])
    return info, stats


def main(src):
    loot = load(src / "wow_forever_items_finder/data/loot_dcf.json")
    drops = load(src / "wow_forever_items_finder/data/droptables.json")
    layer = {r[0]: r[1:] for r in load(src / "everloot/web/src/data/game-data/client-layer.json")["items"]}
    gear = load(src / "everloot/web/src/data/game-data/client-class-gear.json")
    info_of, stats = read_items(src)
    lua = src / "dungeon-crawler-forever/addon/DungeonCrawlerForever/Data"

    meta = {}
    text = (lua / "Dungeons.lua").read_text(encoding="utf-8")
    for m in re.finditer(r"\n  \[(\d+)\] = \{ (name = .*?)bosses = \{(.*?)\n  \} \}", text, re.S):
        lv = [int(x) for x in re.search(r"recMin = (\d+), recMax = (\d+)", m[2]).groups()]
        order = {}
        for k, n in enumerate(re.findall(r'id = \d+, name = "([^"]*)"', m[3])):
            order.setdefault(n, k)
        meta[int(m[1])] = (lv, order)
    wings = {}
    text = (lua / "Wings.lua").read_text(encoding="utf-8")
    for block in re.finditer(r"\n  \[(\d+)\] = \{\n(.*?)\n  \},", text, re.S):
        for w in re.finditer(r'name = "([^"]*)", recMin = (\d+), recMax = (\d+).*?bosses = \{(.*?)\} \}', block[2]):
            wings.setdefault(int(block[1]), []).append(
                (w[1], [int(w[2]), int(w[3])], set(re.findall(r'\["([^"]*)"\]', w[4]))))

    # 실측 확률: (아이템, NPC 이름) -> (확률, 처치 수)
    npc = {int(k): v["n"] for k, v in drops["npcs"].items()}
    measured = {}
    for iid, rows in drops["items"].items():
        for n, pct, corpses in rows:
            if corpses >= MIN_CORPSES:
                measured[int(iid), npc.get(n, "").lower()] = (round(pct), corpses)

    bosses = {}
    for iid, rows in loot["items"].items():
        for row in rows:
            enc = loot["encounters"][row[0]]
            bosses.setdefault(enc["m"], {}).setdefault(enc["n"], {})[int(iid)] = row[1]

    items, dungeons = {}, []
    for mid, table in bosses.items():
        if mid in CLASSIC_ONLY:
            continue
        info = loot["instances"][str(mid)]
        levels, order = meta[mid]
        parts = wings.get(mid) or [(info["n"], levels, set(table))]
        left = set(table) - set().union(*(p[2] for p in parts))
        if left:
            print("구역 미지정:", info["n"], left)
        for wing, (wname, wlevels, members) in enumerate(parts, 1):
            out = []
            for boss in sorted(members & set(table), key=lambda b: (b.startswith("Trash"), order.get(b, 500))):
                rows = []
                for iid, classic in table[boss].items():
                    cls, sub, inv, q = layer[iid]
                    known = info_of.get(iid, {"n": None, "r": 0, "q": None, "l": 0})
                    items[iid] = {**known, "c": cls, "s": sub, "i": inv, "m": gear["restricted"].get(str(iid))}
                    if items[iid]["q"] is None:
                        items[iid]["q"] = q
                    real = measured.get((iid, boss.lower()))
                    rows.append([iid, real[0], real[1]] if real else [iid, classic and round(classic), 0])
                out.append({"n": "Trash" if boss.startswith("Trash") else boss, "l": rows})
            ko = DUNGEON_KO[mid]
            if len(parts) > 1:
                ko += ": " + WING_KO[wname.replace(info["n"], "").strip(" -").split(" ")[0]]
            e = info.get("e")
            zone = ZONE_KO.get(e[0]) if e else None
            at = [zone, round(e[1] * 100), round(e[2] * 100)] if zone else None
            if mid == 2959:  # 원본 좌표가 옆 지역 지도 기준이라 지역명만 쓴다
                at = ["알터랙 산맥", None, None]
            dungeons.append({
                "id": f"{mid}-{wing}" if len(parts) > 1 else str(mid), "ko": ko, "en": wname,
                "lv": wlevels, "raid": info["raid"], "new": mid > 2000,
                "at": at, "b": out})
    dungeons.sort(key=lambda d: (d["raid"], d["lv"], d["ko"]))
    classes = {v["id"]: v["gear"] for v in gear["classes"].values()}
    out = {"imported": loot["imported"], "classes": classes, "items": items, "dungeons": dungeons}
    (ROOT / "data/loot.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    # 착용 중인 장비와 비교할 때도 쓰므로 드롭 외의 장비까지 저장한다
    (ROOT / "data/stats.json").write_text(json.dumps(stats, separators=(",", ":")), encoding="utf-8")
    print(f"던전/공격대 {len(dungeons)}개, 아이템 {len(items)}개, 이름 없음 {sum(not i['n'] for i in items.values())}개,"
          f" 실측 확률 {sum(r[2] > 0 for d in dungeons for b in d['b'] for r in b['l'])}건")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
