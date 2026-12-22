"""착용 장비와 드롭 아이템을 비교한다.

가중치는 직업 역할별 대략적인 기준이며 시뮬레이션 결과가 아니다. 자유롭게 고쳐 쓰면 된다.
hit, crit, scrit, shit, dodge, parry는 1%당 값이고 나머지는 1당 값이다.
"""
_CAST = {"sp": 1, "school": .8, "int": .5, "sta": .3, "spi": .15, "mp5": .8, "scrit": 8, "shit": 10, "arm": .01}
_HEAL = {"heal": .6, "sp": .6, "int": 1, "spi": .5, "mp5": 1.8, "sta": .25, "scrit": 6, "arm": .01}
_TANK = {"sta": 1, "str": .5, "agi": .6, "def": 1.5, "dodge": 12, "parry": 12, "hit": 5, "arm": .07, "ap": .1}
_MELEE = {"str": 1, "agi": .7, "ap": .5, "crit": 13, "hit": 12, "sta": .3, "dps": 3, "arm": .01}
_AGILE = {"agi": 1, "str": .5, "ap": .5, "crit": 13, "hit": 13, "sta": .3, "dps": 3, "arm": .01}

ROLES = {
    1: {"딜러": _MELEE, "탱커": {**_TANK, "dps": 1}},
    2: {"딜러": _MELEE, "탱커": {**_TANK, "dps": 1, "sp": .3, "int": .2}, "힐러": _HEAL},
    3: {"딜러": {"agi": 1, "ap": .3, "rap": .4, "int": .3, "sta": .3, "crit": 13, "hit": 13, "mp5": .5, "rdps": 3, "arm": .01}},
    4: {"딜러": _AGILE},
    5: {"딜러": _CAST, "힐러": _HEAL},
    7: {"근접 딜러": _MELEE, "주문 딜러": _CAST, "힐러": _HEAL},
    8: {"딜러": _CAST},
    9: {"딜러": {**_CAST, "sta": .5}},
    # 표범과 곰은 무기 공격력을 쓰지 않으므로 dps를 넣지 않는다
    11: {"야성 딜러(표범)": {"str": 1.2, "agi": 1, "ap": .5, "crit": 12, "hit": 12, "sta": .3, "int": .1, "arm": .01},
         "야성 탱커(곰)": {**_TANK, "arm": .1}, "주문 딜러(조화)": _CAST, "힐러(회복)": _HEAL},
}
LABEL = {"str": "힘", "agi": "민첩", "sta": "체력", "int": "지능", "spi": "정신력", "ap": "전투력", "rap": "원거리 전투력",
         "sp": "주문력", "school": "속성 주문력", "heal": "치유량", "mp5": "5초당 마나", "crit": "치명타%", "hit": "적중%",
         "scrit": "주문 극대화%", "shit": "주문 적중%", "def": "방어 숙련", "dodge": "회피%", "parry": "무기 막기%",
         "dps": "초당 공격력", "arm": "방어도"}
PRIMARY = {"str", "agi", "sta", "int", "spi"}
SLOTS = {1: ["HEAD"], 2: ["NECK"], 3: ["SHOULDER"], 5: ["CHEST"], 20: ["CHEST"], 6: ["WAIST"], 7: ["LEGS"], 8: ["FEET"],
         9: ["WRIST"], 10: ["HANDS"], 11: ["FINGER_1", "FINGER_2"], 16: ["BACK"], 13: ["MAIN_HAND"], 21: ["MAIN_HAND"],
         17: ["MAIN_HAND"], 14: ["OFF_HAND"], 22: ["OFF_HAND"], 23: ["OFF_HAND"], 15: ["RANGED"], 25: ["RANGED"],
         26: ["RANGED"], 28: ["RANGED"]}  # 장신구(12)는 발동 효과가 핵심이라 자동 비교하지 않는다
SLOT_KO = {"HEAD": "머리", "NECK": "목", "SHOULDER": "어깨", "BACK": "등", "CHEST": "가슴", "WRIST": "손목", "HANDS": "손",
           "WAIST": "허리", "LEGS": "다리", "FEET": "발", "FINGER_1": "반지 1", "FINGER_2": "반지 2", "TRINKET_1": "장신구 1",
           "TRINKET_2": "장신구 2", "MAIN_HAND": "주장비", "OFF_HAND": "보조장비", "RANGED": "원거리"}


# 입구가 한 진영의 대도시 안에 있는 던전. 상대 진영은 사실상 가기 어렵다
HOME = {"389": "HORDE", "2999": "HORDE", "34": "ALLIANCE", "3065": "ALLIANCE"}
FACTION_KO = {"HORDE": "호드", "ALLIANCE": "얼라이언스"}


def hostile(d, ch):
    """상대 진영 도시 안의 던전이면 그 진영 이름, 아니면 None."""
    home = HOME.get(d["id"])
    return FACTION_KO[home] if home and ch and ch.faction and ch.faction != home else None


def default_role(cls):
    return next(iter(ROLES[cls]))


# 가장 많이 찍은 특성 이름으로 역할의 기본값을 짐작한다 (사용자가 언제든 바꿀 수 있다)
HEAL_TREES, TANK_TREES = {"신성", "수양", "회복", "복원"}, {"방어", "보호"}


def role_from_talents(cls, talents):
    trees = [t.rsplit(" ", 1) for t in (talents or "").split(" / ") if t]
    trees = [(int(n), name) for name, n in trees if n.isdigit()]
    top = max(trees)[1] if trees else ""
    word = "힐러" if top in HEAL_TREES else "탱커" if top in TANK_TREES else None
    return next((r for r in ROLES[cls] if word and word in r), None)


def role_of(cls, saved):
    return saved if saved in ROLES[cls] else default_role(cls)


class Advisor:
    def __init__(self, db):
        self.db = db

    def worn_stats(self, piece):
        """API가 주는 실제 값을 우선하고, API에 없는 착용 효과(전투력 등)만 클래식 자료로 채운다."""
        local = self.db.stats.get(piece["id"], {})
        if not piece["stats"]:
            return local
        return {**{k: v for k, v in local.items() if k not in PRIMARY}, **piece["stats"]}

    @staticmethod
    def score(stats, weights, ranged=False):
        total = sum(weights.get(k, 0) * v for k, v in stats.items() if k != "dps")
        return total + weights.get("rdps" if ranged else "dps", 0) * stats.get("dps", 0)

    def compare(self, iid, ch, role):
        """None(비교 불가 또는 나아지지 않음) 또는 dict(kind, worn, gain, text)."""
        it = self.db.items[iid]
        slots = SLOTS.get(it["i"])
        if not slots or not self.db.usable(iid, ch.cls, ch.level) or it["r"] > ch.level:
            return None
        main = ch.gear.get("MAIN_HAND")
        if slots == ["OFF_HAND"] and main and main["two_hand"]:
            return None  # 양손 무기를 쓰는 중이면 보조장비만 따로 비교할 수 없다
        if slots == ["MAIN_HAND"] and it["i"] != 17 and main and main["two_hand"]:
            return None  # 양손 무기를 한손 무기 하나로 바꾸는 것은 업그레이드가 아니다
        if it["i"] == 17 and "탱커" in role and ch.cls != 11:
            return None  # 전사와 성기사 탱커는 방패를 든다
        off = ch.gear.get("OFF_HAND")
        if it["c"] == 2 and slots == ["OFF_HAND"] and off and "dps" not in self.worn_stats(off):
            return None  # 방패를 든 사람에게 보조 무기를 권하지 않는다
        if any(ch.gear.get(s, {}).get("id") == iid for s in slots):
            return None
        weights, ranged = ROLES[ch.cls][role], slots == ["RANGED"]
        if it["i"] == 17:
            slots = ["MAIN_HAND", "OFF_HAND"]
        worn = [(s, ch.gear.get(s)) for s in slots]

        def value(p):
            return self.score(self.worn_stats(p), weights, ranged) if p else 0
        if it["i"] == 17:  # 양손 무기는 주장비와 보조장비의 합과 비교
            pieces = [p for _, p in worn if p]
            now = sum(map(value, pieces))
        else:  # 반지는 약한 쪽과 비교
            slot, piece = min(worn, key=lambda sp: value(sp[1]))
            pieces, now = [piece] if piece else [], value(piece)
        name = " + ".join(p["name"] for p in pieces) or "빈 칸"

        new = self.db.stats.get(iid)
        blind = any(not self.worn_stats(p) for p in pieces)  # 착용 장비의 능력치를 모르면 점수로 비교하지 않는다
        if blind or not new or set(new) <= {"arm"}:  # Forever 신규 아이템이거나 능력치가 무작위인 아이템
            old = max((p["ilvl"] or 0 for p in pieces), default=0)
            if not it["l"] or it["l"] <= old or (pieces and not old):
                return None
            return {"kind": "check", "worn": name, "gain": (it["l"] - old) / 100,
                    "text": f"아이템 레벨 {old or '없음'} → {it['l']}, 능력치 확인 필요"}
        # 초당 공격력만 보고 전사에게 지능 지팡이를 권하지 않도록, 쓸모없는 능력치가 더 많으면 뺀다
        main_stats = [(weights.get(k, 0) >= .5, new.get(k, 0)) for k in ("str", "agi", "int", "spi")]
        if sum(v for ok, v in main_stats if not ok) > sum(v for ok, v in main_stats if ok) + new.get("ap", 0) / 2:
            return None
        gain = self.score(new, weights, ranged) - now
        if gain <= max(0.5, now * 0.03):
            return None
        before = {}
        for p in pieces:
            for k, v in self.worn_stats(p).items():
                before[k] = before.get(k, 0) + v
        rel = "rdps" if ranged else "dps"
        diff = [(k, round(new.get(k, 0) - before.get(k, 0), 1)) for k in LABEL
                if weights.get(rel if k == "dps" else k) and k != "arm"]
        ap = dict(diff).get("ap")
        diff = [f"{LABEL[k]} {v:+g}" for k, v in diff if v and not (k == "rap" and v == ap)]
        return {"kind": "better", "worn": name, "gain": gain, "text": ", ".join(diff[:5]) or "방어도 상승"}

    def dungeon(self, d, ch, role):
        out = {}
        for b in d["b"]:
            for iid, *_ in b["l"]:
                if iid not in out:
                    r = self.compare(iid, ch, role)
                    if r:
                        out[iid] = r
        return out

    def best_dungeons(self, ch, role, limit=5):
        """지금 레벨로 갈 만한 던전을 '나아지는 부위 수' 순으로."""
        rows = []
        for d in self.db.dungeons.values():
            if d["raid"] or hostile(d, ch) or not d["lv"][0] <= ch.level or d["lv"][1] < ch.level - 5:
                continue
            found = self.dungeon(d, ch, role)
            slots = {SLOTS[self.db.items[i]["i"]][0] for i, r in found.items() if r["kind"] == "better"}
            maybe = sum(r["kind"] == "check" for r in found.values())
            if slots or maybe:
                fit = d["lv"][0] <= ch.level <= d["lv"][1]
                rows.append((-(len(slots) + min(maybe, 4) * .25 + fit), abs(sum(d["lv"]) / 2 - ch.level), d, len(slots), maybe))
        rows.sort(key=lambda r: r[:2])
        return [r[2:] for r in rows[:limit]]
