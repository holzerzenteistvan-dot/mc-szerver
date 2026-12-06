from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
import sqlite3
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from core.config import settings
from core.structured_data import clean_human_description, extract_server_fields, is_metadata_dump


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(settings.database_path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection


def initialize_database() -> None:
    with _connect() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS categories (
                key TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                emoji TEXT NOT NULL DEFAULT '📁',
                color TEXT NOT NULL DEFAULT '#8993a4',
                sort_order INTEGER NOT NULL DEFAULT 100
            );

            CREATE TABLE IF NOT EXISTS partners (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL,
                tags TEXT NOT NULL DEFAULT '[]',
                invite_code TEXT,
                invite_url TEXT,
                discord_guild_id TEXT,
                icon_url TEXT,
                member_count INTEGER,
                online_count INTEGER,
                minecraft_version TEXT,
                minecraft_players TEXT,
                server_status TEXT,
                server_address TEXT,
                platform TEXT,
                website_url TEXT,
                source_message_id TEXT,
                source_channel_id TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                manual_override INTEGER NOT NULL DEFAULT 0,
                confidence REAL NOT NULL DEFAULT 0.0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                manual_fields TEXT NOT NULL DEFAULT '[]',
                link_status TEXT NOT NULL DEFAULT 'unknown'
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_partners_guild_id
                ON partners(discord_guild_id) WHERE discord_guild_id IS NOT NULL AND discord_guild_id != '';
            CREATE INDEX IF NOT EXISTS idx_partners_category_status ON partners(category, status);
            CREATE INDEX IF NOT EXISTS idx_partners_invite_code ON partners(invite_code);
            CREATE INDEX IF NOT EXISTS idx_partners_source_message ON partners(source_message_id);

            CREATE TABLE IF NOT EXISTS processed_messages (
                message_id TEXT PRIMARY KEY,
                channel_id TEXT NOT NULL,
                processed_at TEXT NOT NULL,
                result TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'processing',
                next_retry_at TEXT NOT NULL DEFAULT '',
                attempts INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS partner_sources (
                partner_id INTEGER NOT NULL REFERENCES partners(id) ON DELETE CASCADE,
                message_id TEXT NOT NULL,
                channel_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (partner_id, message_id)
            );
            CREATE INDEX IF NOT EXISTS idx_partner_sources_message ON partner_sources(message_id);

            CREATE TABLE IF NOT EXISTS partner_category_links (
                partner_id INTEGER NOT NULL REFERENCES partners(id) ON DELETE CASCADE,
                category_key TEXT NOT NULL REFERENCES categories(key) ON DELETE CASCADE,
                source_message_id TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'ai',
                PRIMARY KEY (partner_id, category_key, source_message_id)
            );
            CREATE INDEX IF NOT EXISTS idx_partner_category_links_category
                ON partner_category_links(category_key, partner_id);

            CREATE TABLE IF NOT EXISTS partner_name_aliases (
                partner_id INTEGER NOT NULL REFERENCES partners(id) ON DELETE CASCADE,
                normalized_name TEXT NOT NULL,
                display_name TEXT NOT NULL,
                source_message_id TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'legacy',
                PRIMARY KEY (partner_id, normalized_name, source_message_id)
            );
            CREATE INDEX IF NOT EXISTS idx_partner_name_aliases_normalized
                ON partner_name_aliases(normalized_name, partner_id);

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            INSERT OR IGNORE INTO settings(key, value) VALUES ('show_expired_links', '1');
            INSERT OR IGNORE INTO settings(key, value) VALUES ('resync_requested_at', '');
            INSERT OR IGNORE INTO settings(key, value) VALUES ('community_name', 'MCSERVER NETWORK┃HU');
            INSERT OR IGNORE INTO settings(key, value) VALUES ('community_description', 'Magyar Minecraft-szerverek, partnerkedés és közösségi lehetőségek egy helyen.');

            CREATE TABLE IF NOT EXISTS sync_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                status TEXT NOT NULL DEFAULT 'idle',
                force_reprocess INTEGER NOT NULL DEFAULT 0,
                scanned INTEGER NOT NULL DEFAULT 0,
                processed INTEGER NOT NULL DEFAULT 0,
                created INTEGER NOT NULL DEFAULT 0,
                failed INTEGER NOT NULL DEFAULT 0,
                deferred INTEGER NOT NULL DEFAULT 0,
                current_channel_id TEXT NOT NULL DEFAULT '',
                message TEXT NOT NULL DEFAULT '',
                requested_at TEXT NOT NULL DEFAULT '',
                started_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT '',
                finished_at TEXT NOT NULL DEFAULT ''
            );
            INSERT OR IGNORE INTO sync_state(id, status) VALUES (1, 'idle');

            -- A gépen futó Discord-bot és a Renderen futó webalkalmazás közötti híd.
            CREATE TABLE IF NOT EXISTS bot_bridge_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                instance_id TEXT NOT NULL DEFAULT '',
                bot_user TEXT NOT NULL DEFAULT '',
                bot_user_id TEXT NOT NULL DEFAULT '',
                guild_name TEXT NOT NULL DEFAULT '',
                guild_count INTEGER NOT NULL DEFAULT 0,
                discord_connected INTEGER NOT NULL DEFAULT 0,
                last_seen_at TEXT NOT NULL DEFAULT '',
                last_snapshot_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT ''
            );
            INSERT OR IGNORE INTO bot_bridge_state(id) VALUES (1);

            CREATE TABLE IF NOT EXISTS bridge_commands (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                command TEXT NOT NULL,
                payload TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                claimed_at TEXT NOT NULL DEFAULT '',
                completed_at TEXT NOT NULL DEFAULT '',
                attempts INTEGER NOT NULL DEFAULT 0,
                result TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_bridge_commands_pending
                ON bridge_commands(completed_at, claimed_at, id);

            CREATE TABLE IF NOT EXISTS bridge_partner_map (
                source_partner_id TEXT PRIMARY KEY,
                target_partner_id INTEGER NOT NULL REFERENCES partners(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_bridge_partner_map_target
                ON bridge_partner_map(target_partner_id);
            """
        )
    _ensure_runtime_columns()
    _migrate_partner_structured_fields()
    _seed_categories()
    _migrate_partner_categories()
    _merge_duplicate_partner_names_once()
    _ensure_category_reprocessing_migration()
    _recover_interrupted_messages()
    _ensure_ai_summary_refresh_migration()



def _ensure_ai_summary_refresh_migration() -> None:
    """Queue existing partner-source messages once so Discord markup is replaced by AI summaries."""
    version = "structured-server-facts-v3"
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT value FROM settings WHERE key = 'ai_summary_prompt_version'"
        ).fetchone()
        if row and row["value"] == version:
            return
        connection.execute(
            """UPDATE processed_messages
               SET status = 'needs_ai', next_retry_at = '',
                   result = '{"ai_deferred":true,"reason":"summary_format_upgrade"}',
                   processed_at = ?
               WHERE status IN ('done', 'failed', 'needs_reprocess')
                 AND (
                     EXISTS (SELECT 1 FROM partner_sources ps WHERE ps.message_id = processed_messages.message_id)
                     OR EXISTS (SELECT 1 FROM partners p WHERE p.source_message_id = processed_messages.message_id)
                 )""",
            (utc_now(),),
        )
        connection.execute(
            "INSERT INTO settings(key, value) VALUES ('ai_summary_prompt_version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (version,),
        )

def _ensure_runtime_columns() -> None:
    """Add retry/progress columns to databases created by earlier releases."""
    with _connect() as connection:
        processed_columns = {row[1] for row in connection.execute("PRAGMA table_info(processed_messages)")}
        if "next_retry_at" not in processed_columns:
            connection.execute("ALTER TABLE processed_messages ADD COLUMN next_retry_at TEXT NOT NULL DEFAULT ''")
        if "attempts" not in processed_columns:
            connection.execute("ALTER TABLE processed_messages ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")
        sync_columns = {row[1] for row in connection.execute("PRAGMA table_info(sync_state)")}
        if "deferred" not in sync_columns:
            connection.execute("ALTER TABLE sync_state ADD COLUMN deferred INTEGER NOT NULL DEFAULT 0")
        partner_columns = {row[1] for row in connection.execute("PRAGMA table_info(partners)")}
        structured_columns = {
            "minecraft_version": "TEXT",
            "minecraft_players": "TEXT",
            "server_status": "TEXT",
            "server_address": "TEXT",
            "platform": "TEXT",
            "website_url": "TEXT",
        }
        for column, sql_type in structured_columns.items():
            if column not in partner_columns:
                connection.execute(f"ALTER TABLE partners ADD COLUMN {column} {sql_type}")


def _migrate_partner_structured_fields() -> None:
    """One-time recovery of structured facts from legacy raw Discord embed descriptions."""
    version = "partner-structured-facts-v1"
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = connection.execute("SELECT value FROM settings WHERE key = 'structured_facts_migration'").fetchone()
        if current and current["value"] == version:
            return
        rows = connection.execute(
            "SELECT id, description, minecraft_version, minecraft_players, server_status, server_address, platform, website_url FROM partners WHERE status != 'deleted'"
        ).fetchall()
        fields = ("minecraft_version", "minecraft_players", "server_status", "server_address", "platform", "website_url")
        for row in rows:
            description = str(row["description"] or "")
            parsed = extract_server_fields(description)
            updates: dict[str, Any] = {}
            for field in fields:
                if parsed.get(field) and not row[field]:
                    updates[field] = parsed[field]
            cleaned_description = clean_human_description(description)
            if is_metadata_dump(description) or (description and not cleaned_description):
                updates["description"] = ""
            elif cleaned_description != description:
                updates["description"] = cleaned_description
            if updates:
                updates["updated_at"] = utc_now()
                assignments = ", ".join(f"{key} = ?" for key in updates)
                connection.execute(
                    f"UPDATE partners SET {assignments} WHERE id = ?",
                    (*updates.values(), int(row["id"])),
                )
        connection.execute(
            "INSERT INTO settings(key, value) VALUES ('structured_facts_migration', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (version,),
        )


def _recover_interrupted_messages() -> None:
    """Requeue old 429 failures and crashed processing rows instead of losing them."""
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    with _connect() as connection:
        # Rate-limit errors are temporary quota failures, not permanent content errors.
        rows = connection.execute(
            "SELECT message_id, result FROM processed_messages WHERE status = 'failed'"
        ).fetchall()
        for row in rows:
            reason = str(row["result"] or "")
            if "429" in reason or "RateLimitError" in reason or "rate limit" in reason.lower():
                connection.execute(
                    "UPDATE processed_messages SET status = 'needs_reprocess', next_retry_at = '', processed_at = ? WHERE message_id = ?",
                    (utc_now(), row["message_id"]),
                )
        connection.execute(
            "UPDATE processed_messages SET status = 'needs_reprocess', next_retry_at = '' "
            "WHERE status = 'processing' AND processed_at < ?",
            (cutoff,),
        )
        connection.execute(
            "UPDATE sync_state SET status = 'interrupted', message = 'A korábbi folyamat megszakadt; a függő üzenetek újra sorba kerültek.' "
            "WHERE id = 1 AND status = 'running' AND updated_at < ?",
            (cutoff,),
        )


def _ensure_category_reprocessing_migration() -> None:
    """Schedule one safe historical reclassification after category logic changes."""
    classification_version = "mcserver-authoritative-mode-category-v11-no-ai-union"
    with _connect() as connection:
        row = connection.execute(
            "SELECT value FROM settings WHERE key = 'category_classification_version'"
        ).fetchone()
        current_version = str(row["value"]) if row else ""
        if current_version != classification_version:
            connection.execute(
                "UPDATE processed_messages SET status = 'needs_reprocess' WHERE status IN ('done', 'needs_reprocess')"
            )
            connection.execute(
                "INSERT INTO settings(key, value) VALUES ('category_classification_version', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (classification_version,),
            )
            connection.execute(
                """UPDATE sync_state SET status = 'queued', force_reprocess = 1,
                   requested_at = ?, updated_at = ?,
                   message = 'Új kategorizálási verzió telepítve; a teljes Discord-előzmény újrafeldolgozásra vár.'
                   WHERE id = 1""",
                (utc_now(), utc_now()),
            )


def _normalize_partner_name(value: str | None) -> str:
    """Normalize a server name so different invite links can still map to one server."""
    raw = unicodedata.normalize("NFKD", str(value or "").casefold())
    plain = "".join(char for char in raw if not unicodedata.combining(char))
    normalized = re.sub(r"[^a-z0-9]+", "", plain)
    # Generic labels are not reliable identities and must not merge unrelated servers.
    if normalized in {"minecraft", "minecraftserver", "discord", "szerver", "server", "community", "kozosseg"}:
        return ""
    return normalized if len(normalized) >= 4 else ""


def _merge_duplicate_partner_names_once() -> None:
    """Merge obvious duplicate records when invalid invites prevented guild-ID matching."""
    with _connect() as connection:
        marker = connection.execute(
            "SELECT value FROM settings WHERE key = 'partner_name_merge_version'"
        ).fetchone()
        if marker and marker["value"] == "normalized-name-v1":
            return

        rows = connection.execute(
            "SELECT * FROM partners WHERE status != 'deleted' ORDER BY updated_at DESC, id DESC"
        ).fetchall()
        groups: dict[str, list[sqlite3.Row]] = {}
        for row in rows:
            key = _normalize_partner_name(row["name"])
            if key:
                groups.setdefault(key, []).append(row)

        for group in groups.values():
            if len(group) < 2:
                continue
            guild_ids = {str(row["discord_guild_id"]) for row in group if row["discord_guild_id"]}
            if len(guild_ids) > 1:
                continue
            ordered = sorted(
                group,
                key=lambda row: (
                    row["link_status"] == "valid",
                    bool(row["discord_guild_id"]),
                    row["status"] == "hidden",
                    int(row["member_count"] or 0),
                    row["updated_at"],
                ),
                reverse=True,
            )
            keep = ordered[0]
            keep_id = int(keep["id"])
            tags: list[str] = []
            manual_fields: set[str] = set()
            source_ids: set[int] = {keep_id}
            has_hidden = keep["status"] == "hidden"
            for row in ordered:
                source_id = int(row["id"])
                if source_id != keep_id:
                    source_ids.add(source_id)
                try:
                    for tag in json.loads(row["tags"] or "[]"):
                        if tag and tag not in tags:
                            tags.append(str(tag)[:30])
                except (TypeError, json.JSONDecodeError):
                    pass
                manual_fields.update(_load_manual_fields(row["manual_fields"]))
                has_hidden = has_hidden or row["status"] == "hidden"

            for duplicate_id in sorted(source_ids - {keep_id}):
                connection.execute(
                    "INSERT OR IGNORE INTO partner_sources(partner_id, message_id, channel_id, created_at) "
                    "SELECT ?, message_id, channel_id, created_at FROM partner_sources WHERE partner_id = ?",
                    (keep_id, duplicate_id),
                )
                connection.execute(
                    "INSERT OR IGNORE INTO partner_category_links(partner_id, category_key, source_message_id, source) "
                    "SELECT ?, category_key, source_message_id, source FROM partner_category_links WHERE partner_id = ?",
                    (keep_id, duplicate_id),
                )
                connection.execute(
                    "INSERT OR IGNORE INTO partner_name_aliases(partner_id, normalized_name, display_name, source_message_id, source) "
                    "SELECT ?, normalized_name, display_name, source_message_id, source FROM partner_name_aliases WHERE partner_id = ?",
                    (keep_id, duplicate_id),
                )

            # Prefer a valid invite and a known Discord guild ID, without deleting
            # counts or artwork that were successfully resolved on an older post.
            best_valid = next((row for row in ordered if row["link_status"] == "valid"), None)
            best_guild = next((row for row in ordered if row["discord_guild_id"]), None)
            updates = {
                "tags": json.dumps(tags[:5], ensure_ascii=False),
                "manual_fields": json.dumps(sorted(manual_fields), ensure_ascii=False),
                "manual_override": int(bool(manual_fields)),
                "status": "hidden" if has_hidden else "active",
                "updated_at": utc_now(),
            }
            if best_valid:
                updates.update({
                    "invite_code": best_valid["invite_code"],
                    "invite_url": best_valid["invite_url"],
                    "link_status": "valid",
                    "status": "hidden" if has_hidden else "active",
                })
            if best_guild:
                updates["discord_guild_id"] = best_guild["discord_guild_id"]
            for field in ("icon_url", "member_count", "online_count"):
                candidate = next((row[field] for row in ordered if row[field] not in (None, "")), None)
                if candidate is not None:
                    updates[field] = candidate
            assignments = ", ".join(f"{field} = ?" for field in updates)
            connection.execute(
                f"UPDATE partners SET {assignments} WHERE id = ?",
                (*updates.values(), keep_id),
            )
            for duplicate_id in sorted(source_ids - {keep_id}):
                connection.execute("DELETE FROM partners WHERE id = ?", (duplicate_id,))

            latest = connection.execute(
                "SELECT message_id, channel_id FROM partner_sources WHERE partner_id = ? ORDER BY created_at DESC LIMIT 1",
                (keep_id,),
            ).fetchone()
            if latest:
                connection.execute(
                    "UPDATE partners SET source_message_id = ?, source_channel_id = ? WHERE id = ?",
                    (latest["message_id"], latest["channel_id"], keep_id),
                )

        connection.execute(
            "INSERT INTO settings(key, value) VALUES ('partner_name_merge_version', 'normalized-name-v1') "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value"
        )


def _seed_categories() -> None:
    import json as json_module

    path = settings.categories_path
    items: list[Any] = []
    if path.exists():
        try:
            loaded = json_module.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                items = loaded
        except (OSError, json_module.JSONDecodeError):
            items = []
    with _connect() as connection:
        for item in items:
            if not isinstance(item, dict):
                continue
            key = str(item.get("key", "")).strip().lower()
            name = str(item.get("name", "")).strip()
            if not key or not name:
                continue
            connection.execute(
                """INSERT OR IGNORE INTO categories(key, name, emoji, color, sort_order)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    key,
                    name,
                    str(item.get("emoji", "📁")),
                    str(item.get("color", "#8993a4")),
                    int(item.get("sort_order", 100)),
                ),
            )
        connection.execute(
            "INSERT OR IGNORE INTO categories(key, name, emoji, color, sort_order) VALUES ('other', 'Egyéb', '🪽', '#8993a4', 999)"
        )
        # Move partners from the previous starter categories into the new fallback category.
        for legacy_key in ("minecraft", "roleplay", "community", "development", "gaming"):
            connection.execute("UPDATE partners SET category = 'other' WHERE category = ?", (legacy_key,))
            connection.execute("DELETE FROM categories WHERE key = ?", (legacy_key,))



def _migrate_partner_categories() -> None:
    """Backfill the new many-to-many category table from the legacy scalar column."""
    with _connect() as connection:
        valid_keys = {row[0] for row in connection.execute("SELECT key FROM categories").fetchall()}
        rows = connection.execute("SELECT id, category, name FROM partners").fetchall()
        for row in rows:
            category_key = row["category"] if row["category"] in valid_keys else "other"
            connection.execute(
                """INSERT OR IGNORE INTO partner_category_links(
                    partner_id, category_key, source_message_id, source
                ) VALUES (?, ?, '', 'legacy')""",
                (int(row["id"]), category_key),
            )
            normalized_name = _normalize_partner_name(row["name"])
            if normalized_name:
                connection.execute(
                    """INSERT OR IGNORE INTO partner_name_aliases(
                        partner_id, normalized_name, display_name, source_message_id, source
                    ) VALUES (?, ?, ?, '', 'legacy')""",
                    (int(row["id"]), normalized_name, str(row["name"])),
                )


def get_categories() -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT key, name, emoji, color, sort_order FROM categories ORDER BY sort_order, name"
        ).fetchall()
    return [dict(row) for row in rows]


def get_category_keys() -> set[str]:
    return {item["key"] for item in get_categories()}


def create_category(item: dict[str, Any]) -> None:
    with _connect() as connection:
        connection.execute(
            "INSERT INTO categories(key, name, emoji, color, sort_order) VALUES (?, ?, ?, ?, ?)",
            (item["key"], item["name"], item["emoji"], item["color"], item["sort_order"]),
        )


def update_category(key: str, values: dict[str, Any]) -> bool:
    allowed = {name: value for name, value in values.items() if name in {"name", "emoji", "color", "sort_order"}}
    if not allowed:
        return False
    assignments = ", ".join(f"{name} = ?" for name in allowed)
    with _connect() as connection:
        cursor = connection.execute(
            f"UPDATE categories SET {assignments} WHERE key = ?",
            (*allowed.values(), key),
        )
        return cursor.rowcount > 0


def delete_category(key: str) -> bool:
    if key == "other":
        return False
    with _connect() as connection:
        used = connection.execute(
            "SELECT 1 FROM partner_category_links WHERE category_key = ? LIMIT 1", (key,)
        ).fetchone()
        if used:
            return False
        cursor = connection.execute("DELETE FROM categories WHERE key = ?", (key,))
        return cursor.rowcount > 0

def is_message_processed(message_id: int | str) -> bool:
    with _connect() as connection:
        row = connection.execute(
            "SELECT status FROM processed_messages WHERE message_id = ?",
            (str(message_id),),
        ).fetchone()
    return bool(row and row["status"] in {"done", "needs_ai"})


def mark_message_processing(message_id: int | str, channel_id: int | str) -> None:
    with _connect() as connection:
        connection.execute(
            """INSERT INTO processed_messages(message_id, channel_id, processed_at, result, status)
               VALUES (?, ?, ?, '{}', 'processing')
               ON CONFLICT(message_id) DO UPDATE SET channel_id=excluded.channel_id,
               processed_at=excluded.processed_at, status='processing', next_retry_at=''""",
            (str(message_id), str(channel_id), utc_now()),
        )


def mark_message_result(
    message_id: int | str,
    channel_id: int | str,
    result: dict[str, Any],
    status: str = "done",
) -> None:
    with _connect() as connection:
        connection.execute(
            """INSERT INTO processed_messages(message_id, channel_id, processed_at, result, status)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(message_id) DO UPDATE SET channel_id=excluded.channel_id,
               processed_at=excluded.processed_at, result=excluded.result, status=excluded.status,
               next_retry_at=''""",
            (str(message_id), str(channel_id), utc_now(), json.dumps(result, ensure_ascii=False), status),
        )


def _load_manual_fields(value: str | None) -> set[str]:
    try:
        result = json.loads(value or "[]")
        return set(result) if isinstance(result, list) else set()
    except json.JSONDecodeError:
        return set()


def replace_message_partners(
    message_id: int | str,
    channel_id: int | str,
    items: list[dict[str, Any]],
    message_status: str = "done",
    result_payload: dict[str, Any] | None = None,
    retry_delay_seconds: int = 0,
) -> tuple[int, list[int]]:
    message_key = str(message_id)
    channel_key = str(channel_id)
    created_count = 0
    partner_ids: list[int] = []
    timestamp = utc_now()

    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        valid_categories = {
            row["key"] for row in connection.execute("SELECT key FROM categories").fetchall()
        }
        old_rows = connection.execute(
            """SELECT partner_id FROM partner_sources WHERE message_id = ?
               UNION SELECT id AS partner_id FROM partners WHERE source_message_id = ?""",
            (message_key, message_key),
        ).fetchall()
        old_ids = {int(row["partner_id"]) for row in old_rows}
        connection.execute("DELETE FROM partner_sources WHERE message_id = ?", (message_key,))
        # Replacing an edited message only removes category links originating from that message.
        connection.execute(
            "DELETE FROM partner_category_links WHERE source_message_id = ? AND source = 'ai'",
            (message_key,),
        )
        # Do not delete the previous aliases while reprocessing an edited message.
        # They are useful for reconnecting a changed/expired invite to the same server.
        # Aliases are removed only when their source message is actually deleted.

        for item in items:
            guild_id = str(item.get("discord_guild_id") or "") or None
            invite_code = str(item.get("invite_code") or "") or None
            raw_categories = item.get("categories")
            if not isinstance(raw_categories, list):
                raw_categories = [item.get("category", "other")]
            item_categories: list[str] = []
            for raw_category in raw_categories:
                category_key = str(raw_category or "").strip().lower()
                if category_key in valid_categories and category_key not in item_categories:
                    item_categories.append(category_key)
            if not item_categories:
                fallback = str(item.get("category") or "other").strip().lower()
                item_categories = [fallback if fallback in valid_categories else "other"]
            primary_category = item_categories[0]

            existing = None
            if guild_id:
                existing = connection.execute(
                    "SELECT * FROM partners WHERE discord_guild_id = ? LIMIT 1", (guild_id,)
                ).fetchone()
            if existing is None and invite_code:
                existing = connection.execute(
                    "SELECT * FROM partners WHERE invite_code = ? ORDER BY id LIMIT 1", (invite_code,)
                ).fetchone()
            # When Discord cannot resolve an expired invite, match against the
            # canonical name and names extracted from earlier partner posts.
            # Exact normalized aliases are safer than fuzzy matching unrelated servers.
            if existing is None:
                alias_names = {
                    value for value in (
                        _normalize_partner_name(item.get("name")),
                        _normalize_partner_name(item.get("source_name")),
                    ) if value
                }
                for normalized_name in sorted(alias_names):
                    alias_rows = connection.execute(
                        """SELECT p.* FROM partner_name_aliases a
                           JOIN partners p ON p.id = a.partner_id
                           WHERE a.normalized_name = ? AND p.status != 'deleted'
                           ORDER BY (p.discord_guild_id IS NOT NULL) DESC, p.updated_at DESC""",
                        (normalized_name,),
                    ).fetchall()
                    if guild_id:
                        existing = next(
                            (candidate for candidate in alias_rows
                             if not candidate["discord_guild_id"] or str(candidate["discord_guild_id"]) == guild_id),
                            None,
                        )
                    else:
                        existing = alias_rows[0] if alias_rows else None
                    if existing is not None:
                        break

                # Invite links can be changed or expire, and advertisements may use
                # slightly different spacing/punctuation. Use conservative fuzzy name
                # matching only when there is one clearly stronger candidate and no
                # conflicting Discord guild ID. This is a fallback, never the primary key.
                if existing is None and alias_names:
                    incoming_names = sorted(alias_names)
                    alias_rows = connection.execute(
                        """SELECT p.*, a.normalized_name AS alias_normalized_name
                           FROM partner_name_aliases a
                           JOIN partners p ON p.id = a.partner_id
                           WHERE p.status != 'deleted'"""
                    ).fetchall()
                    scores: dict[int, tuple[float, sqlite3.Row]] = {}
                    for candidate in alias_rows:
                        candidate_guild = str(candidate["discord_guild_id"] or "")
                        if guild_id and candidate_guild and candidate_guild != guild_id:
                            continue
                        candidate_name = str(candidate["alias_normalized_name"] or "")
                        if len(candidate_name) < 8:
                            continue
                        score = max(
                            SequenceMatcher(None, incoming_name, candidate_name).ratio()
                            for incoming_name in incoming_names
                        )
                        candidate_id = int(candidate["id"])
                        previous = scores.get(candidate_id)
                        if previous is None or score > previous[0]:
                            scores[candidate_id] = (score, candidate)
                    ranked = sorted(scores.values(), key=lambda value: value[0], reverse=True)
                    if ranked and ranked[0][0] >= 0.94:
                        second_score = ranked[1][0] if len(ranked) > 1 else 0.0
                        if ranked[0][0] - second_score >= 0.035:
                            existing = ranked[0][1]

            incoming = {
                "name": str(item.get("name") or "Ismeretlen közösség")[:100],
                "description": str(item.get("description") or "")[:1200],
                "category": primary_category,
                "tags": json.dumps(item.get("tags", [])[:5], ensure_ascii=False),
                "invite_code": invite_code,
                "invite_url": str(item.get("invite_url") or "") or None,
                "discord_guild_id": guild_id,
                "icon_url": str(item.get("icon_url") or "") or None,
                "member_count": item.get("member_count"),
                "online_count": item.get("online_count"),
                "minecraft_version": str(item.get("minecraft_version") or "")[:80] or None,
                "minecraft_players": str(item.get("minecraft_players") or "")[:40] or None,
                "server_status": str(item.get("server_status") or "")[:120] or None,
                "server_address": str(item.get("server_address") or "")[:180] or None,
                "platform": str(item.get("platform") or "")[:40] or None,
                "website_url": str(item.get("website_url") or "")[:300] or None,
                "confidence": float(item.get("confidence", 0.0)),
                "link_status": "valid" if item.get("link_valid") is True else ("expired" if item.get("link_valid") is False else "unknown"),
            }

            if existing is None:
                cursor = connection.execute(
                    """INSERT INTO partners(
                        name, description, category, tags, invite_code, invite_url,
                        discord_guild_id, icon_url, member_count, online_count,
                        minecraft_version, minecraft_players, server_status, server_address, platform, website_url,
                        source_message_id, source_channel_id, status, manual_override,
                        confidence, created_at, updated_at, manual_fields, link_status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, '[]', ?)""",
                    (
                        incoming["name"], incoming["description"], incoming["category"], incoming["tags"],
                        incoming["invite_code"], incoming["invite_url"], incoming["discord_guild_id"],
                        incoming["icon_url"], incoming["member_count"], incoming["online_count"],
                        incoming["minecraft_version"], incoming["minecraft_players"], incoming["server_status"],
                        incoming["server_address"], incoming["platform"], incoming["website_url"],
                        message_key, channel_key,
                        "expired_link" if item.get("link_valid") is False else "active",
                        incoming["confidence"], timestamp, timestamp, incoming["link_status"],
                    ),
                )
                partner_id = int(cursor.lastrowid)
                created_count += 1
                manual_fields: set[str] = set()
            else:
                partner_id = int(existing["id"])
                manual_fields = _load_manual_fields(existing["manual_fields"])
                update_fields = {
                    "name": incoming["name"],
                    "description": incoming["description"],
                    "category": incoming["category"],
                    "tags": incoming["tags"],
                    "invite_code": incoming["invite_code"],
                    "invite_url": incoming["invite_url"],
                    "discord_guild_id": incoming["discord_guild_id"],
                    "icon_url": incoming["icon_url"],
                    "member_count": incoming["member_count"],
                    "online_count": incoming["online_count"],
                    "minecraft_version": incoming["minecraft_version"],
                    "minecraft_players": incoming["minecraft_players"],
                    "server_status": incoming["server_status"],
                    "server_address": incoming["server_address"],
                    "platform": incoming["platform"],
                    "website_url": incoming["website_url"],
                    "confidence": incoming["confidence"],
                    "link_status": incoming["link_status"],
                }
                # Never replace good server metadata with empty/failed invite data.
                # This is especially important when a second post contains an expired
                # invite for a server whose first post had a valid invite.
                for field in (
                    "discord_guild_id", "icon_url", "member_count", "online_count",
                    "minecraft_version", "minecraft_players", "server_status", "server_address", "platform", "website_url",
                ):
                    if incoming[field] in (None, "") and existing[field] not in (None, ""):
                        update_fields.pop(field, None)
                incoming_link_valid = item.get("link_valid") is True
                incoming_link_expired = item.get("link_valid") is False
                existing_link_valid = existing["link_status"] == "valid"
                if existing_link_valid and not incoming_link_valid:
                    for field in ("invite_code", "invite_url", "link_status"):
                        update_fields.pop(field, None)
                if item.get("link_valid") is None:
                    update_fields.pop("link_status", None)
                if incoming_link_valid and not existing_link_valid:
                    # The newly valid invite is the better public join target.
                    update_fields["invite_code"] = incoming["invite_code"]
                    update_fields["invite_url"] = incoming["invite_url"]
                    update_fields["link_status"] = "valid"
                # Manual category choices are protected from later AI reprocessing.
                if "category" in manual_fields or "categories" in manual_fields:
                    update_fields.pop("category", None)
                update_fields = {key: value for key, value in update_fields.items() if key not in manual_fields}
                assignments = [f"{key} = ?" for key in update_fields]
                values: list[Any] = list(update_fields.values())
                if "status" not in manual_fields:
                    assignments.append("status = ?")
                    values.append(
                        "expired_link" if (incoming_link_expired and not existing_link_valid) else "active"
                    )
                assignments.extend(["source_message_id = ?", "source_channel_id = ?", "updated_at = ?"])
                values.extend([message_key, channel_key, timestamp, partner_id])
                connection.execute(
                    f"UPDATE partners SET {', '.join(assignments)} WHERE id = ?",
                    values,
                )

            # Source-derived categories are additive. Legacy categories remain until
            # the entire historical backfill succeeds, so a partial sync cannot hide
            # a category whose source message has not been reached yet.
            for category_key in item_categories:
                connection.execute(
                    """INSERT OR IGNORE INTO partner_category_links(
                        partner_id, category_key, source_message_id, source
                    ) VALUES (?, ?, ?, 'ai')""",
                    (partner_id, category_key, message_key),
                )

            alias_values = [item.get("name"), item.get("source_name")]
            for display_name in alias_values:
                display_name = str(display_name or "").strip()[:100]
                normalized_alias = _normalize_partner_name(display_name)
                if normalized_alias:
                    connection.execute(
                        """INSERT OR IGNORE INTO partner_name_aliases(
                            partner_id, normalized_name, display_name, source_message_id, source
                        ) VALUES (?, ?, ?, ?, 'message')""",
                        (partner_id, normalized_alias, display_name, message_key),
                    )

            connection.execute(
                "INSERT OR IGNORE INTO partner_sources(partner_id, message_id, channel_id, created_at) VALUES (?, ?, ?, ?)",
                (partner_id, message_key, channel_key, timestamp),
            )
            partner_ids.append(partner_id)

        retained = set(partner_ids)
        for old_id in old_ids - retained:
            # The edited message may have been only one of several posts for this
            # partner. Point the canonical source fields at another still-live post;
            # otherwise the next reconciliation could inspect the wrong channel.
            remaining = connection.execute(
                """SELECT message_id, channel_id FROM partner_sources
                   WHERE partner_id = ? ORDER BY created_at DESC LIMIT 1""",
                (old_id,),
            ).fetchone()
            if remaining:
                connection.execute(
                    """UPDATE partners SET source_message_id = ?, source_channel_id = ?, updated_at = ?
                       WHERE id = ?""",
                    (remaining["message_id"], remaining["channel_id"], timestamp, old_id),
                )
            else:
                old_partner = connection.execute(
                    "SELECT manual_fields FROM partners WHERE id = ?", (old_id,)
                ).fetchone()
                old_manual_fields = _load_manual_fields(old_partner["manual_fields"] if old_partner else "[]")
                old_manual_fields.discard("status")
                connection.execute(
                    """UPDATE partners SET status = 'deleted', source_message_id = NULL,
                       source_channel_id = NULL, manual_fields = ?, manual_override = ?, updated_at = ?
                       WHERE id = ?""",
                    (json.dumps(sorted(old_manual_fields), ensure_ascii=False), 1 if old_manual_fields else 0, timestamp, old_id),
                )

        for partner_id in set(partner_ids):
            latest = connection.execute(
                "SELECT message_id, channel_id FROM partner_sources WHERE partner_id = ? ORDER BY created_at DESC LIMIT 1",
                (partner_id,),
            ).fetchone()
            if latest:
                connection.execute(
                    "UPDATE partners SET source_message_id = ?, source_channel_id = ? WHERE id = ?",
                    (latest["message_id"], latest["channel_id"], partner_id),
                )

        final_status = message_status if message_status in {"done", "needs_ai"} else "done"
        payload = dict(result_payload or {})
        payload["partner_ids"] = partner_ids
        try:
            retry_at = (datetime.now(timezone.utc) + timedelta(seconds=max(30, int(retry_delay_seconds)))).isoformat() if final_status == "needs_ai" else ""
        except (TypeError, ValueError):
            retry_at = (datetime.now(timezone.utc) + timedelta(seconds=90)).isoformat() if final_status == "needs_ai" else ""
        connection.execute(
            """INSERT INTO processed_messages(message_id, channel_id, processed_at, result, status, next_retry_at, attempts)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(message_id) DO UPDATE SET channel_id=excluded.channel_id,
               processed_at=excluded.processed_at, result=excluded.result, status=excluded.status,
               next_retry_at=excluded.next_retry_at,
               attempts=CASE WHEN excluded.status = 'needs_ai' THEN processed_messages.attempts + 1 ELSE processed_messages.attempts END""",
            (message_key, channel_key, timestamp, json.dumps(payload, ensure_ascii=False), final_status, retry_at, 1 if final_status == "needs_ai" else 0),
        )

    return created_count, partner_ids

def get_pending_ai_messages(limit: int = 1) -> list[dict[str, Any]]:
    now = utc_now()
    with _connect() as connection:
        rows = connection.execute(
            "SELECT message_id, channel_id, attempts, next_retry_at FROM processed_messages "
            "WHERE status = 'needs_ai' AND (next_retry_at = '' OR next_retry_at <= ?) "
            "ORDER BY next_retry_at, processed_at LIMIT ?",
            (now, max(1, min(int(limit), 10))),
        ).fetchall()
    return [dict(row) for row in rows]


def defer_ai_retry(message_id: int | str, channel_id: int | str, reason: str, delay_seconds: int = 120) -> None:
    retry_at = (datetime.now(timezone.utc) + timedelta(seconds=max(30, int(delay_seconds)))).isoformat()
    with _connect() as connection:
        connection.execute(
            "UPDATE processed_messages SET status = 'needs_ai', result = ?, next_retry_at = ?, processed_at = ?, attempts = attempts + 1 WHERE message_id = ?",
            (json.dumps({"reason": reason[:240], "ai_deferred": True}, ensure_ascii=False), retry_at, utc_now(), str(message_id)),
        )


def _remove_message_source_in_connection(
    connection: sqlite3.Connection,
    message_key: str,
    timestamp: str,
) -> list[int]:
    """Remove one Discord post as a source, retaining servers with another live ad."""
    rows = connection.execute(
        """SELECT partner_id FROM partner_sources WHERE message_id = ?
           UNION SELECT id AS partner_id FROM partners WHERE source_message_id = ?""",
        (message_key, message_key),
    ).fetchall()
    affected = [int(row["partner_id"]) for row in rows]

    connection.execute("DELETE FROM partner_sources WHERE message_id = ?", (message_key,))
    connection.execute(
        "DELETE FROM partner_category_links WHERE source_message_id = ? AND source = 'ai'",
        (message_key,),
    )
    connection.execute(
        "DELETE FROM partner_name_aliases WHERE source_message_id = ? AND source = 'message'",
        (message_key,),
    )

    for partner_id in affected:
        remaining = connection.execute(
            """SELECT message_id, channel_id FROM partner_sources
               WHERE partner_id = ? ORDER BY created_at DESC LIMIT 1""",
            (partner_id,),
        ).fetchone()
        if remaining:
            state_row = connection.execute(
                "SELECT status, manual_fields, link_status FROM partners WHERE id = ?", (partner_id,)
            ).fetchone()
            manual_fields = _load_manual_fields(state_row["manual_fields"] if state_row else "[]")
            restore_status = None
            if state_row and state_row["status"] == "deleted" and "status" not in manual_fields:
                restore_status = "expired_link" if state_row["link_status"] == "expired" else "active"
            if restore_status:
                connection.execute(
                    """UPDATE partners SET source_message_id = ?, source_channel_id = ?,
                       status = ?, updated_at = ? WHERE id = ?""",
                    (remaining["message_id"], remaining["channel_id"], restore_status, timestamp, partner_id),
                )
            else:
                connection.execute(
                    """UPDATE partners SET source_message_id = ?, source_channel_id = ?, updated_at = ?
                       WHERE id = ?""",
                    (remaining["message_id"], remaining["channel_id"], timestamp, partner_id),
                )
        else:
            # A source deletion is authoritative. A previous manual hide/delete must
            # not keep a partner card alive after its last Discord advertisement vanished.
            row = connection.execute(
                "SELECT manual_fields FROM partners WHERE id = ?", (partner_id,)
            ).fetchone()
            manual_fields = _load_manual_fields(row["manual_fields"] if row else "[]")
            manual_fields.discard("status")
            connection.execute(
                """UPDATE partners SET status = 'deleted', source_message_id = NULL,
                   source_channel_id = NULL, manual_fields = ?, manual_override = ?, updated_at = ?
                   WHERE id = ?""",
                (json.dumps(sorted(manual_fields), ensure_ascii=False), 1 if manual_fields else 0, timestamp, partner_id),
            )

    connection.execute(
        "UPDATE processed_messages SET status = 'deleted', processed_at = ?, next_retry_at = '' WHERE message_id = ?",
        (timestamp, message_key),
    )
    return affected


def remove_message_sources(message_ids: list[int | str]) -> dict[str, int]:
    """Atomically remove multiple deleted Discord posts and return affected counts."""
    keys = list(dict.fromkeys(str(value).strip() for value in message_ids if str(value).strip()))
    if not keys:
        return {"messages": 0, "partners": 0}
    timestamp = utc_now()
    affected: set[int] = set()
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        for message_key in keys:
            affected.update(_remove_message_source_in_connection(connection, message_key, timestamp))
    return {"messages": len(keys), "partners": len(affected)}


def remove_message_source(message_id: int | str) -> list[int]:
    message_key = str(message_id)
    timestamp = utc_now()
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        affected = _remove_message_source_in_connection(connection, message_key, timestamp)
    return affected


def get_channel_partner_source_message_ids(channel_id: int | str) -> list[str]:
    """Return only message IDs that currently support a partner in this channel."""
    channel_key = str(channel_id)
    with _connect() as connection:
        rows = connection.execute(
            """SELECT message_id FROM partner_sources WHERE channel_id = ?
               UNION SELECT source_message_id AS message_id FROM partners
               WHERE source_channel_id = ? AND source_message_id IS NOT NULL AND source_message_id != ''""",
            (channel_key, channel_key),
        ).fetchall()
    return [str(row["message_id"]) for row in rows if row["message_id"]]


def reconcile_missing_channel_sources(
    channel_id: int | str,
    candidate_message_ids: list[int | str],
    seen_message_ids: list[int | str] | set[int | str],
) -> dict[str, int]:
    """Prune only previously tracked source posts absent from a complete Discord history scan."""
    candidates = {str(value).strip() for value in candidate_message_ids if str(value).strip()}
    seen = {str(value).strip() for value in seen_message_ids if str(value).strip()}
    missing = sorted(candidates - seen)
    if not missing:
        return {"messages": 0, "partners": 0}

    timestamp = utc_now()
    affected: set[int] = set()
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        for message_key in missing:
            affected.update(_remove_message_source_in_connection(connection, message_key, timestamp))
    return {"messages": len(missing), "partners": len(affected)}


def record_source_cleanup_result(removed_messages: int, checked_channels: int, failed_channels: int = 0) -> None:
    timestamp = utc_now()
    values = {
        "source_cleanup_last_at": timestamp,
        "source_cleanup_last_removed": str(max(0, int(removed_messages))),
        "source_cleanup_last_checked_channels": str(max(0, int(checked_channels))),
        "source_cleanup_last_failed_channels": str(max(0, int(failed_channels))),
    }
    with _connect() as connection:
        for key, value in values.items():
            connection.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

def get_partner(partner_id: int) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute("SELECT * FROM partners WHERE id = ?", (partner_id,)).fetchone()
        return _partner_row(row, connection) if row else None

def _partner_row(row: sqlite3.Row, connection: sqlite3.Connection | None = None) -> dict[str, Any]:
    item = dict(row)
    try:
        item["tags"] = json.loads(item.get("tags") or "[]")
    except json.JSONDecodeError:
        item["tags"] = []
    item["manual_fields"] = sorted(_load_manual_fields(item.get("manual_fields")))
    item["manual_override"] = bool(item.get("manual_override"))
    if connection is not None:
        category_rows = connection.execute(
            """SELECT DISTINCT c.key FROM partner_category_links pcl
               JOIN categories c ON c.key = pcl.category_key
               WHERE pcl.partner_id = ? ORDER BY c.sort_order, c.name""",
            (item["id"],),
        ).fetchall()
        manual_category_rows = connection.execute(
            """SELECT DISTINCT c.key FROM partner_category_links pcl
               JOIN categories c ON c.key = pcl.category_key
               WHERE pcl.partner_id = ? AND pcl.source = 'manual'
               ORDER BY c.sort_order, c.name""",
            (item["id"],),
        ).fetchall()
    else:
        with _connect() as own_connection:
            category_rows = own_connection.execute(
                """SELECT DISTINCT c.key FROM partner_category_links pcl
                   JOIN categories c ON c.key = pcl.category_key
                   WHERE pcl.partner_id = ? ORDER BY c.sort_order, c.name""",
                (item["id"],),
            ).fetchall()
            manual_category_rows = own_connection.execute(
                """SELECT DISTINCT c.key FROM partner_category_links pcl
                   JOIN categories c ON c.key = pcl.category_key
                   WHERE pcl.partner_id = ? AND pcl.source = 'manual'
                   ORDER BY c.sort_order, c.name""",
                (item["id"],),
            ).fetchall()
    item["categories"] = [category_row["key"] for category_row in category_rows]
    item["manual_categories"] = [category_row["key"] for category_row in manual_category_rows]
    if not item["categories"]:
        item["categories"] = [item.get("category") or "other"]
    if item.get("category") not in item["categories"]:
        item["category"] = item["categories"][0]
    return item

def list_partners(
    include_all: bool = False,
    include_expired: bool = False,
    category: str | None = None,
    query: str | None = None,
    sort: str = "newest",
) -> list[dict[str, Any]]:
    conditions: list[str] = []
    parameters: list[Any] = []
    if not include_all:
        if include_expired:
            conditions.append("status IN ('active', 'expired_link')")
        else:
            conditions.append("status = 'active'")
    if category:
        conditions.append(
            "EXISTS (SELECT 1 FROM partner_category_links pcl WHERE pcl.partner_id = partners.id AND pcl.category_key = ?)"
        )
        parameters.append(category)
    if query:
        needle = f"%{query.lower()}%"
        conditions.append(
            "(lower(name) LIKE ? OR lower(description) LIKE ? OR lower(tags) LIKE ? "
            "OR lower(COALESCE(minecraft_version, '')) LIKE ? "
            "OR lower(COALESCE(minecraft_players, '')) LIKE ? "
            "OR lower(COALESCE(server_status, '')) LIKE ? "
            "OR lower(COALESCE(server_address, '')) LIKE ? "
            "OR lower(COALESCE(platform, '')) LIKE ?)"
        )
        parameters.extend([needle] * 8)
    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    order_sql = {
        "name": "name COLLATE NOCASE ASC",
        "members": "COALESCE(member_count, 0) DESC, name COLLATE NOCASE ASC",
        "newest": "created_at DESC",
    }.get(sort, "created_at DESC")
    with _connect() as connection:
        rows = connection.execute(
            f"SELECT * FROM partners {where_sql} ORDER BY {order_sql}", parameters
        ).fetchall()
        return [_partner_row(row, connection) for row in rows]

def update_partner(partner_id: int, values: dict[str, Any]) -> dict[str, Any] | None:
    current = get_partner(partner_id)
    if current is None:
        return None
    manual_fields = set(current["manual_fields"])
    normalized: dict[str, Any] = {}
    category_values: list[str] | None = None
    if "categories" in values:
        raw_categories = values.get("categories")
        if isinstance(raw_categories, list):
            valid_keys = get_category_keys()
            category_values = list(dict.fromkeys(
                str(value).strip().lower() for value in raw_categories
                if str(value).strip().lower() in valid_keys
            ))
            if not category_values:
                return current
            manual_fields.update({"category", "categories"})
    elif "category" in values:
        category_value = str(values["category"]).strip().lower()
        if category_value not in get_category_keys():
            return current
        category_values = [category_value]
        manual_fields.update({"category", "categories"})

    for key, value in values.items():
        if key in {"category", "categories"}:
            continue
        if key == "tags":
            normalized[key] = json.dumps(value, ensure_ascii=False)
        elif key in {"name", "description", "status"}:
            normalized[key] = value
        elif key in {"minecraft_version", "minecraft_players", "server_status", "server_address", "platform", "website_url"}:
            normalized[key] = str(value).strip()[:300] if value is not None else None
        else:
            continue
        manual_fields.add(key)

    if category_values:
        normalized["category"] = category_values[0]
    if not normalized and not category_values:
        return current

    normalized["manual_fields"] = json.dumps(sorted(manual_fields), ensure_ascii=False)
    normalized["manual_override"] = 1 if manual_fields else 0
    normalized["updated_at"] = utc_now()
    if normalized.get("status") == "active" and current.get("link_status") == "expired":
        normalized["status"] = "expired_link"
    assignments = ", ".join(f"{key} = ?" for key in normalized)
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        if normalized:
            connection.execute(
                f"UPDATE partners SET {assignments} WHERE id = ?",
                (*normalized.values(), partner_id),
            )
        if category_values is not None:
            # Replace only the admin's manual category selection. Keep the categories
            # independently collected from Discord source messages intact.
            connection.execute(
                "DELETE FROM partner_category_links WHERE partner_id = ? AND source = 'manual'",
                (partner_id,),
            )
            for category_key in category_values:
                connection.execute(
                    """INSERT OR IGNORE INTO partner_category_links(
                        partner_id, category_key, source_message_id, source
                    ) VALUES (?, ?, '', 'manual')""",
                    (partner_id, category_key),
                )
    return get_partner(partner_id)

def set_partner_status(partner_id: int, visible: bool) -> dict[str, Any] | None:
    current = get_partner(partner_id)
    if current is None:
        return None
    target = "active" if visible else "hidden"
    if visible and current.get("link_status") == "expired":
        target = "expired_link"
    return update_partner(partner_id, {"status": target})


def set_partner_category(partner_id: int, category: str) -> dict[str, Any] | None:
    return update_partner(partner_id, {"category": category})


def update_invite_data(partner_id: int, invite_data: dict[str, Any]) -> None:
    valid = bool(invite_data.get("valid"))
    timestamp = utc_now()
    with _connect() as connection:
        row = connection.execute("SELECT manual_fields FROM partners WHERE id = ?", (partner_id,)).fetchone()
        if not row:
            return
        manual_fields = _load_manual_fields(row["manual_fields"])
        assignments = [
            "link_status = ?", "member_count = ?", "online_count = ?", "updated_at = ?"
        ]
        values: list[Any] = [
            "valid" if valid else "expired",
            invite_data.get("member_count"),
            invite_data.get("online_count"),
            timestamp,
        ]
        if invite_data.get("guild_id") and "discord_guild_id" not in manual_fields:
            assignments.append("discord_guild_id = ?")
            values.append(str(invite_data["guild_id"]))
        if invite_data.get("name") and "name" not in manual_fields:
            assignments.append("name = ?")
            values.append(str(invite_data["name"])[:100])
        if invite_data.get("icon_url") and "icon_url" not in manual_fields:
            assignments.append("icon_url = ?")
            values.append(invite_data["icon_url"])
        if "status" not in manual_fields:
            assignments.append("status = ?")
            values.append("active" if valid else "expired_link")
        values.append(partner_id)
        connection.execute(f"UPDATE partners SET {', '.join(assignments)} WHERE id = ?", values)


def get_refresh_targets() -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT id, invite_code FROM partners WHERE invite_code IS NOT NULL AND invite_code != '' AND status != 'deleted'"
        ).fetchall()
    return [dict(row) for row in rows]


def get_setting(key: str, default: str = "") -> str:
    with _connect() as connection:
        row = connection.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return str(row["value"]) if row else default


def set_setting(key: str, value: str) -> None:
    with _connect() as connection:
        connection.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def public_categories() -> list[dict[str, Any]]:
    categories = get_categories()
    show_expired = get_setting("show_expired_links", "1") == "1"
    with _connect() as connection:
        for category in categories:
            row = connection.execute(
                """SELECT COUNT(DISTINCT p.id) AS amount
                   FROM partners p
                   JOIN partner_category_links pcl ON pcl.partner_id = p.id
                   WHERE pcl.category_key = ? AND """
                + ("p.status IN ('active', 'expired_link')" if show_expired else "p.status = 'active'"),
                (category["key"],),
            ).fetchone()
            category["count"] = int(row["amount"])
    return categories

def get_stats() -> dict[str, Any]:
    categories = public_categories()
    show_expired = get_setting("show_expired_links", "1") == "1"
    with _connect() as connection:
        total_count = connection.execute(
            "SELECT COUNT(*) AS amount FROM partners WHERE "
            + ("status IN ('active', 'expired_link')" if show_expired else "status = 'active'")
        ).fetchone()["amount"]
        expired_count = connection.execute("SELECT COUNT(*) AS amount FROM partners WHERE link_status = 'expired' AND status != 'deleted'").fetchone()["amount"]
        hidden_count = connection.execute("SELECT COUNT(*) AS amount FROM partners WHERE status = 'hidden'").fetchone()["amount"]
        deleted_count = connection.execute("SELECT COUNT(*) AS amount FROM partners WHERE status = 'deleted'").fetchone()["amount"]
        failed_count = connection.execute("SELECT COUNT(*) AS amount FROM processed_messages WHERE status = 'failed'").fetchone()["amount"]
    return {
        "total": int(total_count),
        "expired": int(expired_count),
        "hidden": int(hidden_count),
        "deleted": int(deleted_count),
        "failed_messages": int(failed_count),
        "categories": categories,
    }

def get_pending_ai_details(limit: int = 100) -> list[dict[str, Any]]:
    """Return messages saved with local fallbacks while waiting for Groq quota."""
    with _connect() as connection:
        rows = connection.execute(
            "SELECT message_id, channel_id, processed_at, next_retry_at, attempts, result "
            "FROM processed_messages WHERE status = 'needs_ai' ORDER BY next_retry_at, processed_at LIMIT ?",
            (max(1, min(int(limit), 500)),),
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        try:
            details = json.loads(row["result"] or "{}")
        except json.JSONDecodeError:
            details = {}
        result.append({
            "message_id": row["message_id"],
            "channel_id": row["channel_id"],
            "processed_at": row["processed_at"],
            "next_retry_at": row["next_retry_at"],
            "attempts": int(row["attempts"] or 0),
            "reason": str(details.get("ai_reason") or details.get("reason") or "A helyi mentés sikerült; a Groq AI későbbi újrapróbálásra vár.")[:300],
        })
    return result


def get_failed_messages(limit: int = 100) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT message_id, channel_id, processed_at, result FROM processed_messages WHERE status = 'failed' ORDER BY processed_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        try:
            details = json.loads(row["result"] or "{}")
        except json.JSONDecodeError:
            details = {}
        result.append({
            "message_id": row["message_id"],
            "channel_id": row["channel_id"],
            "processed_at": row["processed_at"],
            "reason": str(details.get("reason", "Ismeretlen hiba"))[:300],
        })
    return result


def finalize_category_migration() -> int:
    """Drop legacy single-category links only after a complete successful resync."""
    with _connect() as connection:
        cursor = connection.execute(
            "DELETE FROM partner_category_links WHERE source = 'legacy'"
        )
        connection.execute(
            "INSERT INTO settings(key, value) VALUES ('category_migration_completed_at', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (utc_now(),),
        )
        return int(cursor.rowcount)


def request_resync() -> str:
    value = utc_now()
    with _connect() as connection:
        connection.execute(
            "INSERT INTO settings(key, value) VALUES ('resync_requested_at', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (value,),
        )
        connection.execute(
            """UPDATE sync_state SET status = 'queued', force_reprocess = 1,
               requested_at = ?, message = 'Szinkronizálási kérés várakozik a botra.', updated_at = ?
               WHERE id = 1""",
            (value, value),
        )
    return value


def get_resync_request() -> str:
    return get_setting("resync_requested_at", "")


def update_sync_status(**values: Any) -> None:
    """Persist sync progress so the admin page can show real status after reloads."""
    allowed = {
        "status", "force_reprocess", "scanned", "processed", "created", "failed", "deferred",
        "current_channel_id", "message", "requested_at", "started_at", "updated_at", "finished_at",
    }
    cleaned = {key: value for key, value in values.items() if key in allowed}
    if not cleaned:
        return
    cleaned["updated_at"] = utc_now()
    assignments = ", ".join(f"{key} = ?" for key in cleaned)
    with _connect() as connection:
        connection.execute(
            f"UPDATE sync_state SET {assignments} WHERE id = 1",
            tuple(cleaned.values()),
        )


def get_sync_status() -> dict[str, Any]:
    with _connect() as connection:
        row = connection.execute("SELECT * FROM sync_state WHERE id = 1").fetchone()
    if not row:
        return {
            "status": "idle", "force_reprocess": False, "scanned": 0,
            "processed": 0, "created": 0, "failed": 0, "deferred": 0, "pending_ai": 0,
            "current_channel_id": "", "message": "Még nem indult szinkronizálás.",
            "requested_at": "", "started_at": "", "updated_at": "", "finished_at": "",
        }
    result = dict(row)
    result["force_reprocess"] = bool(result.get("force_reprocess"))
    with _connect() as connection:
        pending_row = connection.execute(
            "SELECT COUNT(*) AS amount FROM processed_messages WHERE status IN ('needs_reprocess', 'processing', 'failed')"
        ).fetchone()
        ai_row = connection.execute(
            "SELECT COUNT(*) AS amount FROM processed_messages WHERE status = 'needs_ai'"
        ).fetchone()
    result["pending_messages"] = int(pending_row["amount"])
    result["pending_ai"] = int(ai_row["amount"])
    bridge = get_bridge_status()
    result.update({
        "bridge_enabled": bool(settings.bot_bridge_token),
        "bridge_transport_online": bridge["transport_online"],
        "bridge_discord_connected": bridge["discord_connected"],
        "bridge_last_seen_at": bridge["last_seen_at"],
        "bridge_last_seen_seconds_ago": bridge.get("last_seen_seconds_ago"),
        "bridge_bot_user": bridge["bot_user"],
        "bridge_guild_name": bridge["guild_name"],
        "bridge_pending_commands": get_pending_bridge_command_count(),
    })
    if settings.bot_bridge_token:
        result["bot_last_heartbeat"] = bridge["last_seen_at"]
        result["bot_online"] = bool(bridge["transport_online"] and bridge["discord_connected"])
        try:
            result["pending_ai"] = int(get_setting("bridge_pending_ai_count", str(result["pending_ai"])))
            result["pending_messages"] = int(get_setting("bridge_pending_messages_count", str(result["pending_messages"])))
        except (TypeError, ValueError):
            pass
    else:
        result["bot_last_heartbeat"] = get_setting("bot_last_heartbeat", "")
        result["bot_online"] = False
        try:
            heartbeat = datetime.fromisoformat(result["bot_last_heartbeat"])
            result["bot_online"] = (datetime.now(timezone.utc) - heartbeat.astimezone(timezone.utc)).total_seconds() <= 120
        except (TypeError, ValueError):
            pass
    try:
        result["source_cleanup_last_removed"] = int(get_setting("source_cleanup_last_removed", "0"))
    except (TypeError, ValueError):
        result["source_cleanup_last_removed"] = 0
    result["source_cleanup_last_at"] = get_setting("source_cleanup_last_at", "")
    try:
        result["source_cleanup_last_checked_channels"] = int(get_setting("source_cleanup_last_checked_channels", "0"))
    except (TypeError, ValueError):
        result["source_cleanup_last_checked_channels"] = 0
    try:
        result["source_cleanup_last_failed_channels"] = int(get_setting("source_cleanup_last_failed_channels", "0"))
    except (TypeError, ValueError):
        result["source_cleanup_last_failed_channels"] = 0
    return result


def get_bridge_status() -> dict[str, Any]:
    with _connect() as connection:
        row = connection.execute("SELECT * FROM bot_bridge_state WHERE id = 1").fetchone()
    if not row:
        return {
            "transport_online": False, "discord_connected": False, "last_seen_at": "",
            "last_seen_seconds_ago": None,
            "bot_user": "", "guild_name": "", "instance_id": "", "guild_count": 0,
        }
    result = dict(row)
    last_seen = str(result.get("last_seen_at") or "")
    online = False
    last_seen_seconds_ago: float | None = None
    try:
        heartbeat = datetime.fromisoformat(last_seen)
        if heartbeat.tzinfo is None:
            heartbeat = heartbeat.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - heartbeat.astimezone(timezone.utc)).total_seconds()
        # Allow clock skew up to 30 seconds, but never treat a future timestamp
        # as an indefinitely fresh heartbeat. The threshold follows the configured
        # heartbeat interval to avoid false-offline status on slower connections.
        last_seen_seconds_ago = round(max(0.0, age), 1)
        online_threshold = max(75, int(settings.bot_bridge_interval) * 3 + 15)
        online = -30 <= age <= online_threshold
    except (TypeError, ValueError):
        pass
    return {
        "transport_online": online,
        "discord_connected": bool(result.get("discord_connected")) if online else False,
        "last_seen_at": last_seen,
        "last_seen_seconds_ago": last_seen_seconds_ago,
        "bot_user": str(result.get("bot_user") or ""),
        "guild_name": str(result.get("guild_name") or ""),
        "instance_id": str(result.get("instance_id") or ""),
        "guild_count": int(result.get("guild_count") or 0),
        "last_snapshot_at": str(result.get("last_snapshot_at") or ""),
    }


def record_bridge_heartbeat(bot_info: dict[str, Any], sync_info: dict[str, Any]) -> None:
    now = utc_now()
    allowed_sync = {
        "status", "force_reprocess", "scanned", "processed", "created", "failed", "deferred",
        "current_channel_id", "message", "requested_at", "started_at", "updated_at", "finished_at",
    }
    sync_values = {key: value for key, value in sync_info.items() if key in allowed_sync}
    sync_values["updated_at"] = now
    with _connect() as connection:
        connection.execute(
            """UPDATE bot_bridge_state SET instance_id = ?, bot_user = ?, bot_user_id = ?,
               guild_name = ?, guild_count = ?, discord_connected = ?, last_seen_at = ?,
               last_snapshot_at = ?, updated_at = ? WHERE id = 1""",
            (
                str(bot_info.get("instance_id") or "")[:120],
                str(bot_info.get("user") or "")[:120],
                str(bot_info.get("user_id") or "")[:32],
                str(bot_info.get("guild_name") or "")[:120],
                max(0, min(int(bot_info.get("guild_count") or 0), 10000)),
                1 if bot_info.get("discord_connected") else 0,
                now,
                now,
                now,
            ),
        )
        connection.execute(
            "INSERT INTO settings(key, value) VALUES ('bot_last_heartbeat', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (now,)
        )
        for source_key, setting_key in (("pending_ai", "bridge_pending_ai_count"), ("pending_messages", "bridge_pending_messages_count")):
            if source_key in sync_info:
                try:
                    count_value = str(max(0, min(int(sync_info[source_key]), 1000000)))
                except (TypeError, ValueError):
                    count_value = "0"
                connection.execute(
                    "INSERT INTO settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (setting_key, count_value),
                )
        for source_key, setting_key in (
            ("source_cleanup_last_at", "source_cleanup_last_at"),
            ("source_cleanup_last_removed", "source_cleanup_last_removed"),
            ("source_cleanup_last_checked_channels", "source_cleanup_last_checked_channels"),
            ("source_cleanup_last_failed_channels", "source_cleanup_last_failed_channels"),
        ):
            if source_key in sync_info:
                value = str(sync_info.get(source_key) or "")[:80]
                connection.execute(
                    "INSERT INTO settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (setting_key, value),
                )
        if sync_values:
            assignments = ", ".join(f"{key} = ?" for key in sync_values)
            connection.execute(
                f"UPDATE sync_state SET {assignments} WHERE id = 1",
                tuple(sync_values.values()),
            )


def _bridge_json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            loaded = json.loads(value)
            return loaded if isinstance(loaded, list) else []
        except (TypeError, ValueError):
            return []
    return []


def apply_bridge_snapshot(categories: list[dict[str, Any]], partners: list[dict[str, Any]]) -> dict[str, int]:
    """Apply the bot's authoritative partner snapshot while preserving web-admin overrides."""
    now = utc_now()
    category_count = 0
    partner_count = 0
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        for item in categories[:100]:
            key = str(item.get("key") or "").strip().lower()[:40]
            name = str(item.get("name") or "").strip()[:80]
            if not key or not name or not re.fullmatch(r"[a-z0-9_-]+", key):
                continue
            emoji = str(item.get("emoji") or "📁")[:16]
            color = str(item.get("color") or "#8993a4")[:16]
            try:
                sort_order = int(item.get("sort_order") or 100)
            except (TypeError, ValueError):
                sort_order = 100
            connection.execute(
                """INSERT INTO categories(key, name, emoji, color, sort_order) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET name=excluded.name, emoji=excluded.emoji,
                   color=excluded.color, sort_order=excluded.sort_order""",
                (key, name, emoji, color, sort_order),
            )
            category_count += 1

        valid_categories = {
            str(row["key"]) for row in connection.execute("SELECT key FROM categories").fetchall()
        }
        columns = (
            "name", "description", "category", "tags", "invite_code", "invite_url",
            "discord_guild_id", "icon_url", "member_count", "online_count",
            "minecraft_version", "minecraft_players", "server_status", "server_address", "platform", "website_url",
            "source_message_id", "source_channel_id", "status", "manual_override",
            "confidence", "created_at", "updated_at", "manual_fields", "link_status",
        )
        for item in partners[:5000]:
            source_id = str(item.get("id") or "").strip()[:80]
            name = str(item.get("name") or "Ismeretlen közösség").strip()[:100]
            if not source_id or not name:
                continue
            raw_categories = item.get("categories")
            if not isinstance(raw_categories, list):
                raw_categories = [item.get("category") or "other"]
            category_keys = list(dict.fromkeys(
                str(key).strip().lower() for key in raw_categories
                if str(key).strip().lower() in valid_categories
            )) or ["other"]
            primary = str(item.get("category") or category_keys[0]).strip().lower()
            if primary not in valid_categories:
                primary = category_keys[0]
            tags = _bridge_json_list(item.get("tags"))[:30]
            incoming_manual = set(str(v) for v in _bridge_json_list(item.get("manual_fields")))

            mapped = connection.execute(
                "SELECT target_partner_id FROM bridge_partner_map WHERE source_partner_id = ?",
                (source_id,),
            ).fetchone()
            existing = None
            if mapped:
                existing = connection.execute("SELECT * FROM partners WHERE id = ?", (mapped["target_partner_id"],)).fetchone()
            guild_id = str(item.get("discord_guild_id") or "").strip()
            invite_code = str(item.get("invite_code") or "").strip()
            if existing is None and guild_id:
                existing = connection.execute(
                    "SELECT * FROM partners WHERE discord_guild_id = ? LIMIT 1", (guild_id,)
                ).fetchone()
            if existing is None and invite_code:
                existing = connection.execute(
                    "SELECT * FROM partners WHERE invite_code = ? ORDER BY id LIMIT 1", (invite_code,)
                ).fetchone()

            incoming = {
                "name": name,
                "description": str(item.get("description") or "")[:4000],
                "category": primary,
                "tags": json.dumps(tags, ensure_ascii=False),
                "invite_code": invite_code or None,
                "invite_url": str(item.get("invite_url") or "")[:300] or None,
                "discord_guild_id": guild_id or None,
                "icon_url": str(item.get("icon_url") or "")[:500] or None,
                "member_count": item.get("member_count"),
                "online_count": item.get("online_count"),
                "minecraft_version": str(item.get("minecraft_version") or "")[:80] or None,
                "minecraft_players": str(item.get("minecraft_players") or "")[:40] or None,
                "server_status": str(item.get("server_status") or "")[:120] or None,
                "server_address": str(item.get("server_address") or "")[:180] or None,
                "platform": str(item.get("platform") or "")[:40] or None,
                "website_url": str(item.get("website_url") or "")[:300] or None,
                "source_message_id": str(item.get("source_message_id") or "")[:80] or None,
                "source_channel_id": str(item.get("source_channel_id") or "")[:80] or None,
                "status": str(item.get("status") or "active") if str(item.get("status") or "active") in {"active", "hidden", "deleted", "expired_link"} else "active",
                "manual_override": 1 if item.get("manual_override") else 0,
                "confidence": float(item.get("confidence") or 0.0),
                "created_at": str(item.get("created_at") or now),
                "updated_at": str(item.get("updated_at") or now),
                "manual_fields": json.dumps(sorted(incoming_manual), ensure_ascii=False),
                "link_status": str(item.get("link_status") or "unknown")[:30],
            }
            for count_key in ("member_count", "online_count"):
                try:
                    incoming[count_key] = int(incoming[count_key]) if incoming[count_key] is not None else None
                except (TypeError, ValueError):
                    incoming[count_key] = None

            if existing is None:
                placeholders = ", ".join("?" for _ in columns)
                column_sql = ", ".join(columns)
                cursor = connection.execute(
                    f"INSERT INTO partners({column_sql}) VALUES ({placeholders})",
                    tuple(incoming[key] for key in columns),
                )
                target_id = int(cursor.lastrowid)
                remote_manual_fields = set(incoming_manual)
            else:
                target_id = int(existing["id"])
                remote_manual_fields = _load_manual_fields(existing["manual_fields"])
                values_to_update: dict[str, Any] = {}
                for key in columns:
                    if key in {"manual_fields", "manual_override", "created_at"}:
                        continue
                    if key in remote_manual_fields:
                        continue
                    values_to_update[key] = incoming[key]
                # A partial snapshot must not erase verified details already stored on Render.
                for field in (
                    "description", "minecraft_version", "minecraft_players", "server_status",
                    "server_address", "platform", "website_url",
                ):
                    if incoming.get(field) in (None, "") and existing[field] not in (None, ""):
                        values_to_update.pop(field, None)
                # A deleted Discord source is authoritative: a manual web visibility
                # override cannot keep a card online after its last source post vanished.
                if incoming["status"] == "deleted":
                    values_to_update["status"] = "deleted"
                    remote_manual_fields.discard("status")
                # Manual fields originating from the bot are also respected after syncing.
                remote_manual_fields.update(incoming_manual)
                if incoming["status"] == "deleted":
                    remote_manual_fields.discard("status")
                values_to_update["manual_fields"] = json.dumps(sorted(remote_manual_fields), ensure_ascii=False)
                values_to_update["manual_override"] = 1 if remote_manual_fields else 0
                values_to_update["updated_at"] = now
                assignments = ", ".join(f"{key} = ?" for key in values_to_update)
                connection.execute(
                    f"UPDATE partners SET {assignments} WHERE id = ?",
                    (*values_to_update.values(), target_id),
                )

            connection.execute(
                """INSERT INTO bridge_partner_map(source_partner_id, target_partner_id) VALUES (?, ?)
                   ON CONFLICT(source_partner_id) DO UPDATE SET target_partner_id=excluded.target_partner_id""",
                (source_id, target_id),
            )
            # Replace machine-generated links; keep any explicit web-admin choices.
            connection.execute(
                "DELETE FROM partner_category_links WHERE partner_id = ? AND source != 'manual'",
                (target_id,),
            )
            for category_key in category_keys:
                connection.execute(
                    """INSERT OR IGNORE INTO partner_category_links(
                        partner_id, category_key, source_message_id, source
                    ) VALUES (?, ?, ?, 'bridge')""",
                    (target_id, category_key, f"bridge:{source_id}:{category_key}"),
                )
            if {"category", "categories"} & incoming_manual:
                manual_categories = list(dict.fromkeys(
                    str(key).strip().lower() for key in _bridge_json_list(item.get("manual_categories"))
                    if str(key).strip().lower() in valid_categories
                ))
                connection.execute(
                    "DELETE FROM partner_category_links WHERE partner_id = ? AND source = 'manual'",
                    (target_id,),
                )
                for category_key in manual_categories:
                    connection.execute(
                        """INSERT OR IGNORE INTO partner_category_links(
                            partner_id, category_key, source_message_id, source
                        ) VALUES (?, ?, '', 'manual')""",
                        (target_id, category_key),
                    )
            partner_count += 1

        connection.execute(
            "UPDATE bot_bridge_state SET last_snapshot_at = ?, updated_at = ? WHERE id = 1",
            (now, now),
        )
    return {"categories": category_count, "partners": partner_count}


def enqueue_bridge_command(command: str, payload: dict[str, Any] | None = None) -> int:
    allowed = {"resync", "refresh_invites", "partner_update", "category_create", "category_update", "category_delete"}
    if command not in allowed:
        raise ValueError("Ismeretlen bridge-parancs.")
    with _connect() as connection:
        cursor = connection.execute(
            "INSERT INTO bridge_commands(command, payload, created_at) VALUES (?, ?, ?)",
            (command, json.dumps(payload or {}, ensure_ascii=False), utc_now()),
        )
        return int(cursor.lastrowid)


def claim_bridge_commands(limit: int = 20) -> list[dict[str, Any]]:
    now = utc_now()
    lease_before = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute(
            """SELECT * FROM bridge_commands WHERE completed_at = ''
               AND (claimed_at = '' OR claimed_at < ?) ORDER BY id LIMIT ?""",
            (lease_before, max(1, min(int(limit), 50))),
        ).fetchall()
        claimed: list[dict[str, Any]] = []
        for row in rows:
            connection.execute(
                "UPDATE bridge_commands SET claimed_at = ?, attempts = attempts + 1 WHERE id = ?",
                (now, row["id"]),
            )
            try:
                payload = json.loads(row["payload"] or "{}")
            except (TypeError, ValueError):
                payload = {}
            claimed.append({
                "id": int(row["id"]), "command": str(row["command"]),
                "payload": payload, "attempts": int(row["attempts"] or 0) + 1,
                "created_at": str(row["created_at"]),
            })
        return claimed


def complete_bridge_command(command_id: int, result: dict[str, Any] | None = None) -> None:
    with _connect() as connection:
        connection.execute(
            "UPDATE bridge_commands SET completed_at = ?, result = ? WHERE id = ?",
            (utc_now(), json.dumps(result or {"ok": True}, ensure_ascii=False), int(command_id)),
        )


def release_bridge_command(command_id: int, error: str) -> None:
    with _connect() as connection:
        connection.execute(
            "UPDATE bridge_commands SET claimed_at = '', result = ? WHERE id = ? AND completed_at = ''",
            (json.dumps({"ok": False, "error": str(error)[:500]}, ensure_ascii=False), int(command_id)),
        )


def get_pending_bridge_command_count() -> int:
    with _connect() as connection:
        row = connection.execute(
            "SELECT COUNT(*) AS amount FROM bridge_commands WHERE completed_at = ''"
        ).fetchone()
    return int(row["amount"])


def find_local_bridge_partner_id(
    source_partner_id: str | None = None,
    discord_guild_id: str | None = None,
    invite_code: str | None = None,
) -> int | None:
    with _connect() as connection:
        if source_partner_id and str(source_partner_id).isdigit():
            row = connection.execute("SELECT id FROM partners WHERE id = ?", (int(source_partner_id),)).fetchone()
            if row:
                return int(row["id"])
        if discord_guild_id:
            row = connection.execute(
                "SELECT id FROM partners WHERE discord_guild_id = ? LIMIT 1", (str(discord_guild_id),)
            ).fetchone()
            if row:
                return int(row["id"])
        if invite_code:
            row = connection.execute(
                "SELECT id FROM partners WHERE invite_code = ? ORDER BY id LIMIT 1", (str(invite_code),)
            ).fetchone()
            if row:
                return int(row["id"])
    return None


def get_bridge_source_partner(target_partner_id: int) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute(
            """SELECT m.source_partner_id, p.discord_guild_id, p.invite_code, p.name
               FROM partners p LEFT JOIN bridge_partner_map m ON p.id = m.target_partner_id
               WHERE p.id = ? ORDER BY m.source_partner_id LIMIT 1""",
            (int(target_partner_id),),
        ).fetchone()
    return dict(row) if row else None


def get_bridge_issue_snapshot() -> dict[str, list[dict[str, Any]]]:
    pending_raw = get_setting("bridge_pending_ai_json", "[]")
    failed_raw = get_setting("bridge_failed_json", "[]")
    try:
        pending = json.loads(pending_raw)
    except (TypeError, ValueError):
        pending = []
    try:
        failed = json.loads(failed_raw)
    except (TypeError, ValueError):
        failed = []
    return {
        "pending_ai": pending if isinstance(pending, list) else [],
        "failed": failed if isinstance(failed, list) else [],
    }


def get_partner_name_matches(query: str, limit: int = 25) -> list[dict[str, Any]]:
    needle = f"%{query.lower()}%"
    with _connect() as connection:
        rows = connection.execute(
            "SELECT id, name, category, status FROM partners WHERE status != 'deleted' AND lower(name) LIKE ? ORDER BY name LIMIT ?",
            (needle, limit),
        ).fetchall()
    return [dict(row) for row in rows]
