from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


def _parse_ids(value: str | None) -> tuple[int, ...]:
    if not value:
        return ()
    result: list[int] = []
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            parsed = int(item)
            if parsed > 0:
                result.append(parsed)
        except ValueError:
            continue
    return tuple(dict.fromkeys(result))


def _safe_int(value: str | None, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value or default)
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, min(parsed, maximum))


def _safe_float(value: str | None, default: float, minimum: float, maximum: float) -> float:
    try:
        parsed = float(value or default)
    except (TypeError, ValueError):
        parsed = default
    if not (parsed == parsed):  # NaN guard
        parsed = default
    return max(minimum, min(parsed, maximum))


def _parse_channel_category_map(value: str | None) -> dict[int, str]:
    result: dict[int, str] = {}
    if not value:
        return result
    for item in value.split(","):
        item = item.strip()
        if not item or ":" not in item:
            continue
        channel_raw, category_raw = item.split(":", 1)
        try:
            channel_id = int(channel_raw.strip())
        except ValueError:
            continue
        category = category_raw.strip().lower()
        if channel_id > 0 and category:
            result[channel_id] = category
    return result


@dataclass(frozen=True)
class Settings:
    discord_token: str
    guild_id: int | None
    partner_channel_ids: tuple[int, ...]
    partner_channel_category_map: dict[int, str]
    admin_role_ids: tuple[int, ...]
    groq_api_key: str
    groq_model: str
    web_host: str
    web_port: int
    admin_password: str
    database_path: Path
    categories_path: Path
    log_level: str
    bot_bridge_url: str
    bot_bridge_token: str
    bot_bridge_interval: int
    discord_invite_min_interval_seconds: float


def load_settings() -> Settings:
    guild_value = os.getenv("GUILD_ID", "").strip()
    try:
        guild_id = int(guild_value) if guild_value else None
    except ValueError:
        guild_id = None

    try:
        # Renderen a PORT változó érkezik; helyben a WEB_PORT.
        web_port = int(os.getenv("PORT") or os.getenv("WEB_PORT", "8000"))
    except ValueError:
        web_port = 8000

    return Settings(
        discord_token=os.getenv("DISCORD_TOKEN", "").strip(),
        guild_id=guild_id,
        partner_channel_ids=_parse_ids(os.getenv("PARTNER_CHANNEL_IDS")),
        partner_channel_category_map=_parse_channel_category_map(os.getenv("PARTNER_CHANNEL_CATEGORY_MAP")),
        admin_role_ids=_parse_ids(os.getenv("ADMIN_ROLE_IDS")),
        groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
        groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip() or "openai/gpt-oss-20b",
        web_host=os.getenv("WEB_HOST", "0.0.0.0").strip() or "0.0.0.0",
        web_port=max(1, min(web_port, 65535)),
        admin_password=os.getenv("ADMIN_PASSWORD", "").strip(),
        database_path=Path(os.getenv("DATABASE_PATH", "").strip() or PROJECT_ROOT / "data" / "partners.db"),
        categories_path=PROJECT_ROOT / "config" / "categories.json",
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        bot_bridge_url=os.getenv("BOT_BRIDGE_URL", "").strip().rstrip("/"),
        bot_bridge_token=os.getenv("BOT_BRIDGE_TOKEN", "").strip(),
        bot_bridge_interval=_safe_int(os.getenv("BOT_BRIDGE_INTERVAL"), 15, 10, 120),
        discord_invite_min_interval_seconds=_safe_float(os.getenv("DISCORD_INVITE_MIN_INTERVAL_SECONDS"), 1.25, 0.5, 10.0),
    )


settings = load_settings()
