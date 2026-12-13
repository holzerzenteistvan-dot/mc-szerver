from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

import httpx

from core import db
from core.config import settings

logger = logging.getLogger(__name__)


class RenderBridge:
    """Authenticated outbound connection from the home bot to the Render API."""

    def __init__(self, bot: Any) -> None:
        self.bot = bot
        self.enabled = bool(settings.bot_bridge_url and settings.bot_bridge_token)
        self.instance_id = str(uuid.uuid4())
        self.client: httpx.AsyncClient | None = None
        self._wake = asyncio.Event()
        if self.enabled:
            self.client = httpx.AsyncClient(
                base_url=settings.bot_bridge_url,
                headers={"X-Bridge-Token": settings.bot_bridge_token},
                timeout=httpx.Timeout(20.0, connect=10.0),
                follow_redirects=False,
            )

    def request_push(self) -> None:
        """Send the next snapshot now instead of waiting for the regular cycle."""
        self._wake.set()

    async def _wait_for_next_cycle(self, delay: float) -> None:
        try:
            await asyncio.wait_for(self._wake.wait(), timeout=delay)
        except asyncio.TimeoutError:
            return
        self._wake.clear()
        # Short gap so a burst of posts becomes one snapshot, not one per post.
        await asyncio.sleep(2)

    async def close(self) -> None:
        if self.client is not None:
            await self.client.aclose()
            self.client = None

    def _build_snapshot(self) -> dict[str, Any]:
        sync = db.get_sync_status()
        categories = db.get_categories()
        partners = db.list_partners(include_all=True, sort="newest")
        pending_ai = db.get_pending_ai_details(limit=100)
        failed = db.get_failed_messages(limit=100)
        guild = self.bot.get_guild(settings.guild_id) if settings.guild_id else None
        if guild is None and getattr(self.bot, "guilds", None):
            guild = self.bot.guilds[0]
        user = getattr(self.bot, "user", None)
        bot_info = {
            "instance_id": self.instance_id,
            "discord_connected": bool(self.bot.is_ready() and user is not None),
            "user": str(user) if user is not None else "",
            "user_id": str(user.id) if user is not None else "",
            "guild_name": str(guild.name) if guild is not None else "",
            "guild_count": len(getattr(self.bot, "guilds", []) or []),
        }
        return {
            "bot": bot_info,
            "sync": sync,
            "snapshot": {"categories": categories, "partners": partners},
            "pending_ai": pending_ai,
            "failed": failed,
        }

    async def _publish_heartbeat(self) -> None:
        assert self.client is not None
        payload = await asyncio.to_thread(self._build_snapshot)
        response = await self.client.post("/api/bridge/heartbeat", json=payload)
        response.raise_for_status()
        result = response.json()
        received = result.get("received") or {}
        logger.debug(
            "A Render-híd szinkronizálta a bot állapotát és partneradatait.",
            extra={
                "event": "render_bridge_heartbeat",
                "partners": received.get("partners", 0),
                "categories": received.get("categories", 0),
                "pending_commands": result.get("pending_commands", 0),
            },
        )

    async def _handle_command(self, command: dict[str, Any]) -> dict[str, Any]:
        name = str(command.get("command") or "")
        payload = command.get("payload") if isinstance(command.get("payload"), dict) else {}
        cog = self.bot.get_cog("PartnerCog")

        if name == "resync":
            requested = await asyncio.to_thread(db.request_resync)
            return {"ok": True, "accepted": True, "requested_at": requested}

        if name == "refresh_invites":
            if cog is None:
                raise RuntimeError("A partnerfeldolgozó még nem áll készen.")
            asyncio.create_task(cog.processor.refresh_invites())
            return {"ok": True, "accepted": True}

        if name == "partner_update":
            values = payload.get("values") if isinstance(payload.get("values"), dict) else {}
            allowed = {
                "name", "description", "tags", "category", "categories", "status",
                "minecraft_version", "minecraft_players", "server_status", "server_address", "platform", "website_url",
            }
            values = {key: value for key, value in values.items() if key in allowed}
            local_id = await asyncio.to_thread(
                db.find_local_bridge_partner_id,
                str(payload.get("source_partner_id") or "") or None,
                str(payload.get("discord_guild_id") or "") or None,
                str(payload.get("invite_code") or "") or None,
            )
            if local_id is None:
                raise RuntimeError("A módosítandó partner még nem található a bot helyi adatbázisában.")
            updated = await asyncio.to_thread(db.update_partner, local_id, values)
            if not updated:
                raise RuntimeError("A partner módosítása nem sikerült.")
            return {"ok": True, "local_partner_id": local_id}

        if name == "category_create":
            try:
                await asyncio.to_thread(db.create_category, payload)
            except Exception:
                # Idempotens újraküldésnél egy már létező kategória nem hiba.
                existing = await asyncio.to_thread(db.get_category_keys)
                if str(payload.get("key") or "") not in existing:
                    raise
                await asyncio.to_thread(
                    db.update_category,
                    str(payload.get("key") or ""),
                    {key: value for key, value in payload.items() if key in {"name", "emoji", "color", "sort_order"}},
                )
            return {"ok": True}

        if name == "category_update":
            key = str(payload.get("key") or "")
            values = payload.get("values") if isinstance(payload.get("values"), dict) else {}
            if not await asyncio.to_thread(db.update_category, key, values):
                raise RuntimeError("A kategória nem található a bot adatbázisában.")
            return {"ok": True}

        if name == "category_delete":
            key = str(payload.get("key") or "")
            if not await asyncio.to_thread(db.delete_category, key):
                raise RuntimeError("A kategória törlése nem sikerült; lehet, hogy még partner tartozik hozzá.")
            return {"ok": True}

        raise RuntimeError(f"Ismeretlen Render-feladat: {name}")

    async def _poll_commands(self) -> None:
        assert self.client is not None
        response = await self.client.get("/api/bridge/commands", params={"limit": 20})
        response.raise_for_status()
        payload = response.json()
        commands = payload.get("commands", []) if isinstance(payload, dict) else []
        for command in commands:
            command_id = int(command.get("id") or 0)
            if command_id <= 0:
                continue
            try:
                done_key = f"bridge_command_done_{command_id}"
                already_done = await asyncio.to_thread(db.get_setting, done_key, "")
                if already_done == "1":
                    result = {"ok": True, "duplicate_delivery": True}
                else:
                    result = await self._handle_command(command)
                    await asyncio.to_thread(db.set_setting, done_key, "1")
                ack = await self.client.post(
                    f"/api/bridge/commands/{command_id}/ack",
                    json={"ok": True, "result": result},
                )
                ack.raise_for_status()
                logger.info(
                    "Render-feladat végrehajtva.",
                    extra={"event": "render_bridge_command_done", "command_id": command_id, "command": command.get("command")},
                )
            except Exception as exc:
                logger.exception(
                    "Render-feladat végrehajtása sikertelen; a feladat a várólistán marad.",
                    extra={"event": "render_bridge_command_failed", "command_id": command_id, "command": command.get("command")},
                )
                try:
                    ack = await self.client.post(
                        f"/api/bridge/commands/{command_id}/ack",
                        json={"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:300]}"},
                    )
                    ack.raise_for_status()
                except httpx.HTTPError:
                    logger.warning("A Render-feladat hibajelzése sem érkezett meg.", extra={"event": "render_bridge_ack_failed", "command_id": command_id})

    async def run(self) -> None:
        if not self.enabled or self.client is None:
            logger.warning(
                "A Render-híd nincs beállítva. Add meg a BOT_BRIDGE_URL és BOT_BRIDGE_TOKEN változókat a bot .env fájljában.",
                extra={"event": "render_bridge_disabled"},
            )
            return

        logger.info(
            "A Render-híd elindult; a bot a web API-hoz kifelé csatlakozik.",
            extra={"event": "render_bridge_started", "url": settings.bot_bridge_url, "interval": settings.bot_bridge_interval},
        )
        base_interval = max(10, int(settings.bot_bridge_interval))
        failure_count = 0
        while not self.bot.is_closed():
            delay = base_interval
            try:
                # Előbb átvesszük a webes adminfeladatokat, utána küldjük az aktuális állapotot.
                await self._poll_commands()
                await self._publish_heartbeat()
                if failure_count:
                    logger.info(
                        "A Render-híd kapcsolata helyreállt.",
                        extra={"event": "render_bridge_recovered", "previous_failures": failure_count},
                    )
                failure_count = 0
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code if exc.response is not None else 0
                failure_count += 1
                retry_after = None
                if exc.response is not None:
                    try:
                        retry_after = float(exc.response.headers.get("Retry-After", ""))
                    except (TypeError, ValueError):
                        retry_after = None
                exponential = min(base_interval * (2 ** min(failure_count - 1, 5)), 300)
                delay = min(max(retry_after or exponential, base_interval), 3600)
                if status_code in {401, 403}:
                    delay = max(delay, 300)
                    logger.error(
                        "A Render-híd hitelesítése sikertelen. Ellenőrizd, hogy a BOT_BRIDGE_TOKEN ugyanaz-e a Renderen és a helyi gépen.",
                        extra={"event": "render_bridge_auth_failed", "status": status_code, "retry_in_seconds": delay},
                    )
                else:
                    logger.warning(
                        "A Render-híd HTTP-hibát adott; fokozatos várakozás után próbálkozunk újra.",
                        extra={"event": "render_bridge_http_error", "status": status_code, "retry_in_seconds": delay, "failure_count": failure_count},
                    )
            except (httpx.HTTPError, OSError, ValueError):
                failure_count += 1
                delay = min(base_interval * (2 ** min(failure_count - 1, 5)), 300)
                logger.exception(
                    "A Render-híd átmenetileg nem érhető el; a bot folytatja a működést.",
                    extra={"event": "render_bridge_connection_error", "retry_in_seconds": delay, "failure_count": failure_count},
                )
            except Exception:
                failure_count += 1
                delay = min(base_interval * (2 ** min(failure_count - 1, 5)), 300)
                logger.exception(
                    "Váratlan hiba történt a Render-híd ciklusában; fokozatos várakozás után próbálkozunk újra.",
                    extra={"event": "render_bridge_unexpected_error", "retry_in_seconds": delay, "failure_count": failure_count},
                )
            await self._wait_for_next_cycle(delay)
