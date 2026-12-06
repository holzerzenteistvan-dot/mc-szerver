from __future__ import annotations

import re
import unicodedata
from typing import Any
from urllib.parse import urlparse


FIELD_PATTERNS: dict[str, tuple[str, ...]] = {
    "server_address": (
        r"(?:szerver\s+)?ip(?:\s*[-–]?\s*c[ií]me)?",
        r"szerver\s+c[ií]me",
        r"csatlakoz[aá]si\s+c[ií]m",
        r"server\s+address",
        r"server\s+ip",
        r"hostname",
    ),
    "minecraft_version": (
        r"(?:t[aá]mogatott\s+)?(?:minecraft\s+)?verzi[oó](?:k|sz[aá]m)?",
        r"supported\s+versions?",
        r"minecraft\s+versions?",
    ),
    "server_status": (
        r"(?:minecraft\s+)?szerver\s+[aá]llapota?",
        r"(?:szerver\s+)?st[aá]tusz",
        r"server\s+status",
        r"[aá]llapot",
    ),
    "minecraft_players": (
        r"minecraft\s+j[aá]t[eé]kosok?(?:\s+sz[aá]ma)?",
        r"j[aá]t[eé]kosok?(?:\s*(?:sz[aá]ma|count))?",
        r"j[aá]t[eé]kos\s*sz[aá]m",
        r"online\s+j[aá]t[eé]kosok?",
        r"max(?:imum)?\s+players?",
        r"players?(?:\s+online)?",
        r"player\s+count",
    ),
    "game_mode": (
        r"j[aá]t[eé]km[oó]d(?:ok)?",
        r"game\s+modes?",
    ),
    "platform": (
        r"platform(?:ok)?",
        r"kiad[aá]s",
        r"edition",
    ),
    "website_url": (
        r"weboldal",
        r"honlap",
        r"website",
        r"web\s*site",
    ),
}

METADATA_LABEL_RE = re.compile(
    r"t[aá]mogatott\s+verzi[oó]|szerver\s+ip|ip[-\s]?c[ií]me|"
    r"szerver\s+[aá]llapota?|j[aá]t[eé]kosok?(?:\s+sz[aá]ma)?|"
    r"j[aá]t[eé]km[oó]d|supported\s+version|server\s+status|players?\s+online",
    re.IGNORECASE,
)

VERSION_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:\d{1,2}\.\d{1,2}(?:\.\d{1,2})?\s*[-–]\s*\d{1,2}\.\d{1,2}(?:\.\d{1,2})?(?:\.x)?|"
    r"\d{1,2}\.\d{1,2}(?:\.\d{1,2})?(?:\.x|\+)?)(?![A-Za-z0-9])",
    re.IGNORECASE,
)

PLAYER_COUNT_RE = re.compile(
    r"\b\d{1,6}(?:\s*[-–]\s*\d{1,6})?\s*(?:/|\\|of|b[oő]l)\s*\d{1,6}\b",
    re.IGNORECASE,
)

HOST_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}(?::\d{1,5})?|"
    r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?",
    re.IGNORECASE,
)


def normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _clean_value(value: str) -> str:
    value = re.sub(r"<a?:[A-Za-z0-9_]+:\d+>", " ", value)
    value = re.sub(r"<@!?\d+>|<@&\d+>|<#\d+>|<t:\d+(?::[tTdDfFR])?>", " ", value)
    value = re.sub(r"[`*_~|]", "", value)
    value = re.sub(r"\s+", " ", value).strip(" \t\r\n:-–—•|·")
    return value[:240]


def _label_value(text: str, aliases: tuple[str, ...]) -> str | None:
    for alias in aliases:
        # Discord embeds often use **LABEL** `value` on a single visual line.
        patterns = (
            rf"(?:\*\*)?{alias}(?:\*\*)?\s*(?:[:：]\s*)?`([^`\n]{{1,240}})`",
            rf"(?:\*\*)?{alias}(?:\*\*)?\s*[:：]\s*([^\n<>]{{1,240}})",
            rf"(?:\*\*)?{alias}(?:\*\*)?\s*\n\s*([^\n<>]{{1,240}})",
        )
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                value = _clean_value(match.group(1))
                if value:
                    return value
    return None


def _valid_address(value: str | None) -> str | None:
    if not value:
        return None
    normalized = normalize_text(value)
    if any(token in normalized for token in ("hamarosan", "meg nincs", "jelenleg nincs", "nincs megadva", "nincs")):
        return None
    matches = HOST_RE.findall(value)
    if matches:
        # Keep at most two explicit alternatives; don't render arbitrary markdown or invite URLs.
        return " vagy ".join(dict.fromkeys(matches[:2]))[:160]
    return None


def _valid_version(value: str | None) -> str | None:
    if not value:
        return None
    normalized = normalize_text(value)
    if normalized in {"hamarosan", "barmi", "barmilyen", "barmilyen verzio", "minden", "minden verzio", "osszes"}:
        return "Bármely verzió" if normalized != "hamarosan" else "Hamarosan"
    matches = VERSION_RE.findall(value)
    if matches:
        cleaned = re.sub(r"\s*[-–]\s*", "–", matches[0])
        return cleaned[:80]
    return None


def _valid_player_count(value: str | None) -> str | None:
    if not value:
        return None
    match = PLAYER_COUNT_RE.search(value)
    if match:
        return re.sub(r"\s*[-–]\s*", "–", re.sub(r"\s*[/\\]\s*", " / ", match.group(0))).strip()
    # A single value is accepted only because it appeared beside a player-count label.
    if re.fullmatch(r"\d{1,6}", value.strip()):
        return value.strip()
    return None


def _valid_status(value: str | None) -> str | None:
    if not value:
        return None
    value = _clean_value(value)
    if not value:
        return None
    normalized = normalize_text(value)
    if any(token in normalized for token in ("karbantart", "maintenance")):
        base = "Karbantartás"
    elif any(token in normalized for token in ("hamarosan", "soon", "nyitas", "opening")):
        base = "Hamarosan"
    elif any(token in normalized for token in ("offline", "zarva", "closed", "nem elerheto")):
        base = "Offline"
    elif any(token in normalized for token in ("online", "nyitva", "elerheto", "mukodik")):
        base = "Online"
    elif any(token in normalized for token in ("fejlesztes", "development", "keszites")):
        base = "Fejlesztés alatt"
    else:
        return value[:100]
    # Preserve useful opening/maintenance notes without copying the entire advertisement.
    detail = re.search(r"(?:nyit[aá]s|opening)\s*[:\-]?\s*(.{1,55})$", value, re.IGNORECASE)
    if detail:
        suffix = _clean_value(detail.group(1))
        if suffix:
            return f"{base} · Nyitás: {suffix}"[:120]
    return base


def extract_server_fields(text: str) -> dict[str, str | None]:
    """Extract explicit Minecraft server facts from a Discord advertisement."""
    result: dict[str, str | None] = {key: None for key in FIELD_PATTERNS}
    for key, aliases in FIELD_PATTERNS.items():
        result[key] = _label_value(text, aliases)

    result["server_address"] = _valid_address(result["server_address"])
    result["minecraft_version"] = _valid_version(result["minecraft_version"])
    result["minecraft_players"] = _valid_player_count(result["minecraft_players"])
    result["server_status"] = _valid_status(result["server_status"])

    platform_text = " ".join(filter(None, (result.get("platform"), result.get("server_address"), text)))
    platform_normalized = normalize_text(platform_text)
    if "bedrock" in platform_normalized:
        result["platform"] = "Bedrock"
    elif re.search(r"\bjava\b", platform_normalized):
        result["platform"] = "Java"
    else:
        result["platform"] = _clean_value(result.get("platform") or "") or None

    website = result.get("website_url")
    if website:
        url_match = re.search(r"https?://[^\s<>`]+", website, re.IGNORECASE)
        result["website_url"] = url_match.group(0).rstrip(".,)") if url_match else None
        if result["website_url"]:
            parsed = urlparse(result["website_url"])
            if parsed.scheme != "https" or not parsed.netloc:
                result["website_url"] = None

    result["game_mode"] = _clean_value(result.get("game_mode") or "") or None
    return result


def is_metadata_dump(value: str | None) -> bool:
    if not value:
        return False
    matches = list(METADATA_LABEL_RE.finditer(value))
    if len(matches) >= 2:
        return True
    normalized = normalize_text(value)
    return len(matches) >= 1 and len(normalized.split()) <= 8


def clean_human_description(value: str | None) -> str:
    if not value:
        return ""
    cleaned = _clean_value(value)
    if is_metadata_dump(cleaned):
        return ""
    # Never present a long raw Discord embed dump as the marketing description.
    if len(cleaned) > 320 and len(METADATA_LABEL_RE.findall(cleaned)) >= 2:
        return ""
    return cleaned[:320]
