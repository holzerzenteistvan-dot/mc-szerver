from __future__ import annotations

import re
import unicodedata


_CUSTOM_EMOJI_RE = re.compile(r"<a?:[A-Za-z0-9_]{1,32}:\d{5,}>?")
_DISCORD_MENTION_RE = re.compile(r"<(?:(?:@!?|@&|#)\d{5,}|t:\d{5,}(?::[tTdDfFR])?)>")
_MARKDOWN_LINK_RE = re.compile(r"\[([^\]\n]{1,120})\]\((?:https?://)?[^)\s]+\)")
_INVITE_RE = re.compile(r"https?://(?:www\.)?(?:discord\.gg/|discord(?:app)?\.com/invite/)[A-Za-z0-9-]+", re.IGNORECASE)
_URL_RE = re.compile(r"<?https?://[^\s>]+>?", re.IGNORECASE)
_MARKDOWN_MARKERS_RE = re.compile(r"(?:\*\*|__|~~|\|\||```?|^\s{0,3}#{1,6}\s*|^\s*>\s*)", re.MULTILINE)
_DECORATIVE_LINE_RE = re.compile(r"^[\s\-_=~·•▪▫┄┅┈┉─━═╌╍╴╶╸╺⛓]+$")
_IP_FIELD_RE = re.compile(
    r"^\s*(?:(?:minecraft\s*)?server\s*)?(?:szerver\s*)?(?:ip|host|port|cím|cim)\s*[:：|].*$",
    re.IGNORECASE,
)
_LINK_FIELD_RE = re.compile(
    r"^\s*(?:discord|meghívó|meghivo|invite|weboldal|website|honlap|csatlakozás|csatlakozas|kapcsolat|join)\s*[:：|].*$",
    re.IGNORECASE,
)
_SPACES_RE = re.compile(r"[ \t\u00a0]+")


def _strip_emoji_characters(value: str) -> str:
    output: list[str] = []
    for char in value:
        code = ord(char)
        if (
            0x1F000 <= code <= 0x1FAFF
            or 0x2600 <= code <= 0x27BF
            or 0x1F1E6 <= code <= 0x1F1FF
            or code in {0xFE0E, 0xFE0F, 0x200D, 0x20E3}
        ):
            continue
        output.append(char)
    return "".join(output)


def clean_discord_text(value: str, *, preserve_invites: bool = True, max_length: int = 9000) -> str:
    """Remove Discord markup and decorative embed noise while preserving readable content."""
    text = str(value or "").replace("\r", "\n")
    saved_invites: list[str] = []

    if preserve_invites:
        def save_invite(match: re.Match[str]) -> str:
            saved_invites.append(match.group(0).strip("<>.,!?;:)]}"))
            return f" INVITE_TOKEN_{len(saved_invites) - 1} "
        text = _INVITE_RE.sub(save_invite, text)

    text = _CUSTOM_EMOJI_RE.sub(" ", text)
    text = _DISCORD_MENTION_RE.sub(" ", text)
    text = re.sub(r"@(?:everyone|here)\b", " ", text, flags=re.IGNORECASE)
    text = _MARKDOWN_LINK_RE.sub(r"\1", text)
    text = re.sub(r"<https?://[^>]+>", " ", text, flags=re.IGNORECASE)
    text = _URL_RE.sub(" ", text)
    text = _MARKDOWN_MARKERS_RE.sub("", text)
    text = re.sub(r"(?m)^\s*[-*+]\s+", "", text)
    text = re.sub(r"(?m)^\s*#{1,6}\s*", "", text)
    text = re.sub(r"(?m)^\s*\|+\s*", "", text)

    lines: list[str] = []
    for raw_line in text.splitlines():
        line = _SPACES_RE.sub(" ", raw_line).strip(" \t|>")
        if not line or _DECORATIVE_LINE_RE.fullmatch(line):
            continue
        if _IP_FIELD_RE.match(line) or _LINK_FIELD_RE.match(line):
            continue
        line = re.sub(r"\s*\|\s*", " · ", line)
        line = re.sub(r"\s{2,}", " ", line).strip()
        if line:
            lines.append(line)

    text = "\n".join(lines)
    if preserve_invites:
        for index, invite in enumerate(saved_invites):
            text = text.replace(f"INVITE_TOKEN_{index}", invite)
    return text[:max_length].strip()


def clean_partner_summary(value: str, *, max_length: int = 180) -> str:
    """Return a short, plain-text server summary suitable for a public partner card."""
    text = clean_discord_text(value, preserve_invites=False, max_length=2000)
    text = _strip_emoji_characters(text)
    text = _INVITE_RE.sub(" ", text)
    text = _URL_RE.sub(" ", text)
    text = re.sub(r"\b(?:discord(?:app)?\.com/invite|discord\.gg)/\S+", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?\b", " ", text)
    text = re.sub(r"\b(?:play\.)?[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+){1,}(?::\d{1,5})?\b", " ", text)
    text = re.sub(r"(?i)\b(?:ip|host|port|szerver cím|szerver cim)\s*[:：]?\s*\S+", " ", text)
    text = re.sub(r"[<>*_`~|]+", "", text)

    parts: list[str] = []
    for line in text.splitlines():
        line = _SPACES_RE.sub(" ", line).strip(" .,:;—–-|")
        if not line or _DECORATIVE_LINE_RE.fullmatch(line):
            continue
        if _IP_FIELD_RE.match(line) or _LINK_FIELD_RE.match(line):
            continue
        if len(line) < 12:
            continue
        if line.casefold() in {"discord community", "discord szerver", "minecraft szerver"}:
            continue
        parts.append(line)
        if len(parts) == 2:
            break

    summary = " ".join(parts)
    summary = re.sub(r"\s+([,.!?;:])", r"\1", summary)
    summary = re.sub(r"([.!?]){2,}", r"\1", summary)
    summary = re.sub(r"\s{2,}", " ", summary).strip(" -–—|,;:")
    if len(summary) > max_length:
        summary = summary[: max_length - 1].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    return summary


def fallback_partner_summary(value: str, category: str | None = None) -> str:
    summary = clean_partner_summary(value, max_length=180)
    if summary:
        return summary
    labels = {
        "kitpvp": "KitPvP játékmódú Minecraft-szerver.",
        "kingdoms": "Kingdoms játékmódú Minecraft-szerver.",
        "smp": "SMP túlélő Minecraft-közösség.",
        "minigames": "Minigames játékmódokat kínáló Minecraft-szerver.",
        "oneblock": "OneBlock játékmódú Minecraft-szerver.",
        "skypvp": "SkyPvP játékmódú Minecraft-szerver.",
        "duels": "Duels párbajokra épülő Minecraft-szerver.",
        "other": "Minecraft-közösség Discord-meghívóval.",
    }
    return labels.get(str(category or "other"), labels["other"])

def fallback_partner_name(value: str) -> str:
    """Extract a conservative display name from the first clean, meaningful message line."""
    text = clean_discord_text(value, preserve_invites=False, max_length=3000)
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip(" #|•*-_\t.:;—–")
        if not line or len(line) < 3 or len(line) > 80:
            continue
        if _IP_FIELD_RE.match(line) or _LINK_FIELD_RE.match(line):
            continue
        if re.search(r"(?i)\b(?:discord community|discord szerver|minecraft szerver|partnerhirdetés|partnerhirdetes)\b", line):
            continue
        if re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?\b|https?://", line, re.IGNORECASE):
            continue
        return line[:100]
    return ""

