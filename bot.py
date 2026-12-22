"""WoW Forever 던전 드롭 안내 Discord 봇. 실행은 run.py를 쓴다."""
import asyncio
import logging
import os

import aiohttp
import discord
from discord import app_commands
from dotenv import load_dotenv

from ui import (CharacterModal, DungeonView, ItemView, ListView, PanelView, armory, db, get_profile, my_character,
                report_error, search_for, show_character)

load_dotenv()
log = logging.getLogger("lootbot")


async def expired(interaction):
    await interaction.response.send_message("오래된 창이라 더 쓸 수 없습니다. 고정된 패널에서 다시 열어 주세요.", ephemeral=True)


class LootTree(app_commands.CommandTree):
    async def on_error(self, interaction, error):
        await report_error(interaction, getattr(error, "original", error))


class LootBot(discord.Client):
    def __init__(self):
        # 메시지 내용 같은 특수 권한은 필요 없다. 서버 목록만 받으면 된다
        super().__init__(intents=discord.Intents(guilds=True), allowed_mentions=discord.AllowedMentions.none())
        self.tree = LootTree(self)
        self.synced = set()

    async def setup_hook(self):
        self.add_view(PanelView())  # 재시작 후에도 고정 패널 버튼을 살린다

    async def register(self, guild):
        """서버마다 등록하면 명령이 바로 보인다. 서버 ID를 설정할 필요가 없다."""
        if guild.id in self.synced:
            return
        self.synced.add(guild.id)
        self.tree.copy_global_to(guild=guild)
        try:
            await self.tree.sync(guild=guild)
            log.info("명령 등록 완료: %s", guild.name)
        except discord.HTTPException as e:
            self.synced.discard(guild.id)
            log.error("명령 등록 실패: %s (%s). 초대 주소에 applications.commands가 있었는지 확인하세요.", guild.name, e.status)

    async def on_ready(self):
        for guild in self.guilds:
            await self.register(guild)
        log.info("준비 완료: %s, 서버 %d곳", self.user, len(self.guilds))
        if not self.guilds:
            log.warning("아직 초대된 서버가 없습니다. run.py가 보여 준 초대 주소를 여세요.")

    async def on_guild_join(self, guild):
        await self.register(guild)

    async def on_guild_remove(self, guild):
        self.synced.discard(guild.id)  # 다시 초대되면 새로 등록한다

    async def on_interaction(self, interaction):
        """재시작 전에 열어 둔 창을 누르면 아무 화면도 응답하지 않는다. 잠깐 기다렸다가 이유를 알린다."""
        if interaction.type is discord.InteractionType.component:
            await asyncio.sleep(1.5)
            if not interaction.response.is_done():
                await expired(interaction)

    async def close(self):
        await armory.close()
        await super().close()


bot = LootBot()


@bot.tree.command(name="캐릭터", description="캐릭터 장비와 추천 던전을 봅니다")
@app_commands.describe(이름="이름과 성 (예: 묵직 망치). 비워 두면 내 캐릭터")
@app_commands.guild_only()
async def character(interaction: discord.Interaction, 이름: app_commands.Range[str, 1, 40] | None = None):
    name = 이름 or get_profile(interaction.user.id).get("char")
    if name:
        await show_character(interaction, name)
    else:
        await interaction.response.send_modal(CharacterModal())


@bot.tree.command(name="던전", description="던전별 드롭 아이템을 봅니다")
@app_commands.describe(이름="비워 두면 목록이 열립니다")
@app_commands.guild_only()
async def dungeon(interaction: discord.Interaction, 이름: app_commands.Range[str, 1, 60] | None = None):
    found = [db.dungeons[이름]] if 이름 in db.dungeons else db.search_dungeons(이름) if 이름 else []
    if not found:
        await interaction.response.send_message(view=ListView(interaction.user.id), ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    char, notice = await my_character(interaction.user.id)
    await interaction.followup.send(
        view=DungeonView(found[0]["id"], interaction.user.id, char=char, notice=notice), ephemeral=True)


@dungeon.autocomplete("이름")
async def dungeon_ac(interaction: discord.Interaction, current: str):
    return [app_commands.Choice(name=f"{d['ko']} ({d['lv'][0]}~{d['lv'][1]})", value=d["id"])
            for d in db.search_dungeons(current)]


@bot.tree.command(name="아이템", description="아이템을 어느 보스가 주는지 찾습니다")
@app_commands.describe(이름="아이템 이름 일부나 종류 (예: 데피아즈단, 지팡이)")
@app_commands.guild_only()
async def item(interaction: discord.Interaction, 이름: app_commands.Range[str, 1, 60]):
    if 이름.isdecimal() and int(이름) in db.sources:
        ids, title = [int(이름)], db.item_name(int(이름))
    else:
        ids, title = search_for(interaction.user.id, 이름), f"'{이름[:40]}' 검색 결과"
    await interaction.response.send_message(view=ItemView(ids, title, interaction.user.id), ephemeral=True)


@item.autocomplete("이름")
async def item_ac(interaction: discord.Interaction, current: str):
    return [app_commands.Choice(name=db.item_name(i)[:100], value=str(i)) for i in db.search(current)] if current else []


@bot.tree.command(name="패널설치", description="이 채널에 드롭 안내 패널을 올립니다 (관리자용)")
@app_commands.default_permissions(manage_guild=True)
@app_commands.guild_only()
async def panel(interaction: discord.Interaction):
    await interaction.response.send_message(view=PanelView())


def main():
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise SystemExit("DISCORD_TOKEN이 없습니다. python run.py로 시작하면 입력할 수 있습니다.")
    try:
        bot.run(token, log_level=logging.INFO, root_logger=True)
    except discord.LoginFailure:
        raise SystemExit("Discord 토큰이 올바르지 않습니다. python run.py --setup 으로 다시 입력하세요.") from None
    except aiohttp.ClientConnectorError:
        raise SystemExit("Discord에 연결할 수 없습니다. 인터넷 연결이나 회사 방화벽을 확인한 뒤 다시 실행하세요.") from None


if __name__ == "__main__":
    main()
