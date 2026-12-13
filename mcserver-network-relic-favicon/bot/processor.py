from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
from typing import Any

from bot.ai_extract import GroqCoolingDown, PartnerExtractor
from bot.invites import InviteResolver, extract_invite_links, invite_code_from_url
from bot.text_clean import clean_discord_text, clean_partner_summary, fallback_partner_name, fallback_partner_summary
from core import db
from core.structured_data import clean_human_description, extract_server_fields, is_metadata_dump
from core.config import settings

logger = logging.getLogger(__name__)

CHANNEL_CATEGORY_ALIASES = {
    "kitpvp": "kitpvp", "kit-pvp": "kitpvp", "kingdoms": "kingdoms", "kingdom": "kingdoms",
    "smp": "smp", "minigames": "minigames", "minigame": "minigames", "oneblock": "oneblock",
    "one-block": "oneblock", "skypvp": "skypvp", "sky-pvp": "skypvp", "duels": "duels",
    "duel": "duels", "egyeb": "other", "other": "other",
}

CONTENT_CATEGORY_PATTERNS = {
    "kitpvp": re.compile(r"(?<![a-z0-9])(?:kit[\s_-]*pvp|op[\s_-]*kit[\s_-]*pvp|full[\s_-]*pvp)(?![a-z0-9])"),
    "kingdoms": re.compile(r"(?<![a-z0-9])kingdoms?(?![a-z0-9])|(?<![a-z0-9])kiralysag(?![a-z0-9])|(?<![a-z0-9])factions?(?![a-z0-9])"),
    "smp": re.compile(r"(?<![a-z0-9])smp(?![a-z0-9])|(?<![a-z0-9])survival(?![a-z0-9])|(?<![a-z0-9])tulelo(?![a-z0-9])|(?<![a-z0-9])vanilla(?![a-z0-9])"),
    "minigames": re.compile(r"(?<![a-z0-9])minigames?(?![a-z0-9])|(?<![a-z0-9])bed[\s_-]?wars?(?![a-z0-9])|(?<![a-z0-9])sky[\s_-]?wars?(?![a-z0-9])|(?<![a-z0-9])parkour(?![a-z0-9])|(?<![a-z0-9])hide[\s_-]+and[\s_-]+seek(?![a-z0-9])|(?<![a-z0-9])murder[\s_-]?mystery(?![a-z0-9])|(?<![a-z0-9])build[\s_-]?battle(?![a-z0-9])|(?<![a-z0-9])dropper(?![a-z0-9])|(?<![a-z0-9])spleef(?![a-z0-9])|(?<![a-z0-9])tntrun(?![a-z0-9])"),
    "oneblock": re.compile(r"(?<![a-z0-9])one[\s_-]?block(?![a-z0-9])"),
    "skypvp": re.compile(r"(?<![a-z0-9])sky[\s_-]?pvp(?![a-z0-9])"),
    "duels": re.compile(r"(?<![a-z0-9])duels?(?![a-z0-9])|(?<![a-z0-9])1v1(?![a-z0-9])|(?<![a-z0-9])parbaj(?![a-z0-9])|(?<![a-z0-9])practice(?![a-z0-9])"),
}

SERVER_CONTEXT_RE = re.compile(
    r"\b(?:minecraft\s+)?(?:szerver|server)\w*\b|\b(?:play|mc|join)\.[a-z0-9.-]+\.[a-z]{2,}\b|"
    r"\b(?:szerver\s+ip|server\s+ip|j[aá]t[eé]kosok|players\s+online)\b",
    re.IGNORECASE,
)
NON_SERVER_SERVICE_RE = re.compile(
    r"\bpluginokat?\s+(?:k[eé]sz[ií]t|fejleszt)\w*\b|"
    r"\bplugin\s+(?:fejleszt[oő]csapat|studio)\b|"
    r"\b(?:minecraft\s+)?fejleszt[oő]csapat\b|"
    r"\bhosting\s+szolg[aá]ltat[oó]\b|\bserver\s+hosting\s+provider\b",
    re.IGNORECASE,
)
GENERIC_TAGS = {
    "minecraft", "szerver", "server", "community", "kozosseg", "kozossegi",
    "event", "events", "esemeny", "esemenyek", "online", "active", "aktiv",
    "network", "discord", "plugin", "plugins", "pluginos", "partner",
}
CATEGORY_TAGS = {
    "kitpvp", "opkitpvp", "pvp", "kingdom", "kingdoms", "kiralysag", "faction", "factions",
    "smp", "survival", "tulelo", "vanilla", "minigame", "minigames", "bedwars", "skywars",
    "oneblock", "skyblock", "skypvp", "duel", "duels", "practice", "1v1",
}


def _ascii_normalize(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in normalized if not unicodedata.combining(char))


def normalize_channel_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _ascii_normalize(value))


def detect_channel_category(channel_id: int, channel_name: str) -> str | None:
    explicit = settings.partner_channel_category_map.get(channel_id)
    if explicit:
        return explicit
    normalized = normalize_channel_name(channel_name)
    if not normalized:
        return None
    matches = {
        category
        for alias, category in CHANNEL_CATEGORY_ALIASES.items()
        if normalize_channel_name(alias) in normalized
    }
    # A channel name containing multiple mode names is ambiguous. Do not select
    # one arbitrarily; an explicit channel-ID mapping remains authoritative.
    return next(iter(matches)) if len(matches) == 1 else None


def _match_mode_value(value: str, allowed_keys: set[str]) -> list[str]:
    """Match only the supplied mode field/value, never unrelated ad copy."""
    normalized = _ascii_normalize(value)
    matches: list[tuple[int, str]] = []
    for category, pattern in CONTENT_CATEGORY_PATTERNS.items():
        if category not in allowed_keys:
            continue
        for match in pattern.finditer(normalized):
            prefix = normalized[max(0, match.start() - 24):match.start()]
            if re.search(r"\b(?:nem|not|no|nincs|without|kiveve|excluding)\s+(?:a\s+)?$", prefix):
                continue
            matches.append((match.start(), category))
    matches.sort(key=lambda item: item[0])
    return list(dict.fromkeys(category for _, category in matches))


def detect_content_categories(text: str, allowed_keys: set[str]) -> list[str]:
    """Conservative category detection.

    An explicit JÁTÉKMÓD field can contain several modes. Free-form text is
    considered only when it clearly advertises a Minecraft server and yields
    exactly one unambiguous mode. Plugin studios and service ads are not game
    servers merely because their copy mentions SMP/Kingdoms plugins.
    """
    source = str(text or "")
    facts = extract_server_fields(source)
    explicit_mode = str(facts.get("game_mode") or "").strip()
    if explicit_mode:
        return _match_mode_value(explicit_mode, allowed_keys)

    normalized = _ascii_normalize(source)
    if NON_SERVER_SERVICE_RE.search(normalized) and not any(
        facts.get(key) for key in ("server_address", "minecraft_players", "server_status")
    ):
        return []
    if not SERVER_CONTEXT_RE.search(normalized):
        return []

    matches = _match_mode_value(normalized, allowed_keys)
    # If multiple unrelated modes are merely mentioned in a paragraph, the
    # post does not prove that the server actually offers all of them.
    return matches if len(matches) == 1 else []


def resolve_message_categories(
    text: str,
    source_fields: dict[str, Any],
    channel_category_hint: str | None,
    allowed_keys: set[str],
) -> list[str]:
    """Resolve authoritative categories before considering any AI suggestion."""
    if NON_SERVER_SERVICE_RE.search(_ascii_normalize(text)) and not any(
        source_fields.get(key) for key in ("server_address", "minecraft_players", "server_status")
    ):
        return ["other"]
    explicit_mode = str(source_fields.get("game_mode") or "").strip()
    if explicit_mode:
        explicit_categories = _match_mode_value(explicit_mode, allowed_keys)
        if explicit_categories:
            return explicit_categories
        if channel_category_hint in allowed_keys:
            return [channel_category_hint]
        return ["other"]
    if channel_category_hint in allowed_keys:
        return [channel_category_hint]
    inferred = detect_content_categories(text, allowed_keys)
    return inferred or ["other"]


def clean_partner_tags(raw_tags: Any, source_text: str) -> list[str]:
    """Keep only useful tags that are visibly supported by the source post."""
    if not isinstance(raw_tags, list):
        return []
    normalized_source = _ascii_normalize(source_text)
    result: list[str] = []
    seen: set[str] = set()
    for raw_tag in raw_tags[:10]:
        tag = re.sub(r"\s+", " ", str(raw_tag or "")).strip(" #,.;:-")[:28]
        normalized_tag = _ascii_normalize(tag)
        compact = re.sub(r"[^a-z0-9]+", "", normalized_tag)
        if not compact or len(compact) < 3 or compact in GENERIC_TAGS or compact in CATEGORY_TAGS:
            continue
        if compact in seen:
            continue
        # An AI tag is not accepted unless the same term occurs in the source.
        words = [re.escape(part) for part in normalized_tag.split() if part]
        if not words:
            continue
        phrase_pattern = r"(?<![a-z0-9])" + r"\s+".join(words) + r"(?![a-z0-9])"
        if not re.search(phrase_pattern, normalized_source):
            continue
        seen.add(compact)
        result.append(tag)
        if len(result) >= 4:
            break
    return result


def clean_fallback_description(text: str, category: str | None = None) -> str:
    cleaned = clean_discord_text(text, preserve_invites=False, max_length=2400)
    return fallback_partner_summary(cleaned, category)


class PartnerProcessor:
    def __init__(self) -> None:
        self.extractor = PartnerExtractor()
        self.invites = InviteResolver()
        self.semaphore = asyncio.Semaphore(1)
        self.inflight_ids: set[str] = set()
        self.deleted_message_ids: set[str] = set()
        self.inflight_lock = asyncio.Lock()

    @staticmethod
    def message_to_text(message: Any) -> str:
        parts = [getattr(message, "content", "") or ""]
        for embed in getattr(message, "embeds", []) or []:
            if embed.title:
                parts.append(str(embed.title))
            if embed.description:
                parts.append(str(embed.description))
            for field in getattr(embed, "fields", []) or []:
                parts.append(f"{field.name}: {field.value}")
            if getattr(embed, "footer", None) and embed.footer.text:
                parts.append(str(embed.footer.text))
            if getattr(embed, "author", None) and embed.author.name:
                parts.append(str(embed.author.name))
        return "\n".join(part for part in parts if part).strip()

    async def process_message(self, message: Any, skip_processed: bool = False, live: bool = False) -> dict[str, int | bool]:
        message_key = str(message.id)
        async with self.inflight_lock:
            if message_key in self.deleted_message_ids:
                return {"skipped": True, "created": 0, "partners": 0}
            if message_key in self.inflight_ids:
                return {"skipped": True, "created": 0, "partners": 0}
            if skip_processed and await asyncio.to_thread(db.is_message_processed, message.id):
                return {"skipped": True, "created": 0, "partners": 0}
            self.inflight_ids.add(message_key)
        try:
            return await self._process_message(message, live=live)
        finally:
            async with self.inflight_lock:
                # A delete gateway event can arrive while Groq is processing this
                # post. Apply its tombstone after the in-flight write completes so
                # a late AI response can never resurrect a deleted web card.
                try:
                    if message_key in self.deleted_message_ids:
                        await asyncio.to_thread(db.remove_message_source, message_key)
                finally:
                    self.deleted_message_ids.discard(message_key)
                    self.inflight_ids.discard(message_key)

    async def _process_message(self, message: Any, live: bool = False) -> dict[str, int | bool]:
        text_content = self.message_to_text(message)
        if not text_content:
            await asyncio.to_thread(
                db.replace_message_partners, message.id, message.channel.id, [],
                "done", {"partners": [], "reason": "empty_message"}, 0,
            )
            return {"skipped": False, "created": 0, "partners": 0}

        found_links = extract_invite_links(text_content)
        if not found_links:
            await asyncio.to_thread(
                db.replace_message_partners, message.id, message.channel.id, [],
                "done", {"partners": [], "reason": "no_discord_invite"}, 0,
            )
            return {"skipped": False, "created": 0, "partners": 0}

        await asyncio.to_thread(db.mark_message_processing, message.id, message.channel.id)
        try:
            async with self.semaphore:
                categories = await asyncio.to_thread(db.get_categories)
                allowed_keys = {item["key"] for item in categories}
                channel_id = int(message.channel.id)
                channel_name = str(getattr(message.channel, "name", ""))
                channel_category_hint = detect_channel_category(channel_id, channel_name)
                if channel_category_hint not in allowed_keys:
                    channel_category_hint = None

                general_partner_channel = "partner" in normalize_channel_name(channel_name)
                source_fields = extract_server_fields(text_content)
                source_categories = resolve_message_categories(
                    text_content, source_fields, channel_category_hint, allowed_keys
                )
                needs_ai_retry = False
                ai_error_reason = ""
                partner_posts: list[dict[str, Any]] = []

                # Run AI on every watched category channel as well as the general
                # partner channel. The channel name remains an authoritative category
                # hint; Groq is used to write the clean, short card summary.
                use_ai = True
                if use_ai:
                    try:
                        # Live posts: if the Groq slot is busy, fall through to the local
                        # categorization below (saved and visible now, AI retried later).
                        extracted = await self.extractor.extract(
                            text_content, categories, channel_category_hint=channel_category_hint,
                            wait=not live,
                        )
                        partner_posts = [item for item in extracted if item["is_partner_post"]]
                    except Exception as ai_error:
                        needs_ai_retry = True
                        ai_error_reason = f"{type(ai_error).__name__}: {str(ai_error)[:180]}"
                        logger.warning(
                            "Groq-hiba; a szerver helyi kategorizálással azonnal mentődik, az AI később újrapróbálható.",
                            extra={"event": "groq_fallback", "channel_id": str(channel_id), "message_id": str(message.id), "error_type": type(ai_error).__name__},
                        )

                if not partner_posts:
                    fallback_categories = list(source_categories)
                    if not fallback_categories:
                        fallback_categories = ["other"]
                    fallback_categories = list(dict.fromkeys(fallback_categories))
                    fallback_description = "" if is_metadata_dump(text_content) else clean_human_description(
                        clean_fallback_description(text_content, fallback_categories[0])
                    )
                    # If the AI fails or returns an empty list, retain every invite
                    # found in the watched partner channel instead of dropping servers.
                    if found_links and (channel_category_hint or general_partner_channel or needs_ai_retry or not partner_posts):
                        partner_posts = [
                            {
                                "is_partner_post": True,
                                "name": "",
                                "description": fallback_description,
                                "category": fallback_categories[0],
                                "categories": fallback_categories,
                                "confidence": 0.25 if needs_ai_retry else 0.35,
                                "tags": [],
                                "invite_links": [link["url"]],
                            }
                            for link in found_links
                        ]

                link_by_code = {item["code"]: item for item in found_links}
                prepared_by_identity: dict[str, dict[str, Any]] = {}
                claimed_codes: set[str] = set()

                for index, partner in enumerate(partner_posts):
                    assigned_codes: list[str] = []
                    for raw_url in partner.get("invite_links", []):
                        code = invite_code_from_url(raw_url)
                        if code and code in link_by_code and code not in assigned_codes and code not in claimed_codes:
                            assigned_codes.append(code)
                    if not assigned_codes:
                        unused = [item["code"] for item in found_links if item["code"] not in claimed_codes]
                        if len(partner_posts) == 1:
                            assigned_codes = unused
                        elif len(unused) == len(partner_posts) - index:
                            assigned_codes = unused[:1]
                        elif unused:
                            assigned_codes = unused[:1]
                    if not assigned_codes:
                        continue
                    claimed_codes.update(assigned_codes)

                    for code in assigned_codes:
                        try:
                            invite_result = await self.invites.resolve(code)
                        except Exception as invite_error:
                            # Discord's public invite endpoint can also rate-limit.
                            # Keep the source post and invite anyway; counts/metadata
                            # can be refreshed later without losing the partner.
                            invite_result = {
                                "valid": None, "code": code, "guild_id": None,
                                "name": None, "icon_url": None,
                                "member_count": None, "online_count": None,
                            }
                            logger.warning(
                                "A Discord-meghívó ellenőrzése átmenetileg nem sikerült; a hirdetés mentése folytatódik.",
                                extra={"event": "invite_resolution_deferred", "channel_id": str(channel_id), "message_id": str(message.id), "error_type": type(invite_error).__name__},
                            )

                        fallback_name = fallback_partner_name(text_content) or str(invite_result.get("name") or f"Minecraft közösség ({code})")
                        # The AI may summarize a post, but its category guesses are
                        # not trusted. Categories come only from an explicit mode
                        # field, one unambiguous server-mode mention, or the mapped
                        # source channel.
                        post_categories = list(source_categories) or ["other"]

                        resolved_guild_id = str(invite_result.get("guild_id") or "")
                        identity = f"guild:{resolved_guild_id}" if resolved_guild_id else f"invite:{code}"
                        ai_description = clean_human_description(
                            clean_partner_summary(partner.get("description") or "")
                        )
                        fallback_description = "" if is_metadata_dump(text_content) else clean_human_description(
                            clean_fallback_description(text_content, post_categories[0])
                        )
                        item = {
                            "name": invite_result.get("name") or partner.get("name") or fallback_name,
                            "source_name": partner.get("name") or fallback_name,
                            "description": ai_description or fallback_description,
                            "category": post_categories[0],
                            "categories": post_categories,
                            "tags": clean_partner_tags(partner.get("tags", []), text_content),
                            "confidence": partner.get("confidence", 0.0),
                            "invite_code": code,
                            "invite_url": f"https://discord.gg/{code}",
                            "discord_guild_id": resolved_guild_id or None,
                            "icon_url": invite_result.get("icon_url"),
                            "member_count": invite_result.get("member_count"),
                            "online_count": invite_result.get("online_count"),
                            "link_valid": invite_result.get("valid"),
                        }
                        # A single listing can safely own the explicit structured facts in its post.
                        # If one Discord message advertises several distinct servers, don't copy
                        # the same IP/status/player count onto every server card.
                        if len(partner_posts) == 1 or len(found_links) == 1:
                            item.update({
                                key: value for key, value in source_fields.items()
                                if value and key in {
                                    "server_address", "minecraft_version", "minecraft_players",
                                    "server_status", "platform", "website_url",
                                }
                            })
                        previous = prepared_by_identity.get(identity)
                        if previous:
                            previous["categories"] = list(dict.fromkeys(previous["categories"] + item["categories"]))
                            previous["category"] = previous["categories"][0]
                            previous["tags"] = list(dict.fromkeys(previous["tags"] + item["tags"]))[:5]
                            if not previous["description"] and item["description"]:
                                previous["description"] = item["description"]
                            for field in ("server_address", "minecraft_version", "minecraft_players", "server_status", "platform", "website_url"):
                                if not previous.get(field) and item.get(field):
                                    previous[field] = item[field]
                            if item.get("link_valid") is True:
                                previous.update({key: item[key] for key in ("invite_code", "invite_url", "discord_guild_id", "icon_url", "member_count", "online_count", "link_valid")})
                        else:
                            prepared_by_identity[identity] = item

                # The AI can occasionally omit an invite or return fewer partner
                # objects than the regex found. Never discard such a link: create a
                # conservative fallback record and let later reprocessing enrich it.
                for link in found_links:
                    code = link["code"]
                    if code in claimed_codes:
                        continue
                    try:
                        invite_result = await self.invites.resolve(code)
                    except Exception as invite_error:
                        invite_result = {
                            "valid": None, "code": code, "guild_id": None,
                            "name": None, "icon_url": None,
                            "member_count": None, "online_count": None,
                        }
                        logger.warning(
                            "A kihagyott Discord-meghívó ellenőrzése elmaradt; a linket így is elmentjük.",
                            extra={"event": "unassigned_invite_saved", "channel_id": str(channel_id), "message_id": str(message.id), "error_type": type(invite_error).__name__},
                        )
                    fallback_name = fallback_partner_name(text_content) or str(invite_result.get("name") or f"Minecraft közösség ({code})")
                    fallback_categories = list(source_categories) or ["other"]
                    resolved_guild_id = str(invite_result.get("guild_id") or "")
                    identity = f"guild:{resolved_guild_id}" if resolved_guild_id else f"invite:{code}"
                    item = {
                        "name": invite_result.get("name") or fallback_name,
                        "source_name": fallback_name,
                        "description": clean_fallback_description(text_content, fallback_categories[0]),
                        "category": fallback_categories[0],
                        "categories": fallback_categories,
                        "tags": [],
                        "confidence": 0.15,
                        "invite_code": code,
                        "invite_url": f"https://discord.gg/{code}",
                        "discord_guild_id": resolved_guild_id or None,
                        "icon_url": invite_result.get("icon_url"),
                        "member_count": invite_result.get("member_count"),
                        "online_count": invite_result.get("online_count"),
                        "link_valid": invite_result.get("valid"),
                    }
                    if len(found_links) == 1:
                        item.update({
                            key: value for key, value in source_fields.items()
                            if value and key in {
                                "server_address", "minecraft_version", "minecraft_players",
                                "server_status", "platform", "website_url",
                            }
                        })
                    previous = prepared_by_identity.get(identity)
                    if previous:
                        previous["categories"] = list(dict.fromkeys(previous["categories"] + item["categories"]))
                        previous["category"] = previous["categories"][0]
                        if item.get("link_valid") is True and previous.get("link_valid") is not True:
                            previous.update({key: item[key] for key in ("invite_code", "invite_url", "discord_guild_id", "icon_url", "member_count", "online_count", "link_valid")})
                    else:
                        prepared_by_identity[identity] = item
                    claimed_codes.add(code)

            prepared = list(prepared_by_identity.values())
            retry_delay = self.extractor.cooldown_seconds_remaining if needs_ai_retry else 0
            if needs_ai_retry and retry_delay <= 0:
                retry_delay = 90
            message_status = "needs_ai" if needs_ai_retry else "done"
            result_payload = {
                "partner_ids": [],
                "ai_deferred": needs_ai_retry,
                "ai_reason": ai_error_reason,
                "found_invites": len(found_links),
            }
            created, partner_ids = await asyncio.to_thread(
                db.replace_message_partners,
                message.id,
                message.channel.id,
                prepared,
                message_status,
                result_payload,
                retry_delay,
            )
            logger.info(
                "Üzenet feldolgozva; minden forráscsatorna-kategória megőrizve.",
                extra={
                    "event": "message_processed",
                    "message_id": str(message.id),
                    "channel_id": str(message.channel.id),
                    "count": len(partner_ids),
                    "category": channel_category_hint or "ai_classified",
                    "ai_deferred": needs_ai_retry,
                },
            )
            return {
                "skipped": False,
                "created": created,
                "partners": len(partner_ids),
                "pending_ai": needs_ai_retry,
            }
        except Exception as exc:
            reason = f"{type(exc).__name__}: {str(exc)[:240]}"
            await asyncio.to_thread(
                db.mark_message_result, message.id, message.channel.id, {"reason": reason}, "failed",
            )
            logger.exception(
                "Üzenet feldolgozása sikertelen; a következő szinkron újra megpróbálja.",
                extra={"event": "message_failed", "message_id": str(message.id), "channel_id": str(message.channel.id)},
            )
            return {"skipped": False, "created": 0, "partners": 0, "failed": True}

    async def retry_pending_ai(self, bot: Any, limit: int = 1) -> dict[str, int]:
        rows = await asyncio.to_thread(db.get_pending_ai_messages, limit)
        retried = 0
        failed = 0
        for row in rows:
            try:
                channel = bot.get_channel(int(row["channel_id"])) or await bot.fetch_channel(int(row["channel_id"]))
                message = await channel.fetch_message(int(row["message_id"]))
                if getattr(message.author, "bot", False):
                    await asyncio.to_thread(db.mark_message_result, row["message_id"], row["channel_id"], {"reason": "bot_author"}, "done")
                    continue
                result = await self.process_message(message, skip_processed=False)
                retried += 1
                if result.get("failed"):
                    failed += 1
            except Exception as exc:
                await asyncio.to_thread(db.defer_ai_retry, row["message_id"], row["channel_id"], f"{type(exc).__name__}: {str(exc)[:160]}", 120)
                logger.warning("Az AI-várólistás üzenet most nem tölthető le; később újrapróbáljuk.", extra={"event": "ai_retry_fetch_failed", "message_id": str(row["message_id"]), "channel_id": str(row["channel_id"])})
        return {"retried": retried, "failed": failed}

    async def delete_message(self, message_id: int) -> None:
        message_key = str(message_id)
        async with self.inflight_lock:
            if message_key in self.inflight_ids:
                self.deleted_message_ids.add(message_key)
                affected: list[int] = []
            else:
                affected = await asyncio.to_thread(db.remove_message_source, message_key)
        logger.info(
            "Üzenethez tartozó partnerkapcsolatok frissítve.",
            extra={"event": "message_deleted", "message_id": message_key, "count": len(affected), "deferred_for_inflight": message_key in self.deleted_message_ids},
        )

    async def delete_messages(self, message_ids: Any) -> None:
        ids = list(dict.fromkeys(str(value) for value in (message_ids or []) if str(value).isdigit()))
        if not ids:
            return
        async with self.inflight_lock:
            deferred = [message_id for message_id in ids if message_id in self.inflight_ids]
            self.deleted_message_ids.update(deferred)
            immediate = [message_id for message_id in ids if message_id not in self.inflight_ids]
            result = await asyncio.to_thread(db.remove_message_sources, immediate) if immediate else {"messages": 0, "partners": 0}
        logger.info(
            "Tömeges Discord-üzenettörlés szinkronizálva.",
            extra={
                "event": "bulk_messages_deleted",
                "messages": result.get("messages", 0) + len(deferred),
                "partners": result.get("partners", 0),
                "deferred_for_inflight": len(deferred),
            },
        )

    async def refresh_invites(self) -> dict[str, int]:
        targets = await asyncio.to_thread(db.get_refresh_targets)
        refreshed = 0
        failed = 0
        for target in targets:
            try:
                resolved = await self.invites.resolve(target["invite_code"])
                await asyncio.to_thread(db.update_invite_data, int(target["id"]), resolved)
                refreshed += 1
            except Exception:
                failed += 1
                logger.exception("Meghívó frissítése sikertelen.", extra={"event": "invite_refresh_failed", "partner_id": int(target["id"])})
        logger.info("Heti meghívófrissítés kész.", extra={"event": "invite_refresh_done", "count": refreshed, "errors": failed})
        return {"refreshed": refreshed, "failed": failed}

    async def close(self) -> None:
        await self.extractor.close()
        await self.invites.close()
