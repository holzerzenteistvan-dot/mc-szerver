from __future__ import annotations

import hmac
import json
import logging
import sqlite3
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from core import db
from core.models import (
    CategoryCreate,
    CategoryUpdate,
    LoginRequest,
    PartnerUpdate,
    SettingsUpdate,
)
from core.config import settings
from web.auth import (
    SESSION_COOKIE,
    check_login_rate_limit,
    clear_login_attempts,
    create_session_token,
    record_login_attempt,
    require_admin,
)
from bot.invites import invite_code_from_url
from bot.text_clean import clean_partner_summary
from core.structured_data import clean_human_description, is_metadata_dump

logger = logging.getLogger(__name__)
router = APIRouter()
admin_router = APIRouter(prefix="/api/admin", tags=["admin"])
bridge_router = APIRouter(prefix="/api/bridge", tags=["bot-bridge"])


def _require_bridge(request: Request) -> None:
    expected = settings.bot_bridge_token
    supplied = request.headers.get("X-Bridge-Token", "")
    if not expected:
        raise HTTPException(status_code=503, detail="A bot–web híd nincs konfigurálva.")
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Érvénytelen bridge-hitelesítés.")


def _queue_partner_update(partner_id: int, values: dict[str, Any]) -> None:
    if not settings.bot_bridge_token:
        return
    source = db.get_bridge_source_partner(partner_id)
    if not source:
        return
    db.enqueue_bridge_command("partner_update", {
        "source_partner_id": source["source_partner_id"],
        "discord_guild_id": source.get("discord_guild_id"),
        "invite_code": source.get("invite_code"),
        "name": source.get("name"),
        "values": values,
    })


@bridge_router.post("/heartbeat")
async def bridge_heartbeat(request: Request) -> dict[str, Any]:
    _require_bridge(request)
    raw_body = await request.body()
    if len(raw_body) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="A bot állapotjelentése túl nagy.")
    try:
        payload = json.loads(raw_body or b"{}")
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Hibás JSON állapotjelentés.")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Az állapotjelentés formátuma hibás.")
    bot_info = payload.get("bot")
    sync_info = payload.get("sync", {})
    snapshot = payload.get("snapshot", {})
    if not isinstance(bot_info, dict) or not isinstance(sync_info, dict) or not isinstance(snapshot, dict):
        raise HTTPException(status_code=400, detail="A bot-, szinkron- vagy pillanatkép-adat formátuma hibás.")
    if not isinstance(bot_info.get("discord_connected"), bool):
        raise HTTPException(status_code=400, detail="A Discord-kapcsolat állapota hiányzik vagy hibás.")
    categories = snapshot.get("categories", [])
    partners = snapshot.get("partners", [])
    if not isinstance(categories, list) or not isinstance(partners, list):
        raise HTTPException(status_code=400, detail="A partner-pillanatkép formátuma hibás.")
    if any(not isinstance(item, dict) for item in categories) or any(not isinstance(item, dict) for item in partners):
        raise HTTPException(status_code=400, detail="A partner-pillanatkép minden eleme objektum kell legyen.")
    if len(categories) > 100 or len(partners) > 5000:
        raise HTTPException(status_code=413, detail="A partner-pillanatkép túllépi a megengedett méretet.")
    for item in categories:
        if not isinstance(item.get("key"), (str, int)) or not isinstance(item.get("name"), str):
            raise HTTPException(status_code=400, detail="Egy kategória kulcsa vagy neve hibás.")
    for item in partners:
        if not isinstance(item.get("name"), str) or not item["name"].strip():
            raise HTTPException(status_code=400, detail="Egy partner neve hiányzik vagy hibás.")
        for field in ("member_count", "online_count"):
            value = item.get(field)
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0 or value > 10_000_000):
                raise HTTPException(status_code=400, detail=f"Egy partner {field} mezője hibás.")
        bounded_text_fields = {
            "minecraft_version": 80, "minecraft_players": 40, "server_status": 120,
            "server_address": 180, "platform": 40, "website_url": 300,
        }
        for field, max_length in bounded_text_fields.items():
            value = item.get(field)
            if value is not None and (not isinstance(value, str) or len(value) > max_length):
                raise HTTPException(status_code=400, detail=f"Egy partner {field} mezője hibás.")
        confidence = item.get("confidence", 0)
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            raise HTTPException(status_code=400, detail="Egy partner bizalmi értéke hibás.")
        for field in ("categories", "tags"):
            value = item.get(field, [])
            if not isinstance(value, list) or len(value) > 20 or any(not isinstance(entry, str) for entry in value):
                raise HTTPException(status_code=400, detail=f"Egy partner {field} mezője hibás.")
    pending_ai = payload.get("pending_ai", [])
    failed = payload.get("failed", [])
    if not isinstance(pending_ai, list) or not isinstance(failed, list):
        raise HTTPException(status_code=400, detail="A feldolgozási várólista formátuma hibás.")
    if any(not isinstance(item, dict) for item in pending_ai[:100]) or any(not isinstance(item, dict) for item in failed[:100]):
        raise HTTPException(status_code=400, detail="A feldolgozási várólista elemeinek objektumnak kell lenniük.")
    guild_count = bot_info.get("guild_count", 0)
    if isinstance(guild_count, bool) or not isinstance(guild_count, int) or not 0 <= guild_count <= 10000:
        raise HTTPException(status_code=400, detail="A Discord szerverek száma hibás.")

    try:
        counts = db.apply_bridge_snapshot(categories, partners)
        db.record_bridge_heartbeat(bot_info, sync_info)
        db.set_setting("bridge_pending_ai_json", json.dumps(pending_ai[:100], ensure_ascii=False))
        db.set_setting("bridge_failed_json", json.dumps(failed[:100], ensure_ascii=False))
    except Exception as exc:
        logger.exception("A helyi Discord-bot pillanatképének mentése sikertelen.", extra={"event": "bridge_snapshot_failed"})
        raise HTTPException(status_code=500, detail="A botadatok szinkronizálása nem sikerült.") from exc

    logger.info(
        "A helyi Discord-bot állapota és partneradatai szinkronizálva.",
        extra={"event": "bridge_heartbeat", "partners": counts["partners"], "categories": counts["categories"], "discord_connected": bool(bot_info.get("discord_connected"))},
    )
    return {"ok": True, "received": counts, "pending_commands": db.get_pending_bridge_command_count()}


@bridge_router.get("/commands")
def bridge_commands(request: Request, limit: int = Query(default=20, ge=1, le=50)) -> dict[str, Any]:
    _require_bridge(request)
    return {"commands": db.claim_bridge_commands(limit)}


@bridge_router.post("/commands/{command_id}/ack")
async def bridge_command_ack(command_id: int, request: Request) -> dict[str, bool]:
    _require_bridge(request)
    try:
        payload = await request.json()
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    if payload.get("ok", True):
        db.complete_bridge_command(command_id, payload)
    else:
        db.release_bridge_command(command_id, str(payload.get("error") or "A bot nem tudta végrehajtani a feladatot."))
    return {"ok": True}


def _public_partner(row: dict[str, Any]) -> dict[str, Any]:
    invite_code = row.get("invite_code")
    invite_url = f"https://discord.gg/{invite_code}" if invite_code else None
    if invite_url and not invite_code_from_url(invite_url):
        invite_url = None
    return {
        "id": row["id"],
        "name": row["name"],
        "description": "" if is_metadata_dump(row.get("description") or "") else clean_human_description(
            clean_partner_summary(row.get("description") or "")
        ),
        "minecraft_version": row.get("minecraft_version"),
        "minecraft_players": row.get("minecraft_players"),
        "server_status": row.get("server_status"),
        "server_address": row.get("server_address"),
        "platform": row.get("platform"),
        "website_url": row.get("website_url"),
        "category": row["category"],
        "categories": row.get("categories") or [row["category"]],
        "tags": row["tags"],
        "invite_url": invite_url,
        "icon_url": row.get("icon_url"),
        "member_count": row.get("member_count"),
        "online_count": row.get("online_count"),
        "status": row["status"],
        "confidence": row["confidence"],
        "created_at": row["created_at"],
    }


@router.get("/partners")
def get_partners(
    category: str | None = Query(default=None, max_length=40),
    q: str | None = Query(default=None, max_length=100),
    sort: Literal["name", "members", "newest"] = "newest",
) -> list[dict[str, Any]]:
    show_expired = db.get_setting("show_expired_links", "1") == "1"
    rows = db.list_partners(include_expired=show_expired, category=category, query=q, sort=sort)
    return [_public_partner(row) for row in rows]


@router.get("/categories")
def get_categories() -> list[dict[str, Any]]:
    return db.public_categories()


@router.get("/stats")
def get_stats() -> dict[str, Any]:
    return db.get_stats()


@router.get("/site")
def get_site_config() -> dict[str, str]:
    return {
        "community_name": "MCSERVER NETWORK┃HU",
        "community_description": "Magyar Minecraft-szerverek, partnerkedés és közösségi lehetőségek egy helyen.",
        "build": "2026.12.06-v22-structured-server-profiles",
    }


@admin_router.post("/login")
def admin_login(payload: LoginRequest, request: Request, response: Response) -> dict[str, bool]:
    if not settings.admin_password:
        raise HTTPException(status_code=503, detail="Az adminjelszó nincs beállítva a szerveren.")
    client_ip = request.client.host if request.client else "ismeretlen"
    check_login_rate_limit(client_ip)
    if not hmac.compare_digest(payload.password, settings.admin_password):
        record_login_attempt(client_ip)
        logger.warning("Sikertelen adminbelépés", extra={"event": "admin_login_failed"})
        raise HTTPException(status_code=401, detail="Hibás jelszó.")
    clear_login_attempts(client_ip)
    response.set_cookie(
        key=SESSION_COOKIE,
        value=create_session_token(),
        max_age=12 * 60 * 60,
        httponly=True,
        secure=(request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower() == "https"),
        samesite="strict",
        path="/",
    )
    logger.info("Adminbelépés sikeres", extra={"event": "admin_login_success"})
    return {"ok": True}


@admin_router.post("/logout")
def admin_logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@admin_router.get("/partners", dependencies=[Depends(require_admin)])
def admin_partners() -> list[dict[str, Any]]:
    rows = db.list_partners(include_all=True, sort="newest")
    return rows


@admin_router.patch("/partners/{partner_id}", dependencies=[Depends(require_admin)])
def edit_partner(partner_id: int, payload: PartnerUpdate) -> dict[str, Any]:
    values = payload.model_dump(exclude_none=True)
    if not values:
        raise HTTPException(status_code=400, detail="Nem adtál meg módosítandó adatot.")
    if "category" in values and values["category"] not in db.get_category_keys():
        raise HTTPException(status_code=400, detail="A megadott kategória nem létezik.")
    if "categories" in values:
        if not values["categories"] or any(key not in db.get_category_keys() for key in values["categories"]):
            raise HTTPException(status_code=400, detail="Legalább egy létező kategóriát válassz.")
    updated = db.update_partner(partner_id, values)
    if not updated:
        raise HTTPException(status_code=404, detail="A partner nem található.")
    _queue_partner_update(partner_id, values)
    return updated


@admin_router.delete("/partners/{partner_id}", dependencies=[Depends(require_admin)])
def delete_partner(partner_id: int) -> dict[str, bool]:
    updated = db.update_partner(partner_id, {"status": "deleted"})
    if not updated:
        raise HTTPException(status_code=404, detail="A partner nem található.")
    _queue_partner_update(partner_id, {"status": "deleted"})
    return {"ok": True}


@admin_router.post("/categories", dependencies=[Depends(require_admin)])
def add_category(payload: CategoryCreate) -> dict[str, Any]:
    try:
        db.create_category(payload.model_dump())
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="Már létezik ilyen kategóriakulcs.")
    if settings.bot_bridge_token:
        db.enqueue_bridge_command("category_create", payload.model_dump())
    return {"ok": True, **payload.model_dump()}


@admin_router.patch("/categories/{key}", dependencies=[Depends(require_admin)])
def edit_category(key: str, payload: CategoryUpdate) -> dict[str, bool]:
    updated = db.update_category(key, payload.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail="A kategória nem található.")
    if settings.bot_bridge_token:
        db.enqueue_bridge_command("category_update", {"key": key, "values": payload.model_dump(exclude_none=True)})
    return {"ok": True}


@admin_router.delete("/categories/{key}", dependencies=[Depends(require_admin)])
def remove_category(key: str) -> dict[str, bool]:
    deleted = db.delete_category(key)
    if not deleted:
        raise HTTPException(status_code=409, detail="A kategória nem található, vagy még partnerek tartoznak hozzá.")
    if settings.bot_bridge_token:
        db.enqueue_bridge_command("category_delete", {"key": key})
    return {"ok": True}


@admin_router.get("/failed", dependencies=[Depends(require_admin)])
def failed_messages() -> dict[str, list[dict[str, Any]]]:
    bridge = db.get_bridge_status()
    issues = db.get_bridge_issue_snapshot() if settings.bot_bridge_token and bridge["transport_online"] else None
    return {
        "failed": issues["failed"] if issues is not None else db.get_failed_messages(),
        "pending_ai": issues["pending_ai"] if issues is not None else db.get_pending_ai_details(),
        "expired": [row for row in db.list_partners(include_all=True) if row["link_status"] == "expired" and row["status"] != "deleted"],
    }


@admin_router.get("/settings", dependencies=[Depends(require_admin)])
def admin_settings() -> dict[str, bool]:
    return {"show_expired_links": db.get_setting("show_expired_links", "1") == "1"}


@admin_router.get("/sync-status", dependencies=[Depends(require_admin)])
def sync_status() -> dict[str, Any]:
    return db.get_sync_status()


@admin_router.patch("/settings", dependencies=[Depends(require_admin)])
def update_settings(payload: SettingsUpdate) -> dict[str, bool]:
    db.set_setting("show_expired_links", "1" if payload.show_expired_links else "0")
    return {"show_expired_links": payload.show_expired_links}


@admin_router.post("/resync", dependencies=[Depends(require_admin)])
def request_resync() -> dict[str, Any]:
    requested_at = db.utc_now()
    if settings.bot_bridge_token:
        command_id = db.enqueue_bridge_command("resync", {"requested_at": requested_at})
        db.update_sync_status(status="queued", force_reprocess=True, requested_at=requested_at, message="A kérés a helyi Discord-bot feladatlistájára került.")
        queued = True
    else:
        db.request_resync()
        command_id = None
        queued = False
    logger.info("Adminfelületről szinkronkérés érkezett", extra={"event": "admin_resync_requested", "bridge_queued": queued})
    return {"requested_at": requested_at, "queued": queued, "command_id": command_id}
