from __future__ import annotations

import asyncio
import logging
import re
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

# Accept full URLs and bare invite domains pasted in Discord messages.
INVITE_PATTERN = re.compile(
    r"(?<![A-Za-z0-9._-])(?:https?://)?(?:www\.)?(?:discord\.gg/|discord(?:app)?\.com/invite/)([A-Za-z0-9-]+)",
    re.IGNORECASE,
)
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
    def __init__(self) -> None:
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(12.0, connect=4.0),
            headers={"User-Agent": "DiscordPartnerDirectory/1.1"},
        )
        self.cache: dict[str, dict[str, Any]] = {}
        self.lock = asyncio.Lock()

    async def resolve(self, code: str) -> dict[str, Any]:
        cached = self.cache.get(code)
        if cached is not None:
            return dict(cached)

        async with self.lock:
            cached = self.cache.get(code)
            if cached is not None:
                return dict(cached)
            url = f"https://discord.com/api/v10/invites/{code}?with_counts=true"
            for attempt in range(3):
                try:
                    response = await self.client.get(url)
                    if response.status_code == 404:
                        result = {"valid": False, "code": code, "member_count": None, "online_count": None}
                        self.cache[code] = result
                        return dict(result)
                    if response.status_code == 429 or response.status_code >= 500:
                        if attempt == 2:
                            response.raise_for_status()
                        retry_after = response.headers.get("Retry-After", "")
                        try:
                            delay = float(retry_after)
                        except ValueError:
                            delay = 2 ** (attempt + 1)
                        await asyncio.sleep(min(max(delay, 1.0), 8.0))
                        continue
                    response.raise_for_status()
                    payload = response.json()
                    guild = payload.get("guild") or {}
                    guild_id = str(guild.get("id") or "") or None
                    icon = guild.get("icon")
                    icon_url = None
                    if guild_id and icon:
                        icon_url = f"https://cdn.discordapp.com/icons/{guild_id}/{icon}.png?size=128"
                    result = {
                        "valid": bool(guild_id),
                        "code": code,
                        "guild_id": guild_id,
                        "name": str(guild.get("name") or "") or None,
                        "icon_url": icon_url,
                        "member_count": payload.get("approximate_member_count"),
                        "online_count": payload.get("approximate_presence_count"),
                    }
                    self.cache[code] = result
                    return dict(result)
                except (httpx.TimeoutException, httpx.TransportError):
                    if attempt == 2:
                        raise
                    await asyncio.sleep(2 ** attempt)
            return {"valid": None, "code": code, "member_count": None, "online_count": None}

    async def close(self) -> None:
        await self.client.aclose()
