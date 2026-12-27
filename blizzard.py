"""Blizzard 캐릭터 API (전투정보실과 같은 원본). Forever용은 공식 문서가 없어 응답이 바뀔 수 있다."""
import asyncio
import logging
import os
import re
import time
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import quote

import aiohttp

log = logging.getLogger("lootbot")
REGION = "kr"
# Blizzard 키 없이 실행할 때 캐릭터 기능을 누른 사람에게 보이는 안내. 서식 기호 없이 쓴다
NO_KEYS = ("캐릭터 조회는 아직 켜지지 않았어요.\n"
           "던전, 레벨, 아이템 찾기는 그대로 쓸 수 있습니다.\n"
           "봇 관리자가 python run.py --setup 으로 Blizzard 키를 넣으면 켜집니다.")
CACHE_SECONDS = 600
REFRESH_SECONDS = 30  # 새로고침을 연달아 눌러도 이 간격 안에서는 다시 조회하지 않는다


class CharacterError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 오류."""


class NotFound(CharacterError):
    """그런 캐릭터가 없음."""


@dataclass
class Character:
    name: str
    slug: str
    level: int
    cls: int
    cls_name: str
    race: str
    ilvl: int | None = None
    guild: str | None = None
    faction: str | None = None  # ALLIANCE, HORDE
    avatar: str | None = None
    talents: str | None = None
    gear: dict = field(default_factory=dict)  # 칸 -> {id, name, ilvl, stats, two_hand}

    @property
    def url(self):
        return f"https://worldofwarcraft.blizzard.com/ko-kr/forever/{REGION}/armory/character/{quote(self.slug)}"


def split_name(text):
    return [p for p in re.split(r"[\s#\-]+", unicodedata.normalize("NFC", text).strip()) if p]


def guess_slugs(text):
    """띄어쓰기를 빼먹은 '묵직망치'를 나눌 수 있는 모든 위치로 나눠 본다. 이름과 성은 두 글자 이상으로 본다."""
    parts = split_name(text)
    if len(parts) != 1 or not parts[0].isalpha() or not 4 <= len(parts[0]) <= 12:
        return []
    word = parts[0].lower()
    return [f"{word[:k]}-{word[k:]}" for k in range(2, len(word) - 1)]


def make_slug(text):
    """'묵직 망치' -> '묵직-망치'. 이름과 성이 모두 있어야 한다."""
    parts = split_name(text)
    if len(parts) != 2 or not all(p.isalpha() for p in parts):
        raise CharacterError("이름과 성을 띄어쓰기로 구분해 모두 입력하세요.\n예: 묵직 망치")
    return "-".join(parts).lower()


API_STAT = {
    "STRENGTH": "str", "AGILITY": "agi", "STAMINA": "sta", "INTELLECT": "int", "SPIRIT": "spi",
}


def parse_gear(data):
    gear = {}
    for it in data.get("equipped_items", []):
        stats = {}
        for s in it.get("stats", []):
            key = API_STAT.get(s.get("type", {}).get("type"))
            if key and not s.get("is_negated"):
                stats[key] = stats.get(key, 0) + s.get("value", 0)
        if it.get("armor", {}).get("value"):
            stats["arm"] = it["armor"]["value"]
        if it.get("weapon", {}).get("dps", {}).get("value"):
            stats["dps"] = round(it["weapon"]["dps"]["value"], 1)
        gear[it["slot"]["type"]] = {
            "id": it["item"]["id"], "name": it.get("name") or f"#{it['item']['id']}",
            "ilvl": it.get("level", {}).get("value"), "stats": stats,
            "two_hand": it.get("inventory_type", {}).get("type") == "TWOHWEAPON",
        }
    return gear


def parse_talents(data):
    group = next((g for g in data.get("specialization_groups", []) if g.get("is_active")), {})
    trees = [(s.get("specialization_name") or s.get("specialization", {}).get("name"), s.get("spent_points", 0))
             for s in group.get("specializations", [])]
    return " / ".join(f"{n} {p}" for n, p in trees if n) or None


class Armory:
    def __init__(self):
        self.http = None
        self.token, self.token_until = None, 0
        self.cache = {}
        self.misses = {}  # 못 찾은 이름 -> 시각. 같은 오타로 API를 거듭 부르지 않는다
        self.gate = asyncio.Semaphore(8)

    @staticmethod
    def ready():
        """Blizzard 키가 있어 캐릭터를 조회할 수 있는지. 키는 선택이라 없을 수 있다."""
        return bool(os.getenv("BLIZZARD_CLIENT_ID") and os.getenv("BLIZZARD_CLIENT_SECRET"))

    async def close(self):
        if self.http:
            await self.http.close()

    async def _login(self):
        cid, secret = os.getenv("BLIZZARD_CLIENT_ID"), os.getenv("BLIZZARD_CLIENT_SECRET")
        if not cid or not secret:
            raise CharacterError(NO_KEYS)
        if self.http is None:
            self.http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12))
        async with self.http.post("https://oauth.battle.net/token", data={"grant_type": "client_credentials"},
                                  auth=aiohttp.BasicAuth(cid, secret)) as r:
            if r.status != 200:
                log.error("Blizzard 로그인 실패 (%s). python run.py --setup 으로 키를 확인하세요.", r.status)
                raise CharacterError("캐릭터 조회 설정에 문제가 있습니다.\n봇 관리자에게 알려 주세요.")
            data = await r.json()
        self.token, self.token_until = data["access_token"], time.time() + data["expires_in"] - 300

    async def _get(self, path):
        code, data = await self._fetch(path)
        if code == 401:  # 토큰이 예정보다 일찍 만료된 경우 한 번만 다시 로그인한다
            await self._login()
            code, data = await self._fetch(path)
        if code == 404:
            return None
        if code != 200:
            log.warning("캐릭터 조회 실패: 응답 %s", code)
            raise CharacterError("Blizzard 서버가 잠시 응답하지 않습니다.\n조금 뒤 다시 시도하세요.")
        return data

    async def _fetch(self, path):
        url = f"https://{REGION}.api.blizzard.com/profile/wow/character/{path}"
        async with self.gate, self.http.get(url, params={"namespace": f"profile-forever-{REGION}", "locale": "ko_KR"},
                                 headers={"Authorization": f"Bearer {self.token}"}) as r:
            return r.status, await r.json() if r.status == 200 else None

    async def get(self, text, fresh=False):
        key = " ".join(split_name(text)).lower()
        if time.time() - self.misses.get(key, (0, ""))[0] < REFRESH_SECONDS:
            raise CharacterError(self.misses[key][1])
        try:
            return await self._lookup(text, fresh)
        except NotFound as e:
            if len(self.misses) > 500:
                self.misses.clear()
            self.misses[key] = (time.time(), str(e))
            raise

    async def _lookup(self, text, fresh):
        guesses = guess_slugs(text)
        slug = None if guesses else make_slug(text)
        hit = self.cache.get(slug)
        if hit and time.time() - hit[0] < (REFRESH_SECONDS if fresh else CACHE_SECONDS):
            return hit[1]
        try:
            if time.time() >= self.token_until:
                await self._login()
            if guesses:
                found = [(s, m) for s, m in zip(guesses, await asyncio.gather(*(self._get(quote(s)) for s in guesses))) if m]
                if len(found) > 1:
                    names = "\n".join(s.replace("-", " ") for s, _ in found)
                    raise CharacterError(f"비슷한 캐릭터가 여럿입니다.\n띄어쓰기를 넣어 다시 입력하세요.\n{names}")
                if not found:
                    raise NotFound(f"'{text.strip()}' 캐릭터를 찾지 못했습니다.\n"
                                         "이름과 성을 띄어쓰기로 구분해 입력하세요.\n예: 묵직 망치")
                slug, main = found[0]
            else:
                main = await self._get(quote(slug))
            base = quote(slug)
            if main is None:
                raise NotFound(
                    f"'{text.strip()}' 캐릭터를 찾지 못했습니다.\n"
                    "10레벨 이상이고, 한 번 이상 로그아웃한 캐릭터만 조회됩니다.\n"
                    "철자가 맞다면 Battle.net 개인정보 설정에서 게임 데이터 공개가 켜져 있는지 확인하세요.")
            gear, spec, media = await asyncio.gather(
                self._get(f"{base}/equipment"), self._get(f"{base}/specializations"),
                self._get(f"{base}/character-media"), return_exceptions=True)
        except (aiohttp.ClientError, TimeoutError) as e:
            raise CharacterError("Blizzard 서버에 연결하지 못했습니다.\n잠시 뒤 다시 시도하세요.") from e
        if isinstance(gear, Exception):  # 장비 없이 추천하면 전부 업그레이드로 잘못 나온다
            raise CharacterError("장비 정보를 받지 못했습니다.\n잠시 뒤 다시 시도하세요.")
        spec = spec if isinstance(spec, dict) else {}
        media = media if isinstance(media, dict) else {}
        ch = Character(
            name=" ".join(x for x in (main.get("name"), main.get("surname")) if x), slug=slug, level=main["level"],
            cls=main["character_class"]["id"], cls_name=main["character_class"].get("name") or "",
            race=main.get("race", {}).get("name") or "", ilvl=main.get("equipped_item_level"),
            guild=main.get("guild", {}).get("name"), faction=main.get("faction", {}).get("type"), gear=parse_gear(gear or {}), talents=parse_talents(spec),
            avatar=next((a["value"] for a in media.get("assets", []) if a.get("key") == "avatar"), None))
        if len(self.cache) > 300:
            self.cache.clear()
        self.cache[slug] = (time.time(), ch)
        return ch
