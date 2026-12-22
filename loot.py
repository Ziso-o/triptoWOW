"""드롭 데이터 조회. Discord와 무관한 순수 로직."""
import json
from pathlib import Path

DATA = Path(__file__).parent / "data"

CLASSES = {1: "전사", 2: "성기사", 3: "사냥꾼", 4: "도적", 5: "사제", 7: "주술사", 8: "마법사", 9: "흑마법사", 11: "드루이드"}
QUALITY = {0: "하급", 1: "일반", 2: "고급", 3: "희귀", 4: "영웅", 5: "전설"}
SLOT = {
    1: "머리", 2: "목", 3: "어깨", 4: "속옷", 5: "가슴", 6: "허리", 7: "다리", 8: "발", 9: "손목", 10: "손",
    11: "손가락", 12: "장신구", 13: "한손", 14: "보조장비", 15: "원거리", 16: "등", 17: "양손", 18: "가방",
    19: "겉옷", 20: "가슴", 21: "주장비", 22: "보조장비", 23: "보조장비", 25: "투척", 26: "원거리", 28: "유물",
}
ARMOR = {1: "천", 2: "가죽", 3: "사슬", 4: "판금", 6: "방패", 7: "성서", 8: "우상", 9: "토템"}
WEAPON = {
    0: "도끼", 1: "도끼", 2: "활", 3: "총", 4: "둔기", 5: "둔기", 6: "장창", 7: "도검", 8: "도검",
    10: "지팡이", 13: "장착 무기", 15: "단검", 16: "투척 무기", 18: "석궁", 19: "마법봉", 20: "낚싯대",
}
# 아이템 이름 대신 종류로 찾을 때 쓰는 말 -> 화면에 나오는 부위나 재질
KIND_WORDS = {"반지": "손가락", "목걸이": "목", "신발": "발", "장화": "발", "망토": "등", "장갑": "손", "바지": "다리", "허리띠": "허리",
              "투구": "머리", "모자": "머리", "로브": "가슴", "갑옷": "가슴", "검": "도검", "칼": "도검", "창": "장창", "완드": "마법봉",
              "지팡이": "지팡이", "단검": "단검", "도끼": "도끼", "둔기": "둔기", "망치": "둔기", "활": "활", "총": "총", "석궁": "석궁",
              "방패": "방패", "마법봉": "마법봉", "장신구": "장신구", "도안": "제작 도안"}
DUAL_WIELD = {1, 3, 4}  # 보조장비 칸에 무기를 들 수 있는 직업: 전사, 사냥꾼, 도적
RELIC_CLASS = {7: 2, 8: 11, 9: 7}  # 성서=성기사, 우상=드루이드, 토템=주술사
ANYONE_SLOTS = {2, 4, 11, 12, 16, 19, 23}  # 목·속옷·손가락·장신구·등·겉옷·보조 소품


def _load(name, default):
    path = DATA / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def add_drops(raw, extra):
    """빠진 드롭을 덧붙인다. 새 우두머리는 일반 몬스터 앞에 넣고, 이미 있는 드롭은 건드리지 않는다."""
    for iid, item in extra.get("items", {}).items():
        raw["items"].setdefault(iid, item)
    dungeons = {d["id"]: d["b"] for d in raw["dungeons"]}
    for did, name, iid in extra.get("drops", []):
        table = dungeons[did]
        boss = next((b for b in table if b["n"] == name), None)
        if boss is None:
            boss = {"n": name, "l": []}
            table.insert(next((k for k, b in enumerate(table) if b["n"] == "Trash"), len(table)), boss)
        if all(row[0] != iid for row in boss["l"]):
            boss["l"].append([iid, None, 0])


class LootDB:
    def __init__(self):
        raw = _load("loot.json", None)
        self.imported = raw["imported"]
        # wowf.io에서 확인한 이름과 드롭. 다른 자료에 없는 것만 채운다
        extra = _load("wowf_io.json", {})
        add_drops(raw, extra)
        self.items = {int(k): v for k, v in raw["items"].items()}
        self.dungeons = {d["id"]: d for d in raw["dungeons"]}
        self.gear = {int(k): {(c, s): lv for c, s, lv in v} for k, v in raw["classes"].items()}
        ko, synced = _load("names_ko.json", {}), _load("synced_names_ko.json", {})
        self.boss_ko = {**extra.get("bosses", {}), **synced.get("bosses", {}), **ko.get("bosses", {})}
        # 손으로 고친 이름(names_ko.json)이 API에서 받은 이름보다 우선한다
        self.item_ko = {int(k): v for k, v in {**extra.get("item_names", {}), **synced.get("items", {}), **ko.get("items", {})}.items()}
        self.icons = {int(k): v for k, v in _load("icons.json", {}).items()}
        self.stats = {int(k): v for k, v in _load("stats.json", {}).items()}
        self.sources = {}
        for d in raw["dungeons"]:
            for b in d["b"]:
                for iid, pct, kills in b["l"]:
                    self.sources.setdefault(iid, []).append((d["id"], b["n"], pct, kills))

    def item_name(self, iid):
        return self.item_ko.get(iid) or self.items[iid]["n"] or f"이름 미확인 아이템 #{iid}"

    def boss_name(self, name):
        return "일반 몬스터" if name == "Trash" else self.boss_ko.get(name, name)

    def item_url(self, iid):
        return f"https://www.wowhead.com/forever/ko/item={iid}"

    def is_gear(self, iid):
        it = self.items[iid]
        return it["c"] in (2, 4) and it["i"] in SLOT and it["i"] not in (4, 19)

    def usable(self, iid, cls, level=None):
        """착용 가능 여부. 어울리는 장비인지(능력치)는 판단하지 않는다."""
        it = self.items[iid]
        if not self.is_gear(iid):
            return False
        if it["m"] is not None and not it["m"] >> (cls - 1) & 1:
            return False
        if it["c"] == 2 and it["i"] == 22 and cls not in DUAL_WIELD:
            return False
        if it["c"] == 4 and it["s"] in RELIC_CLASS:
            return RELIC_CLASS[it["s"]] == cls
        if it["c"] == 4 and it["i"] in ANYONE_SLOTS:
            return True
        need = self.gear[cls].get((it["c"], it["s"]))
        return need is not None and (level is None or level >= need)

    def item_type(self, iid):
        it = self.items[iid]
        if it["c"] == 9:
            return "제작 도안"
        if not self.is_gear(iid):
            return SLOT.get(it["i"], "기타")
        slot = SLOT[it["i"]]
        kind = (WEAPON if it["c"] == 2 else ARMOR).get(it["s"])
        # 망토는 데이터상 '천'이지만 누구나 입으므로 재질을 숨긴다
        return slot if not kind or it["i"] == 16 or kind == slot else f"{slot} · {kind}"

    def drops(self, dungeon_id, boss=None, cls=None, level=None):
        """[(아이템, [(보스, 확률, 처치 수)])]. 장비 먼저, 같은 아이템은 한 줄로 합친다."""
        merged = {}
        for b in self.dungeons[dungeon_id]["b"]:
            if boss is not None and b["n"] != boss:
                continue
            for iid, pct, kills in b["l"]:
                if cls is None or self.usable(iid, cls, level):
                    merged.setdefault(iid, []).append((b["n"], pct, kills))
        return sorted(merged.items(), key=lambda kv: (not self.is_gear(kv[0]), -(self.items[kv[0]]["q"] or 0)))

    def for_level(self, level):
        """레벨에 맞는 던전. 구간 중앙이 가까운 순."""
        hit = [d for d in self.dungeons.values() if not d["raid"] and d["lv"][0] <= level <= d["lv"][1]]
        return sorted(hit, key=lambda d: abs(sum(d["lv"]) / 2 - level))

    def search(self, text, limit=25, cls=None, level=None):
        q = text.replace(" ", "").lower()
        if not q:
            return []
        kind, out = KIND_WORDS.get(q), []
        for iid in self.sources:
            names = f"{self.item_ko.get(iid, '')}|{self.items[iid]['n'] or ''}".replace(" ", "").lower()
            if q in names:
                out.append((not any(n.startswith(q) for n in names.split("|")), not self.is_gear(iid), iid))
            elif kind and kind in self.item_type(iid).split(" · "):
                out.append((2, not self.is_gear(iid), iid))
        if cls and level:  # 캐릭터를 알면 입을 수 있고 레벨이 가까운 것부터
            out = [(r, not self.usable(i, cls, level), abs(self.items[i]["r"] - level), g, i) for r, g, i in out]
        return [row[-1] for row in sorted(out)[:limit]]

    def search_dungeons(self, text, limit=25):
        q = text.replace(" ", "").lower()
        return [d for d in self.dungeons.values() if q in (d["ko"] + d["en"]).replace(" ", "").lower()][:limit]
