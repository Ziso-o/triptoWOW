"""Discord Components V2 화면."""
import json
import logging
import os
import time
from pathlib import Path

import discord
from discord import ui

from advisor import ROLES, SLOT_KO, Advisor, hostile, role_from_talents, role_of
from blizzard import NO_KEYS, Armory, CharacterError
from loot import CLASSES, QUALITY, LootDB

db = LootDB()
advisor = Advisor(db)
armory = Armory()
PROFILE = Path(os.getenv("STATE_DIR") or Path(__file__).parent / "var") / "profiles.json"
PAGE = 5
TIMEOUT = 3600
NEW, NORMAL, RAID = 0xE0A030, 0x3B82C4, 0x9B4DCA


log = logging.getLogger("lootbot")


async def report_error(interaction, error):
    """예상 못한 오류. 자세한 내용은 로그에만 남기고 사용자에게는 할 일을 알린다."""
    log.error("처리 중 오류", exc_info=error)
    text = "봇에 문제가 생겼습니다. 잠시 뒤 다시 눌러 주세요. 계속되면 관리자에게 알려 주세요."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True)
        else:
            await interaction.response.send_message(text, ephemeral=True)
    except discord.HTTPException:
        pass


class Screen(ui.LayoutView):
    async def on_error(self, interaction, error, item):
        await report_error(interaction, error)


class Form(ui.Modal):
    async def on_error(self, interaction, error):
        await report_error(interaction, error)


# ---------- 사용자별 직업·레벨 저장 ----------
def _profiles():
    try:
        return json.loads(PROFILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError:  # 다음 저장 때 덮어써 사라지지 않도록 옆에 남긴다
        PROFILE.replace(PROFILE.with_suffix(f".broken-{int(time.time())}.json"))
        return {}


def get_profile(uid):
    return _profiles().get(str(uid), {})


def save_profile(uid, **changes):
    data = _profiles()
    data[str(uid)] = {**data.get(str(uid), {}), **changes}
    PROFILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = PROFILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(PROFILE)


async def my_character(uid):
    """(등록한 캐릭터, 안내 문구). 조회에 실패해도 일반 화면으로 이어지게 하고 이유만 알린다."""
    name = get_profile(uid).get("char")
    if not name:
        return None, None
    if not armory.ready():
        return None, "캐릭터 조회가 꺼져 있어 장비 비교 없이 보여 드립니다."
    try:
        return await armory.get(name), None
    except CharacterError:
        return None, "캐릭터 정보를 불러오지 못해 장비 비교 없이 보여 드립니다."


def plain(text):
    """사용자가 입력한 글자가 서식, 링크, 멘션으로 바뀌지 않게 한다."""
    text = discord.utils.escape_mentions(discord.utils.escape_markdown(text))
    return text.replace("[", "\\[").replace("](", "]\u200b(")


def note_view(text, *, retry=False):
    view = Screen(timeout=TIMEOUT if retry else None)
    box = ui.Container(ui.TextDisplay(text), accent_colour=NEW)
    if retry:
        async def again(interaction):
            await interaction.response.send_modal(CharacterModal())
        box.add_item(ui.ActionRow(Btn("다시 입력", again, style=discord.ButtonStyle.primary)))
    view.add_item(box)
    return view


# ---------- 공통 조각 ----------
def pct_text(pct, kills):
    if not pct:
        return ""
    return f" {pct}% (Forever 실측 {kills}회)" if kills else f" {pct}% (옛 클래식 확률)"


def level_text(d):
    lo, hi = d["lv"]
    return f"{lo}" if lo == hi else f"{lo}~{hi}"


def dungeon_header(d):
    line = f"{d['en']} · 추천 레벨 {level_text(d)}" + (" · 신규 던전" if d["new"] and not d["raid"] else "")
    if d["at"]:
        zone, x, y = d["at"]
        line += f"\n입구: {zone}" + (f" ({x}, {y})" if x is not None else "")
    return f"## {d['ko']}\n{line}"


def accent(d):
    return RAID if d["raid"] else NEW if d["new"] else NORMAL


def item_section(iid, detail, up=None):
    it = db.items[iid]
    head = QUALITY.get(it["q"])
    bits = [b for b in (head, db.item_type(iid), f"착용 레벨 {it['r']}" if it["r"] else None) if b]
    text = f"**[{db.item_name(iid)}]({db.item_url(iid)})**\n{' · '.join(bits)}\n{detail}"
    if up:
        mark = "교체 추천" if up["kind"] == "better" else "비교해 볼 만함"
        text += f"\n**{mark}** (지금: {up['worn']})\n{up['text']}"
    icon = db.icons.get(iid)
    side = ui.Thumbnail(icon) if icon else ui.Button(label="능력치", url=db.item_url(iid))
    return ui.Section(ui.TextDisplay(text), accessory=side)


class Btn(ui.Button):
    def __init__(self, label, handler, **kw):
        super().__init__(label=label, **kw)
        self.handler = handler

    async def callback(self, interaction):
        await self.handler(interaction)


class Pick(ui.Select):
    def __init__(self, placeholder, options, handler, **kw):
        super().__init__(placeholder=placeholder, options=options, **kw)
        self.handler = handler

    async def callback(self, interaction):
        await self.handler(interaction, self.values[0])


# ---------- 던전 화면 ----------
class DungeonView(Screen):
    def __init__(self, dungeon_id, uid, *, boss=None, cls="profile", page=0, shared=False, char=None, role=None,
                 notice=None):
        super().__init__(timeout=None if shared else TIMEOUT)
        self.d, self.uid, self.boss, self.page, self.shared = db.dungeons[dungeon_id], uid, boss, page, shared
        self.char, self.notice = char, notice
        if cls == "profile":
            cls = char.cls if char else get_profile(uid).get("cls")
        self.cls = cls
        self.role = role_of(char.cls, role or get_profile(uid).get("role")) if char else None
        self.build()

    def build(self):
        self.clear_items()
        d = self.d
        char = self.char if self.char and self.char.cls == self.cls else None
        box = ui.Container(accent_colour=accent(d))
        warn = hostile(d, char)
        notes = [f"**주의**: 입구가 {warn} 도시 안이라 지금 캐릭터로는 가기 어렵습니다." if warn else None, self.notice]
        box.add_item(ui.TextDisplay("\n".join([dungeon_header(d), *(n for n in notes if n)])))
        if not self.shared:
            bosses = [b["n"] for b in d["b"]]
            # 선택 메뉴는 25칸이 한계라 '전체' 1칸을 빼고 24명씩 나눈다
            for k in range(0, len(bosses), 24):
                opts = [discord.SelectOption(label="보스 전체", value="*", default=self.boss is None)] if k == 0 else []
                opts += [discord.SelectOption(label=db.boss_name(b)[:100], value=b, default=b == self.boss,
                                              description=b if db.boss_name(b) not in (b, "일반 몬스터") else None)
                         for b in bosses[k:k + 24]]
                hint = "보스 고르기" if k == 0 else "보스 더 보기"
                box.add_item(ui.ActionRow(Pick(hint, opts, self.on_boss)))
            opts = [discord.SelectOption(label="모든 직업 (제작 도안 포함)", value="0", default=not self.cls)]
            opts += [discord.SelectOption(label=f"{n} 착용 가능 장비",
                                          value=str(c), default=c == self.cls) for c, n in CLASSES.items()]
            box.add_item(ui.ActionRow(Pick("내 직업 고르기", opts, self.on_class)))
        box.add_item(ui.Separator())

        # 던전 추천 상한 레벨에 착용할 수 있는 재질만 남긴다 (예: 사냥꾼 사슬은 40부터)
        rows = db.drops(d["id"], self.boss, self.cls, max(d["lv"][1], char.level if char else 0))
        ups = advisor.dungeon(d, char, self.role) if char else {}
        rank = {"better": 0, "check": 1}
        rows.sort(key=lambda r: (rank[ups[r[0]]["kind"]], -ups[r[0]]["gain"]) if r[0] in ups else (2, 0))
        pages = max(1, -(-len(rows) // PAGE))
        self.page = min(self.page, pages - 1)
        title = db.boss_name(self.boss) if self.boss else "보스 전체"
        who = f"{char.name} ({self.role})" if char else CLASSES[self.cls] if self.cls else "모든 직업"
        box.add_item(ui.TextDisplay(f"### {title}\n{who} 기준 {len(rows)}개 · {self.page + 1}/{pages} 쪽"))
        for iid, src in rows[self.page * PAGE:(self.page + 1) * PAGE]:
            names = [db.boss_name(b) + pct_text(p, k) for b, p, k in src[:3]]
            more = f" 외 {len(src) - 3}곳" if len(src) > 3 else ""
            box.add_item(item_section(iid, "드롭: " + ", ".join(names) + more, ups.get(iid)))
        if not rows:
            box.add_item(ui.TextDisplay("이 조건에 맞는 장비가 없습니다.\n직업이나 보스를 바꿔 보세요."))
        if not self.shared:
            box.add_item(ui.ActionRow(
                Btn("이전", self.on_prev, disabled=self.page == 0),
                Btn("다음", self.on_next, disabled=self.page >= pages - 1),
                Btn("파티에 공유", self.on_share, style=discord.ButtonStyle.primary),
                Btn("던전 목록", self.on_list)))
        box.add_item(ui.TextDisplay(f"-# 드롭 자료 {db.imported} 기준, 일부 이름과 드롭 출처 wowf.io/ko. " + (
            "비교는 클래식 능력치 기준 추정입니다." if ups else "착용 가능 여부만 거르며 추천 순위는 아닙니다.")))
        self.add_item(box)

    async def refresh(self, interaction):
        self.build()
        await interaction.response.edit_message(view=self)

    async def on_boss(self, interaction, value):
        self.boss, self.page = None if value == "*" else value, 0
        await self.refresh(interaction)

    async def on_class(self, interaction, value):
        self.cls, self.page = int(value) or None, 0
        save_profile(interaction.user.id, cls=self.cls)
        await self.refresh(interaction)

    async def on_prev(self, interaction):
        self.page -= 1
        await self.refresh(interaction)

    async def on_next(self, interaction):
        self.page += 1
        await self.refresh(interaction)

    async def on_share(self, interaction):
        view = DungeonView(self.d["id"], self.uid, boss=self.boss, cls=self.cls, page=self.page, shared=True,
                           char=self.char, role=self.role)
        await interaction.response.send_message(view=view)

    async def on_list(self, interaction):
        await interaction.response.edit_message(view=ListView(interaction.user.id))


# ---------- 던전 목록 ----------
class ListView(Screen):
    def __init__(self, uid, level=None):
        super().__init__(timeout=TIMEOUT)
        self.uid = uid
        box = ui.Container(accent_colour=NORMAL)
        if level:
            found = db.for_level(level)
            first = min(d["lv"][0] for d in db.dungeons.values())
            lines = "\n".join(f"**{d['ko']}** · {level_text(d)}" for d in found) or (
                f"아직 갈 수 있는 던전이 없습니다.\n첫 던전은 {first}레벨부터입니다. {first - level}레벨만 더 올리면 됩니다.\n"
                "얼라이언스는 **영주의 전당**, 호드는 **성난불길 협곡**이 첫 던전입니다.")
            box.add_item(ui.TextDisplay(f"## 레벨 {level}에 맞는 던전\n{lines}"))
            if found:
                box.add_item(self.menu("던전 고르기", found))
        else:
            box.add_item(ui.TextDisplay("## 던전 목록\n레벨 구간에서 던전을 고르세요."))
            five = [d for d in db.dungeons.values() if not d["raid"]]
            bands = [("레벨 13~29", 0, 29), ("레벨 30~49", 30, 49), ("레벨 50~60", 50, 60)]
            for name, lo, hi in bands:
                box.add_item(self.menu(name, [d for d in five if lo <= d["lv"][0] <= hi]))
            box.add_item(self.menu("공격대 (10명 이상)", [d for d in db.dungeons.values() if d["raid"]]))
        self.add_item(box)

    def menu(self, hint, dungeons):
        opts = [discord.SelectOption(label=d["ko"], value=d["id"],
                                     description=f"{level_text(d)} 레벨 · {d['en']}"[:100]) for d in dungeons[:25]]
        return ui.ActionRow(Pick(hint, opts, self.on_pick))

    async def on_pick(self, interaction, value):
        await interaction.response.defer()  # 캐릭터 조회가 3초를 넘길 수 있다
        char, notice = await my_character(interaction.user.id)
        await interaction.edit_original_response(
            view=DungeonView(value, interaction.user.id, char=char, notice=notice))


# ---------- 아이템 화면 ----------
class ItemView(Screen):
    def __init__(self, ids, title, uid=None):
        super().__init__(timeout=TIMEOUT)
        self.ids, self.title, self.page = ids, title, 0
        self.cls = get_profile(uid).get("cls") if uid else None
        self.build()

    def build(self):
        self.clear_items()
        ids, pages = self.ids, max(1, -(-len(self.ids) // PAGE))
        box = ui.Container(accent_colour=NORMAL)
        count = f"\n{len(ids)}개 · {self.page + 1}/{pages} 쪽" if pages > 1 else ""
        box.add_item(ui.TextDisplay(f"## {plain(self.title)}{count}"))
        for iid in ids[self.page * PAGE:(self.page + 1) * PAGE]:
            src = db.sources[iid]
            where = [f"{db.dungeons[d]['ko']} {db.boss_name(b)}{pct_text(p, k)}" for d, b, p, k in src[:3]]
            more = f" 외 {len(src) - 3}곳" if len(src) > 3 else ""
            fit = ""
            if self.cls and db.is_gear(iid):
                fit = CLASSES[self.cls] + (" 착용 가능" if db.usable(iid, self.cls) else " 직업은 착용할 수 없음") + "\n"
            box.add_item(item_section(iid, fit + "드롭: " + ", ".join(where) + more))
        if not ids:
            box.add_item(ui.TextDisplay("찾는 아이템이 없습니다.\n이름 일부나 종류(지팡이, 반지, 망토)로 다시 찾아보세요."))
        if pages > 1:
            box.add_item(ui.ActionRow(Btn("이전", self.on_prev, disabled=self.page == 0),
                                      Btn("다음", self.on_next, disabled=self.page >= pages - 1)))
        self.add_item(box)

    async def on_prev(self, interaction):
        self.page -= 1
        self.build()
        await interaction.response.edit_message(view=self)

    async def on_next(self, interaction):
        self.page += 1
        self.build()
        await interaction.response.edit_message(view=self)


def search_for(uid, text):
    """등록한 캐릭터가 있으면 직업과 레벨에 맞는 것부터."""
    p = get_profile(uid)
    return db.search(text, 200, p.get("cls"), p.get("level"))


# ---------- 캐릭터 화면 ----------
class CharacterView(Screen):
    def __init__(self, char, uid, *, role=None, shared=False):
        super().__init__(timeout=None if shared else TIMEOUT)
        self.char, self.uid, self.shared = char, uid, shared
        profile = get_profile(uid)
        self.mine = profile.get("char") == char.slug
        self.role = role_of(char.cls, role or (profile.get("role") if self.mine else None) or role_from_talents(char.cls, char.talents))
        self.build()

    def build(self):
        self.clear_items()
        c = self.char
        box = ui.Container(accent_colour=NEW)
        line = " · ".join(str(x) for x in (f"레벨 {c.level}", c.race, c.cls_name or CLASSES[c.cls],
                                           f"장비 레벨 {c.ilvl}" if c.ilvl else None) if x)
        extra = [f"길드: {c.guild}" if c.guild else None, f"특성: {c.talents}" if c.talents else None]
        head = ui.TextDisplay("\n".join([f"## {c.name}", line, *(x for x in extra if x)]))
        box.add_item(ui.Section(head, accessory=ui.Thumbnail(c.avatar)) if c.avatar else head)
        box.add_item(ui.Separator())
        if not self.shared and len(ROLES[c.cls]) > 1:
            opts = [discord.SelectOption(label=r, value=r, default=r == self.role) for r in ROLES[c.cls]]
            box.add_item(ui.ActionRow(Pick("내 역할", opts, self.on_role)))
        best = advisor.best_dungeons(c, self.role)
        lines = [f"**{d['ko']}** ({level_text(d)})\n" + ", ".join(
            x for x in (f"교체 추천 부위 {n}곳" if n else None, f"비교해 볼 아이템 {m}개" if m else None) if x)
                 for d, n, m in best]
        box.add_item(ui.TextDisplay(f"### 가면 좋은 던전 ({self.role})\n" +
                                    ("\n".join(lines) or "지금 장비보다 나은 드롭을 찾지 못했습니다.")))
        if best and not self.shared:
            opts = [discord.SelectOption(label=d["ko"], value=d["id"], description=f"{level_text(d)} 레벨") for d, *_ in best]
            box.add_item(ui.ActionRow(Pick("던전을 골라 추천 아이템 보기", opts, self.on_dungeon)))
        have = [f"{ko}: {c.gear[s]['name']}" + (f" ({c.gear[s]['ilvl']})" if c.gear[s]["ilvl"] else "")
                for s, ko in SLOT_KO.items() if s in c.gear]
        two_hand = c.gear.get("MAIN_HAND", {}).get("two_hand")
        empty = [ko for s, ko in SLOT_KO.items() if s not in c.gear and not (s == "OFF_HAND" and two_hand)]
        box.add_item(ui.Separator())
        box.add_item(ui.TextDisplay("### 착용 장비\n" + "\n".join(have or ["착용한 장비가 없습니다."]) +
                                    (f"\n**비어 있는 부위**: {', '.join(empty)}" if empty else "")))
        if not self.shared:
            box.add_item(ui.TextDisplay("장비를 바꿨다면 게임에서 **로그아웃한 뒤** 새로고침을 누르세요."))
        row = ui.ActionRow(ui.Button(label="전투정보실", url=c.url))
        if not self.shared:
            row.add_item(Btn("새로고침", self.on_refresh))
            row.add_item(Btn("파티에 공유", self.on_share, style=discord.ButtonStyle.primary))
            row.add_item(Btn("캐릭터 변경", self.on_change) if self.mine else Btn("내 캐릭터로 등록", self.on_register))
        box.add_item(row)
        box.add_item(ui.TextDisplay("-# 추천은 옛 클래식 능력치로 계산한 추정입니다."))
        self.add_item(box)

    async def on_role(self, interaction, value):
        self.role = value
        if self.mine:
            save_profile(interaction.user.id, role=value)
        self.build()
        await interaction.response.edit_message(view=self)

    async def on_dungeon(self, interaction, value):
        await interaction.response.edit_message(
            view=DungeonView(value, interaction.user.id, char=self.char, role=self.role))

    async def on_refresh(self, interaction):
        await interaction.response.defer()
        try:
            self.char = await armory.get(self.char.slug, fresh=True)
        except CharacterError as e:
            await interaction.followup.send(str(e), ephemeral=True)
            return
        self.build()
        await interaction.edit_original_response(view=self)

    async def on_share(self, interaction):
        await interaction.response.send_message(view=CharacterView(self.char, self.uid, role=self.role, shared=True))

    async def on_change(self, interaction):
        await interaction.response.send_modal(CharacterModal())

    async def on_register(self, interaction):
        register(interaction.user.id, self.char)
        save_profile(interaction.user.id, role=self.role)
        self.mine = True
        self.build()
        await interaction.response.edit_message(view=self)


def register(uid, char, role=None):
    old = get_profile(uid)
    keep = role if old.get("char") == char.slug else None  # 다른 캐릭터의 역할은 물려받지 않는다
    save_profile(uid, char=char.slug, cls=char.cls, level=char.level,
                 role=role_of(char.cls, keep or role_from_talents(char.cls, char.talents)))


async def open_character(interaction, name=None):
    """패널 버튼과 /캐릭터의 입구. Blizzard 키가 없으면 입력창 대신 쉬운 안내를 보여 준다."""
    if not armory.ready():
        await interaction.response.send_message(view=note_view(NO_KEYS), ephemeral=True)
    elif name:
        await show_character(interaction, name)
    else:
        await interaction.response.send_modal(CharacterModal())


async def show_character(interaction, name, *, save=False):
    """이름으로 조회해 본인에게만 보이는 창으로 연다."""
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        char = await armory.get(name)
    except CharacterError as e:
        await interaction.followup.send(view=note_view(plain(str(e)), retry=True), ephemeral=True)
        return
    if save:
        register(interaction.user.id, char, get_profile(interaction.user.id).get("role"))
    elif get_profile(interaction.user.id).get("char") == char.slug:
        save_profile(interaction.user.id, level=char.level)  # 레벨이 오르면 검색 순서도 따라간다
    await interaction.followup.send(view=CharacterView(char, interaction.user.id), ephemeral=True)


# ---------- 입력창 ----------
class CharacterModal(Form, title="내 캐릭터 등록"):
    who = ui.Label(text="캐릭터 이름과 성", component=ui.TextInput(placeholder="예: 묵직 망치", max_length=40))

    async def on_submit(self, interaction):
        await show_character(interaction, self.who.component.value, save=True)


class LevelModal(Form, title="내 레벨로 던전 찾기"):
    level = ui.Label(text="현재 캐릭터 레벨", component=ui.TextInput(placeholder="예: 17", max_length=2))

    async def on_submit(self, interaction):
        raw = self.level.component.value.strip()
        if not raw.isdecimal() or not 1 <= int(raw) <= 60:
            await interaction.response.send_message("레벨은 1부터 60 사이의 숫자로 입력하세요.", ephemeral=True)
            return
        await interaction.response.send_message(view=ListView(interaction.user.id, int(raw)), ephemeral=True)


class SearchModal(Form, title="아이템 찾기"):
    word = ui.Label(text="아이템 이름 일부 또는 종류", component=ui.TextInput(placeholder="예: 데피아즈단, 지팡이, 반지", max_length=40))

    async def on_submit(self, interaction):
        q = self.word.component.value.strip()
        await interaction.response.send_message(view=ItemView(search_for(interaction.user.id, q), f"'{q}' 검색 결과", interaction.user.id),
                                                ephemeral=True)


HELP = """## 던전이 처음이라면
**던전**: 5명이 함께 들어가는 모험 장소입니다.
**탱커**: 맨 앞에서 맞아 주는 사람입니다. 탱커가 먼저 움직입니다.
**힐러**: 체력을 채워 주는 사람입니다.
**딜러**: 적을 공격하는 사람입니다. 탱커가 치는 적을 같이 칩니다.
**드롭**: 보스를 잡으면 나오는 아이템입니다. 매번 다르게 나옵니다.
**입찰(Need)**: 지금 바로 입을 장비일 때 누릅니다.
**차비(Greed)**: 입지는 않지만 갖고 싶을 때 누릅니다. 입찰한 사람이 있으면 그 사람이 가져갑니다.
**포기**: 필요 없을 때 누릅니다.
**착용 레벨**: 그 레벨이 되어야 입을 수 있습니다."""


# ---------- 채널에 고정해 두는 패널 ----------
class PanelView(Screen):
    """봇이 재시작해도 동작하도록 custom_id를 고정하고 timeout을 없앤 화면."""

    def __init__(self):
        super().__init__(timeout=None)
        box = ui.Container(accent_colour=NEW)
        box.add_item(ui.TextDisplay("## 던전 드롭 안내\n버튼을 누르면 나에게만 보이는 창이 열립니다."))
        box.add_item(ui.Separator())
        rows = [
            ("**내 캐릭터**\n한 번 등록하면 장비를 보고 갈 던전을 추천합니다.", "내 캐릭터", self.on_character, "char", discord.ButtonStyle.success),
            ("**내 레벨에 맞는 던전**\n레벨만 입력하면 갈 곳을 알려 줍니다.", "레벨 입력", self.on_level, "level", discord.ButtonStyle.secondary),
            ("**던전별 드롭 아이템**\n던전, 보스, 내 직업 순서로 고릅니다.", "던전 고르기", self.on_list, "list", discord.ButtonStyle.primary),
            ("**아이템 이름으로 찾기**\n어느 보스가 주는지 알려 줍니다.", "아이템 찾기", self.on_search, "search", discord.ButtonStyle.secondary),
            ("**던전이 처음이라면**\n꼭 필요한 말만 모았습니다.", "용어 보기", self.on_help, "help", discord.ButtonStyle.secondary),
        ]
        for text, label, handler, key, style in rows:
            box.add_item(ui.Section(ui.TextDisplay(text), accessory=Btn(label, handler, custom_id=f"loot:{key}", style=style)))
        self.add_item(box)

    async def on_character(self, interaction):
        await open_character(interaction, get_profile(interaction.user.id).get("char"))

    async def on_level(self, interaction):
        await interaction.response.send_modal(LevelModal())

    async def on_list(self, interaction):
        await interaction.response.send_message(view=ListView(interaction.user.id), ephemeral=True)

    async def on_search(self, interaction):
        await interaction.response.send_modal(SearchModal())

    async def on_help(self, interaction):
        await interaction.response.send_message(view=note_view(HELP), ephemeral=True)
