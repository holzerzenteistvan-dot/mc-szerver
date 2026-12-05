from __future__ import annotations

import hmac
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

logger = logging.getLogger(__name__)
router = APIRouter()
admin_router = APIRouter(prefix="/api/admin", tags=["admin"])


def _public_partner(row: dict[str, Any]) -> dict[str, Any]:
    invite_code = row.get("invite_code")
    invite_url = f"https://discord.gg/{invite_code}" if invite_code else None
    if invite_url and not invite_code_from_url(invite_url):
        invite_url = None
    return {
        "id": row["id"],
        "name": row["name"],
        "description": clean_partner_summary(row.get("description") or ""),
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
        "build": "2026.12.05-atelier-01",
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
        secure=request.url.scheme == "https",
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
    return updated


@admin_router.delete("/partners/{partner_id}", dependencies=[Depends(require_admin)])
def delete_partner(partner_id: int) -> dict[str, bool]:
    updated = db.update_partner(partner_id, {"status": "deleted"})
    if not updated:
        raise HTTPException(status_code=404, detail="A partner nem található.")
    return {"ok": True}


@admin_router.post("/categories", dependencies=[Depends(require_admin)])
def add_category(payload: CategoryCreate) -> dict[str, Any]:
    try:
        db.create_category(payload.model_dump())
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="Már létezik ilyen kategóriakulcs.")
    return {"ok": True, **payload.model_dump()}


@admin_router.patch("/categories/{key}", dependencies=[Depends(require_admin)])
def edit_category(key: str, payload: CategoryUpdate) -> dict[str, bool]:
    updated = db.update_category(key, payload.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail="A kategória nem található.")
    return {"ok": True}


@admin_router.delete("/categories/{key}", dependencies=[Depends(require_admin)])
def remove_category(key: str) -> dict[str, bool]:
    deleted = db.delete_category(key)
    if not deleted:
        raise HTTPException(status_code=409, detail="A kategória nem található, vagy még partnerek tartoznak hozzá.")
    return {"ok": True}


@admin_router.get("/failed", dependencies=[Depends(require_admin)])
def failed_messages() -> dict[str, list[dict[str, Any]]]:
    return {
        "failed": db.get_failed_messages(),
        "pending_ai": db.get_pending_ai_details(),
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
def request_resync() -> dict[str, str]:
    requested_at = db.request_resync()
    logger.info("Adminfelületről szinkronkérés érkezett", extra={"event": "admin_resync_requested"})
    return {"requested_at": requested_at}
