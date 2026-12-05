from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Mapping

import discord
from discord.ext import commands

from core import db
from core.config import settings
from core.db import initialize_database
from core.logging_config import configure_logging
from bot.bridge import RenderBridge

configure_logging()
logger = logging.getLogger(__name__)


class PartnerBot(commands.Bot):
    bridge: RenderBridge | None = None
    bridge_task: asyncio.Task | None = None

    async def setup_hook(self) -> None:
        await self.load_extension("bot.cogs.partners")
        self.bridge = RenderBridge(self)
        self.bridge_task = asyncio.create_task(self.bridge.run(), name="render-web-bridge")
        try:
            if settings.guild_id:
                guild = discord.Object(id=settings.guild_id)
                self.tree.copy_global_to(guild=guild)
                await self.tree.sync(guild=guild)
            else:
                await self.tree.sync()
        except discord.Forbidden:
            # Missing Access during slash-command registration must not stop
            # message history scanning or the public website process.
            logger.exception(
                "A slash parancsok szinkronizálása nem sikerült (403 Missing Access). "
                "Ellenőrizd a szerverazonosítót és az alkalmazás meghívását; a bot folytatja az indulást.",
                extra={"event": "slash_sync_forbidden"},
            )
        except discord.HTTPException:
            logger.exception(
                "A slash parancsok szinkronizálása átmenetileg nem sikerült; a bot folytatja az indulást.",
                extra={"event": "slash_sync_failed"},
            )

    async def on_ready(self) -> None:
        logger.info("Discord bot csatlakozott", extra={"event": "discord_ready"})
        await asyncio.to_thread(db.set_setting, "bot_last_heartbeat", db.utc_now())
        if settings.guild_id:
            guild = self.get_guild(settings.guild_id)
            if guild:
                await asyncio.to_thread(db.set_setting, "community_name", guild.name)
        cog = self.get_cog("PartnerCog")
        if cog:
            cog.schedule_startup_backfill()

    async def on_disconnect(self) -> None:
        logger.warning("A Discord-kapcsolat megszakadt; automatikus újracsatlakozás várható.")

    async def close(self) -> None:
        if self.bridge_task is not None:
            self.bridge_task.cancel()
            try:
                await self.bridge_task
            except asyncio.CancelledError:
                pass
            self.bridge_task = None
        if self.bridge is not None:
            await self.bridge.close()
            self.bridge = None
        await super().close()


# A Discord az aktuális API-válaszban közli, hogy mikor szabad újrapróbálkozni.
# Ha egy Cloudflare/global tiltásnál nincs használható időérték, ritka, fokozatos
# próbálkozásra váltunk, nem terheljük tovább a Discord API-t.
_RATE_LIMIT_FALLBACK_SECONDS = (300, 600, 900, 1800, 3600)


def _retry_after_seconds(error: discord.HTTPException) -> float | None:
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None)
    if isinstance(headers, Mapping):
        for header_name in ("Retry-After", "X-RateLimit-Reset-After"):
            raw_value = headers.get(header_name)
            if raw_value is not None:
                try:
                    value = float(raw_value)
                except (TypeError, ValueError):
                    continue
                if value > 0:
                    return value

    # A discord.py HTTPException a válasz törzsét szövegként teszi elérhetővé.
    raw_body = getattr(error, "text", "")
    if raw_body:
        try:
            payload = json.loads(raw_body)
        except (TypeError, ValueError):
            payload = None
        if isinstance(payload, dict):
            try:
                value = float(payload.get("retry_after", 0))
            except (TypeError, ValueError):
                value = 0
            if value > 0:
                return value
    return None


def _fallback_backoff(attempt: int) -> float:
    index = min(max(attempt, 0), len(_RATE_LIMIT_FALLBACK_SECONDS) - 1)
    return float(_RATE_LIMIT_FALLBACK_SECONDS[index])


def _make_bot() -> PartnerBot:
    intents = discord.Intents.none()
    intents.guilds = True
    intents.messages = True
    intents.message_content = True
    return PartnerBot(command_prefix="!", intents=intents, help_command=None)


async def main() -> int:
    if not settings.discord_token:
        logger.error("Hiányzik a DISCORD_TOKEN. A weboldal ettől függetlenül elindul.")
        return 78
    if not settings.partner_channel_ids:
        logger.warning("A PARTNER_CHANNEL_IDS üres; a bot nem figyel partnercsatornákat.")
    initialize_database()

    rate_limit_attempt = 0
    connection_attempt = 0

    while True:
        bot = _make_bot()
        wait_seconds: float | None = None
        try:
            logger.info("Discord bot csatlakozásának indítása", extra={"event": "discord_login_start"})
            await bot.start(settings.discord_token)
            # Ritka eset: a start() normálisan visszatér. Ne induljon újra azonnal.
            connection_attempt += 1
            wait_seconds = min(300.0, 30.0 * (2 ** min(connection_attempt - 1, 3)))
            logger.warning(
                "A Discord bot kapcsolata lezárult; újrapróbálkozás %.0f másodperc múlva.",
                wait_seconds,
            )
        except discord.LoginFailure:
            logger.critical(
                "A Discord nem fogadta el a DISCORD_TOKEN értékét. Ellenőrizd a Render Environment beállítását; "
                "a bot nem fogja ismételten próbálgatni a hibás tokent."
            )
            return 78
        except discord.HTTPException as error:
            if error.status == 429:
                retry_after = _retry_after_seconds(error)
                wait_seconds = max(60.0, retry_after) if retry_after is not None else _fallback_backoff(rate_limit_attempt)
                rate_limit_attempt += 1
                logger.warning(
                    "A Discord API 429-es korlátozást adott. A bot %.0f másodpercig vár, majd újrapróbálkozik. "
                    "A weboldal közben tovább működik.",
                    wait_seconds,
                    extra={"event": "discord_rate_limited", "retry_after_seconds": wait_seconds},
                )
            elif error.status >= 500:
                wait_seconds = min(900.0, 30.0 * (2 ** min(connection_attempt, 5)))
                connection_attempt += 1
                logger.warning(
                    "A Discord átmeneti szerverhibát adott (HTTP %s); újrapróbálkozás %.0f másodperc múlva.",
                    error.status,
                    wait_seconds,
                )
            elif error.status in {401, 403}:
                logger.critical(
                    "A Discord bejelentkezést vagy hozzáférést megtagadta (HTTP %s). "
                    "Ellenőrizd a bot tokent, az alkalmazást és a jogosultságokat.",
                    error.status,
                )
                return 78
            else:
                raise
        except (OSError, asyncio.TimeoutError) as error:
            wait_seconds = min(900.0, 30.0 * (2 ** min(connection_attempt, 5)))
            connection_attempt += 1
            logger.warning(
                "Hálózati hiba a Discord-kapcsolatban (%s); újrapróbálkozás %.0f másodperc múlva.",
                type(error).__name__,
                wait_seconds,
            )
        finally:
            if not bot.is_closed():
                await bot.close()

        if wait_seconds is not None:
            await asyncio.sleep(wait_seconds)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
