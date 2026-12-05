from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from core.config import settings

logger = logging.getLogger(__name__)

# Accept full URLs and bare invite domains pasted in Discord messages.
INVITE_PATTERN = re.compile(
    r"(?<![A-Za-z0-9._-])(?:https?://)?(?:www\.)?(?:discord\.gg/|discord(?:app)?\.com/invite/)([A-Za-z0-9-]+)",
    re.IGNORECASE,
)
INVITE_CODE_RE = re.compile(r"^[A-Za-z0-9-]{2,100}$")
ALLOWED_INVITE_HOSTS = {
    "discord.gg", "www.discord.gg", "discord.com", "www.discord.com",
    "discordapp.com", "www.discordapp.com",
}


def extract_invite_links(text: str) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    seen: set[str] = set()
    for match in INVITE_PATTERN.finditer(text):
        code = match.group(1).rstrip(".,!?;:)]}>")
        if not code or code in seen:
            continue
        seen.add(code)
        results.append({"code": code, "url": f"https://discord.gg/{code}"})
    return results


def invite_code_from_url(value: str) -> str | None:
    value = value.strip()
    if value.startswith(("discord.gg/", "www.discord.gg/", "discord.com/invite/", "www.discord.com/invite/")):
        value = "https://" + value
    try:
        parsed = urlparse(value)
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or (parsed.hostname or "").lower() not in ALLOWED_INVITE_HOSTS:
        return None
    match = re.match(r"^/(?:invite/)?([A-Za-z0-9-]+)(?:/|$)", parsed.path)
    return match.group(1) if match else None


class InviteResolver:
    """Discord invite metadata resolver with shared pacing, 429 cooldown and bounded TTL cache."""

    SUCCESS_TTL_SECONDS = 15 * 60
    INVALID_TTL_SECONDS = 5 * 60
    MAX_CACHE_ENTRIES = 2000
    MAX_RETRY_AFTER_SECONDS = 60 * 60

    def __init__(self) -> None:
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(12.0, connect=4.0),
            headers={"User-Agent": "DiscordPartnerDirectory/2.0"},
        )
        self.cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self.lock = asyncio.Lock()
        self.min_interval_seconds = float(settings.discord_invite_min_interval_seconds)
        self.next_request_at = 0.0
        self.global_cooldown_until = 0.0

    async def _sleep(self, seconds: float) -> None:
        await asyncio.sleep(max(0.0, seconds))

    async def _wait_for_request_slot(self) -> None:
        loop = asyncio.get_running_loop()
        now = loop.time()
        target = max(self.next_request_at, self.global_cooldown_until)
        delay = target - now
        if delay > 0:
            await self._sleep(delay)
        self.next_request_at = loop.time() + self.min_interval_seconds

    @classmethod
    def _retry_after_seconds(cls, response: httpx.Response) -> float | None:
        raw = response.headers.get("Retry-After") or response.headers.get("X-RateLimit-Reset-After")
        if raw:
            try:
                seconds = float(raw)
                if seconds >= 0:
                    return min(max(seconds, 0.5), cls.MAX_RETRY_AFTER_SECONDS)
            except (TypeError, ValueError):
                try:
                    retry_at = parsedate_to_datetime(raw)
                    if retry_at.tzinfo is None:
                        retry_at = retry_at.replace(tzinfo=timezone.utc)
                    seconds = (retry_at - datetime.now(timezone.utc)).total_seconds()
                    return min(max(seconds, 0.5), cls.MAX_RETRY_AFTER_SECONDS)
                except (TypeError, ValueError, OverflowError):
                    pass

        try:
            payload = response.json()
        except (ValueError, TypeError):
            payload = {}
        if isinstance(payload, dict):
            try:
                seconds = float(payload.get("retry_after"))
                if seconds >= 0:
                    return min(max(seconds, 0.5), cls.MAX_RETRY_AFTER_SECONDS)
            except (TypeError, ValueError):
                pass
        return None

    def _get_cached(self, code: str) -> dict[str, Any] | None:
        cached = self.cache.get(code)
        if cached is None:
            return None
        expires_at, value = cached
        if expires_at <= asyncio.get_running_loop().time():
            self.cache.pop(code, None)
            return None
        return dict(value)

    def _put_cache(self, code: str, value: dict[str, Any], ttl: float) -> None:
        loop = asyncio.get_running_loop()
        now = loop.time()
        if len(self.cache) >= self.MAX_CACHE_ENTRIES:
            expired = [key for key, (expires_at, _) in self.cache.items() if expires_at <= now]
            for key in expired:
                self.cache.pop(key, None)
            while len(self.cache) >= self.MAX_CACHE_ENTRIES:
                oldest = next(iter(self.cache), None)
                if oldest is None:
                    break
                self.cache.pop(oldest, None)
        self.cache[code] = (now + ttl, dict(value))

    async def resolve(self, code: str) -> dict[str, Any]:
        code = str(code or "").strip()
        if not INVITE_CODE_RE.fullmatch(code):
            return {"valid": False, "code": code[:100], "member_count": None, "online_count": None}

        cached = self._get_cached(code)
        if cached is not None:
            return cached

        # A single lock intentionally serializes public invite lookups. A 429
        # therefore pauses every following lookup instead of rate-limiting one code only.
        async with self.lock:
            cached = self._get_cached(code)
            if cached is not None:
                return cached
            url = f"https://discord.com/api/v10/invites/{code}?with_counts=true"
            for attempt in range(3):
                await self._wait_for_request_slot()
                try:
                    response = await self.client.get(url)
                    if response.status_code == 404:
                        result = {"valid": False, "code": code, "member_count": None, "online_count": None}
                        self._put_cache(code, result, self.INVALID_TTL_SECONDS)
                        return dict(result)

                    if response.status_code == 429:
                        retry_after = self._retry_after_seconds(response) or min(2 ** (attempt + 1), 30)
                        loop = asyncio.get_running_loop()
                        self.global_cooldown_until = max(self.global_cooldown_until, loop.time() + retry_after)
                        logger.warning(
                            "A Discord meghívó API 429-es korlátot adott; minden további meghívólekérés várakozik.",
                            extra={"event": "discord_invite_rate_limited", "retry_after_seconds": round(retry_after, 2)},
                        )
                        if attempt == 2:
                            response.raise_for_status()
                        await self._sleep(retry_after)
                        continue

                    if response.status_code >= 500:
                        if attempt == 2:
                            response.raise_for_status()
                        await self._sleep(min(2 ** (attempt + 1), 15))
                        continue

                    response.raise_for_status()
                    payload = response.json()
                    if not isinstance(payload, dict):
                        raise ValueError("A Discord invite API válasza nem objektum.")
                    guild = payload.get("guild") or {}
                    if not isinstance(guild, dict):
                        guild = {}
                    guild_id = str(guild.get("id") or "") or None
                    icon = guild.get("icon")
                    icon_url = None
                    if guild_id and icon and re.fullmatch(r"[A-Za-z0-9_]+", str(icon)):
                        icon_url = f"https://cdn.discordapp.com/icons/{guild_id}/{icon}.png?size=128"
                    result = {
                        "valid": bool(guild_id),
                        "code": code,
                        "guild_id": guild_id,
                        "name": str(guild.get("name") or "")[:120] or None,
                        "icon_url": icon_url,
                        "member_count": _safe_count(payload.get("approximate_member_count")),
                        "online_count": _safe_count(payload.get("approximate_presence_count")),
                    }
                    self._put_cache(code, result, self.SUCCESS_TTL_SECONDS)
                    return dict(result)
                except (httpx.TimeoutException, httpx.TransportError):
                    if attempt == 2:
                        raise
                    await self._sleep(min(2 ** (attempt + 1), 15))
            return {"valid": None, "code": code, "member_count": None, "online_count": None}

    async def close(self) -> None:
        await self.client.aclose()


def _safe_count(value: Any) -> int | None:
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return max(0, min(parsed, 10_000_000))
