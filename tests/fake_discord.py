"""진짜 discord.py 클라이언트가 접속하는 가짜 Discord (REST + 게이트웨이).

시뮬레이터와 달리 로그인, 명령 등록, 버튼 분배, 입력창, 응답 순서까지 discord.py의 실제 코드를 지난다.
"""
import asyncio
import json
import time

import discord
from aiohttp import WSMsgType, web

APP, GUILD, CHANNEL = "1001", "2002", "3003"
TOKEN = "fake.token.for-tests"


def user(uid, name="tester", bot=False):
    return {"id": str(uid), "username": name, "discriminator": "0", "global_name": name, "avatar": None, "bot": bot}


def js(data, status=200):
    # discord.py는 Content-Type이 정확히 application/json일 때만 해석한다
    return web.Response(body=json.dumps(data).encode(), status=status, headers={"Content-Type": "application/json"})


class FakeDiscord:
    def __init__(self):
        self.commands, self.replies, self.log = {}, {}, []
        self.ws, self.seq, self.next_id = None, 0, 9000
        self.ready = asyncio.Event()
        self.fail_token = False

    async def start(self):
        app = web.Application()
        app.router.add_get("/gw/", self.gateway)
        app.router.add_get("/gw", self.gateway)
        app.router.add_route("*", "/api/{path:.*}", self.rest)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", 0)
        await site.start()
        self.port = site._server.sockets[0].getsockname()[1]
        discord.http.Route.BASE = f"http://127.0.0.1:{self.port}/api"
        discord.gateway.DiscordWebSocket.DEFAULT_GATEWAY = discord.gateway.yarl.URL(f"ws://127.0.0.1:{self.port}/gw/")

    async def stop(self):
        await self.runner.cleanup()

    async def rest(self, req):
        path, method = req.match_info["path"], req.method
        body = None
        if req.can_read_body:
            if req.content_type.startswith("multipart"):
                async for part in await req.multipart():
                    if part.name == "payload_json":
                        body = json.loads(await part.text())
            else:
                body = await req.json()
        self.log.append((time.monotonic(), method, path, body))
        if self.fail_token:
            return js({"message": "401: Unauthorized", "code": 0}, status=401)
        if path == "users/@me":
            return js(user(APP, "loot-bot", True) | {"verified": True, "mfa_enabled": True, "flags": 0})
        if path == "oauth2/applications/@me":
            return js({"id": APP, "name": "loot-bot", "icon": None, "description": "", "bot_public": False,
                                      "bot_require_code_grant": False, "verify_key": "", "owner": user(1), "team": None, "summary": ""})
        if path.startswith("gateway"):
            return js({"url": f"ws://127.0.0.1:{self.port}/gw/", "shards": 1, "session_start_limit":
                                      {"total": 1000, "remaining": 999, "reset_after": 0, "max_concurrency": 1}})
        if method == "PUT" and path.endswith("/commands"):
            self.commands[path] = body
            return js([c | {"id": str(500 + i), "application_id": APP, "version": "1",
                                           "default_member_permissions": c.get("default_member_permissions")}
                                      for i, c in enumerate(body)])
        parts = path.split("/")
        if parts[0] == "interactions":
            if parts[1] in self.replies and self.replies[parts[1]]["ack"]:
                return js({"message": "Interaction has already been acknowledged.", "code": 40060}, status=400)
            self.check(body.get("data") or {})
            slot = self.replies.setdefault(parts[1], {"ack": None, "after": []})
            slot["ack"], slot["at"] = body, time.monotonic()
            msg = self.message(body.get("data") or {}) if body["type"] in (4, 5, 7) else None
            slot["message"] = msg
            return js({"interaction": {"id": parts[1], "type": 3, "response_message_id": msg and msg["id"]},
                                      "resource": {"type": body["type"], **({"message": msg} if msg else {})}})
        if parts[0] == "webhooks":
            self.check(body)
            slot = next(s for k, s in self.replies.items() if parts[2] == f"tok{k}")
            slot["after"].append((method, body))
            slot["sent"] = self.message(body)
            return js(slot["sent"])
        return js({"message": f"unknown {method} {path}", "code": 0}, status=404)

    @staticmethod
    def check(data):
        """Components V2 메시지의 규칙을 실제 Discord처럼 확인한다."""
        if data.get("components") and any(c["type"] != 1 and c["type"] != 18 for c in data["components"]):
            assert data.get("flags", 0) & (1 << 15), "V2 플래그 없음"
            assert not data.get("content") and not data.get("embeds"), "V2 메시지에 content나 embeds를 함께 보냄"

    def message(self, data):
        self.next_id += 1
        return {"id": str(self.next_id), "channel_id": CHANNEL, "author": user(APP, "loot-bot", True), "content": data.get("content") or "",
                "timestamp": "2026-12-22T00:00:00+00:00", "edited_timestamp": None, "tts": False, "mention_everyone": False,
                "mentions": [], "mention_roles": [], "attachments": [], "embeds": [], "pinned": False, "type": 0,
                "flags": data.get("flags") or 0, "components": data.get("components") or [], "webhook_id": APP}

    async def gateway(self, req):
        ws = web.WebSocketResponse(max_msg_size=0)
        await ws.prepare(req)
        self.ws = ws
        await ws.send_json({"op": 10, "d": {"heartbeat_interval": 40000}, "s": None, "t": None})
        async for m in ws:
            if m.type is not WSMsgType.TEXT:
                break
            d = json.loads(m.data)
            if d["op"] == 1:
                await ws.send_json({"op": 11, "d": None, "s": None, "t": None})
            elif d["op"] == 2:
                self.intents = d["d"]["intents"]
                await self.emit("READY", {"v": 10, "user": user(APP, "loot-bot", True), "guilds": [{"id": GUILD, "unavailable": True}],
                                          "session_id": "s", "resume_gateway_url": f"ws://127.0.0.1:{self.port}/gw/",
                                          "application": {"id": APP, "flags": 0}, "private_channels": []})
                await self.emit("GUILD_CREATE", self.guild(GUILD))
                self.ready.set()
        return ws

    @staticmethod
    def guild(gid):
        return {"id": gid, "name": "시험 길드", "icon": None, "owner_id": "1", "roles": [{"id": gid, "name": "@everyone", "color": 0,
                "colors": {"primary_color": 0, "secondary_color": None, "tertiary_color": None},
                "hoist": False, "position": 0, "permissions": "0", "managed": False, "mentionable": False, "flags": 0}],
                "emojis": [], "stickers": [], "features": [], "channels": [{"id": CHANNEL, "type": 0, "name": "드롭안내", "position": 0,
                "permission_overwrites": [], "nsfw": False, "parent_id": None, "topic": None, "last_message_id": None, "rate_limit_per_user": 0}],
                "threads": [], "members": [], "presences": [], "voice_states": [], "stage_instances": [], "guild_scheduled_events": [],
                "soundboard_sounds": [], "verification_level": 0, "default_message_notifications": 0, "explicit_content_filter": 0, "mfa_level": 0,
                "premium_tier": 0, "nsfw_level": 0, "system_channel_flags": 0, "afk_timeout": 300, "afk_channel_id": None, "member_count": 5,
                "preferred_locale": "ko", "large": False, "unavailable": False, "joined_at": "2026-12-22T00:00:00+00:00",
                "application_id": None, "system_channel_id": None, "rules_channel_id": None, "public_updates_channel_id": None,
                "vanity_url_code": None, "description": None, "banner": None, "premium_subscription_count": 0, "premium_progress_bar_enabled": False}

    async def emit(self, name, data):
        self.seq += 1
        await self.ws.send_json({"op": 0, "t": name, "s": self.seq, "d": data})

    async def interact(self, kind, data, uid=42, message=None, wait=3.0):
        """상호작용을 보내고 응답을 기다린다. Discord처럼 3초 안에 응답이 없으면 실패다."""
        self.next_id += 1
        iid = str(self.next_id)
        self.replies[iid] = {"ack": None, "after": []}
        sent = time.monotonic()
        await self.emit("INTERACTION_CREATE", {
            "id": iid, "application_id": APP, "type": kind, "token": f"tok{iid}", "version": 1, "data": data, "guild_id": GUILD,
            "channel_id": CHANNEL, "channel": {"id": CHANNEL, "type": 0, "name": "드롭안내", "permissions": "0"},
            "member": {"user": user(uid), "roles": [], "joined_at": "2026-12-22T00:00:00+00:00", "deaf": False, "mute": False,
                       "permissions": "8", "flags": 0, "nick": None, "avatar": None},
            "app_permissions": "3072", "locale": "ko", "guild_locale": "ko", "entitlements": [], "attachment_size_limit": 10485760,
            "authorizing_integration_owners": {"0": GUILD}, "context": 0, **({"message": message} if message else {})})
        slot = self.replies[iid]
        while slot["ack"] is None and time.monotonic() - sent < wait:
            await asyncio.sleep(.01)
        if slot["ack"] is None:
            raise TimeoutError("3초 안에 응답 없음: 사용자는 '상호작용 실패'를 본다")
        slot["ms"] = (slot["at"] - sent) * 1000
        return slot

    async def settle(self, slot, n=1, wait=5.0):
        end = time.monotonic() + wait
        while len(slot["after"]) < n and time.monotonic() < end:
            await asyncio.sleep(.01)
        assert len(slot["after"]) >= n, "후속 메시지가 오지 않음"
        return slot["after"][-1][1]


def controls(node):
    """화면 안의 버튼과 메뉴."""
    for c in node if isinstance(node, list) else [node]:
        if c.get("custom_id"):
            yield c
        yield from controls(c.get("components") or [])
        if c.get("accessory"):
            yield from controls(c["accessory"])
        if c.get("component"):
            yield from controls(c["component"])


def pick(components, label):
    return next(c for c in controls(components) if label in ((c.get("label") or "") + (c.get("placeholder") or "")))
