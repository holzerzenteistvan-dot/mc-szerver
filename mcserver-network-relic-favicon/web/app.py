from __future__ import annotations

import html
import json
import logging
import re
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

from core import db
from core.config import PROJECT_ROOT, settings
from core.db import initialize_database
from core.logging_config import configure_logging
from web.api import admin_router, bridge_router, router
from web.auth import SESSION_COOKIE, verify_session_token
from bot.text_clean import clean_partner_summary
from core.structured_data import clean_human_description, is_metadata_dump
from web.legal_pages import build_legal_page

configure_logging()
logger = logging.getLogger(__name__)
STATIC_DIR = PROJECT_ROOT / "web" / "static"
BUILD_VERSION = "2026.12.13-v24-server-side-admin-auth"

@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    logger.info("A webkiszolgáló elindult", extra={"event": "web_started", "build": BUILD_VERSION})
    yield


app = FastAPI(
    title="MCSERVER NETWORK┃HU",
    description="Magyar Minecraft-szerverek, partnerkedés és közösségi lehetőségek az MCSERVER NETWORK┃HU oldalán.",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(router, prefix="/api")
app.include_router(admin_router)
app.include_router(bridge_router)


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "assets" / "favicon.ico",
        media_type="image/vnd.microsoft.icon",
        headers={"Cache-Control": "no-store, max-age=0"},
    )


@app.middleware("http")
async def response_policy(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    is_api = path.startswith("/api/") or path == "/health"
    is_page = path == "/" or path in {
        "/admin", "/partnerek", "/bemutatkozas", "/kitpvp", "/kingdoms", "/smp",
        "/minigames", "/oneblock", "/skypvp", "/duels", "/egyeb",
        "/eula", "/adatkezeles", "/sutik", "/impresszum", "/jatekmodok", "/404",
        "/robots.txt", "/sitemap.xml", "/favicon.ico",
    }
    if is_api or is_page:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    elif path.startswith("/static/"):
        suffix = Path(path).suffix.lower()
        if request.query_params.get("v") and suffix in {".css", ".js"}:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif suffix in {".png", ".jpg", ".jpeg", ".webp", ".svg", ".ico", ".woff", ".woff2"}:
            response.headers["Cache-Control"] = "public, max-age=604800, stale-while-revalidate=86400"
        else:
            response.headers["Cache-Control"] = "public, max-age=86400, stale-while-revalidate=3600"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"detail": "A megadott adatok érvénytelenek. Ellenőrizd a kötelező mezőket és a megadott formátumot."},
    )


@app.exception_handler(404)
async def not_found_handler(request: Request, exc) -> HTMLResponse | JSONResponse:
    if request.url.path.startswith(("/api/", "/static/")):
        return JSONResponse(status_code=404, content={"detail": "A kért erőforrás nem található."})
    page_path = STATIC_DIR / "404.html"
    if page_path.exists():
        return HTMLResponse(page_path.read_text(encoding="utf-8"), status_code=404)
    return HTMLResponse("<!doctype html><html lang='hu'><meta charset='utf-8'><title>404</title><h1>Az oldal nem található</h1><a href='/'>Vissza a főoldalra</a></html>", status_code=404)


def _render_legal(key: str) -> HTMLResponse:
    page = build_legal_page(key)
    template = (STATIC_DIR / "legal.html").read_text(encoding="utf-8")
    description = page["lead"].replace('"', "&quot;")
    effective_date = html.escape(str(page["effective_date"]))
    replacements = {
        "{{TITLE}}": html.escape(page["title"]),
        "{{DESCRIPTION}}": html.escape(description, quote=True),
        "{{KICKER}}": html.escape(page["kicker"]),
        "{{LEAD}}": html.escape(page["lead"]),
        "{{WARNING}}": page["warning"],
        "{{CONTENT}}": page["content"],
        "{{DATE}}": html.escape(effective_date),
    }
    for token, value in replacements.items():
        template = template.replace(token, value)
    return HTMLResponse(template)


def _page_key(path: str) -> str:
    if path == "/bemutatkozas":
        return "home"
    if path in {"/", "/partnerek"}:
        return "all"
    if path == "/egyeb":
        return "other"
    return path.strip("/")


def _safe_invite_url(partner: dict[str, Any]) -> str | None:
    code = str(partner.get("invite_code") or "")
    if not re.fullmatch(r"[A-Za-z0-9-]{2,100}", code):
        return None
    return f"https://discord.gg/{code}"


def _safe_icon_url(partner: dict[str, Any]) -> str | None:
    value = str(partner.get("icon_url") or "")
    if value.startswith("https://cdn.discordapp.com/icons/") and "\n" not in value and '"' not in value:
        return value
    return None


def _safe_website_url(value: Any) -> str | None:
    candidate = str(value or "").strip()
    if not candidate.startswith("https://") or any(char in candidate for char in '\r\n\"<>'):
        return None
    return candidate[:300]


def _server_facts_markup(partner: dict[str, Any]) -> str:
    fields: list[str] = []
    facts = (
        ("minecraft_players", "Minecraft-játékosok", "players"),
        ("server_status", "Szerver állapota", "status"),
        ("minecraft_version", "Minecraft-verzió", "version"),
        ("platform", "Platform", "platform"),
        ("server_address", "Szervercím", "address"),
    )
    raw_status = str(partner.get("server_status") or "").casefold()
    status_class = "maintenance" if any(word in raw_status for word in ("karbantart", "maintenance")) else (
        "offline" if any(word in raw_status for word in ("offline", "zárva", "zarva")) else (
            "online" if any(word in raw_status for word in ("online", "nyitva")) else "neutral"
        )
    )
    for key, label, kind in facts:
        value = str(partner.get(key) or "").strip()
        if not value:
            continue
        safe_value = html.escape(value)
        value_class = f" server-fact-value--{status_class}" if kind == "status" else ""
        fields.append(
            f'<div class="server-fact server-fact--{kind}"><span class="server-fact-label">{label}</span>'
            f'<strong class="server-fact-value{value_class}">{safe_value}</strong></div>'
        )
    website = _safe_website_url(partner.get("website_url"))
    if website:
        fields.append(
            '<div class="server-fact server-fact--website"><span class="server-fact-label">Weboldal</span>'
            f'<a class="server-fact-value server-fact-link" href="{html.escape(website, quote=True)}" target="_blank" rel="noopener noreferrer">Megnyitás ↗</a></div>'
        )
    return f'<div class="server-facts" aria-label="Minecraft szerver adatai">{"".join(fields)}</div>' if fields else ""


def _server_card(partner: dict[str, Any], categories_by_key: dict[str, dict[str, Any]]) -> str:
    name = html.escape(str(partner.get("name") or "Ismeretlen közösség"))
    raw_description = str(partner.get("description") or "")
    cleaned_description = "" if is_metadata_dump(raw_description) else clean_human_description(
        clean_partner_summary(raw_description)
    )
    description_block = f'<p class="server-description">{html.escape(cleaned_description)}</p>' if cleaned_description else ""
    facts_block = _server_facts_markup(partner)
    icon_url = _safe_icon_url(partner)
    if icon_url:
        logo = f'<div class="server-logo"><img src="{html.escape(icon_url, quote=True)}" alt="{name} szerverikonja" loading="lazy" referrerpolicy="no-referrer"></div>'
    else:
        initials = html.escape((str(partner.get("name") or "?")[:1] or "?").upper())
        logo = f'<div class="server-logo"><span>{initials}</span></div>'

    category_tags: list[str] = []
    for key in partner.get("categories") or [partner.get("category") or "other"]:
        category = categories_by_key.get(str(key))
        if category:
            label = html.escape(f"{category['name']}")
            color = html.escape(str(category["color"] or "#8993a4"), quote=True)
            category_tags.append(f'<span class="server-category-tag" style="--tag-color:{color}">{label}</span>')
    tags = "".join(f'<span class="server-keyword">{html.escape(str(tag))}</span>' for tag in (partner.get("tags") or [])[:4])
    tag_block = f'<div class="server-keywords">{tags}</div>' if tags else ""
    category_block = (
        f'<div class="server-categories"><span class="server-categories-label">Játékmód</span>{"".join(category_tags)}</div>'
        if category_tags else ""
    )
    warning = '<div class="server-warning">A meghívó jelenleg nem érvényes.</div>' if partner.get("status") == "expired_link" else ""
    invite = _safe_invite_url(partner)
    if invite:
        join = f'<a class="join-server-button" href="{html.escape(invite, quote=True)}" target="_blank" rel="noopener noreferrer">Megnézem a Discordot <span>↗</span></a>'
    else:
        join = '<span class="invite-unavailable">Meghívó nem elérhető</span>'
    member_count = partner.get("member_count")
    online_count = partner.get("online_count")
    members = html.escape(f"{int(member_count):,}".replace(",", " ")) if member_count is not None else "nincs adat"
    online = html.escape(f"{int(online_count):,}".replace(",", " ")) if online_count is not None else "nincs adat"
    return (
        '<article class="server-card">'
        f'<div class="server-card-top">{logo}<div class="server-name-group"><h3 class="server-name">{name}</h3>'
        '<span class="server-type">KÖZÖSSÉGI ADATLAP</span></div><span class="server-mark" title="Partnerközösség" aria-label="Partnerközösség"></span></div>'
        f'{description_block}{facts_block}{category_block}{tag_block}{warning}'
        f'<div class="server-card-footer"><div class="player-metrics"><span class="discord-members" title="A Discord által közölt, hozzávetőleges taglétszám.">Discord-tagok <strong>{members}</strong></span>'
        f'<span class="online-count" title="A Discord által közölt, hozzávetőleges online jelenléti adat."><i class="online-indicator"></i>{online} online a Discordon</span></div>{join}</div></article>'
    )


def _render_partner_content(page_key: str, partners: list[dict[str, Any]], categories: list[dict[str, Any]]) -> str:
    if page_key == "home":
        return '<div class="empty-directory"><h3>Fedezd fel a magyar Minecraft-közösségeket</h3><p>Válassz játékmódot a fenti világok közül.</p></div>'

    categories_by_key = {item["key"]: item for item in categories}
    if not partners:
        return (
            '<div class="empty-directory">'
            '<h3>Még nincs megjeleníthető partner</h3>'
            '<p>Amint új partnerhirdetés érkezik, itt fog megjelenni.</p></div>'
        )

    if page_key == "all":
        sections: list[str] = []
        assigned_ids: set[int] = set()
        for category in categories:
            group = [partner for partner in partners if category["key"] in partner.get("categories", [partner.get("category")])]
            if not group:
                continue
            assigned_ids.update(int(partner["id"]) for partner in group)
            emoji = html.escape(str(category["name"])[:1].upper())
            name = html.escape(str(category["name"]))
            color = html.escape(str(category["color"] or "#8993a4"), quote=True)
            cards = "".join(_server_card(partner, categories_by_key) for partner in group)
            sections.append(
                f'<section class="directory-category-group" data-cat="{html.escape(category["key"], quote=True)}">'
                f'<div class="directory-category-heading"><span class="category-heading-emoji" style="--category-color:{color}">{emoji}</span>'
                f'<div><h3>{name}</h3><p>{len(group)} megjelenés ebben a kategóriában</p></div></div>'
                f'<div class="partner-grid">{cards}</div></section>'
            )
        unmatched = [partner for partner in partners if int(partner["id"]) not in assigned_ids]
        if unmatched:
            sections.append('<div class="partner-grid">' + "".join(_server_card(partner, categories_by_key) for partner in unmatched) + "</div>")
        return "".join(sections)

    return '<div class="partner-grid">' + "".join(_server_card(partner, categories_by_key) for partner in partners) + "</div>"


def _seo_title_and_description(page_key: str, category_name: str | None, partners: list[dict[str, Any]], site: dict[str, str]) -> tuple[str, str]:
    brand = "MCSERVER NETWORK┃HU"
    if page_key == "home":
        return f"Bemutatkozás | {brand}", site["community_description"]
    if page_key in {"all", ""}:
        return f"Magyar Minecraft-szerverek | {brand}", site["community_description"]
    if category_name:
        count = len(partners)
        description = (
            f"{count} magyar {category_name} Minecraft-szerver egy helyen. Nézd meg a közösségek bemutatkozását és csatlakozz a Discord-szerverükhöz."
            if count
            else f"Magyar {category_name} Minecraft-szerverek egy helyen. Nézd meg a közösségek bemutatkozását és csatlakozz a Discord-szerverükhöz."
        )
        return f"{category_name} Minecraft-szerverek | {brand}", description
    return f"{brand} | Magyar Minecraft-szerverek", site["community_description"]


def _seo_json_ld(page_key: str, canonical_url: str, base_url: str, category_name: str | None, partners: list[dict[str, Any]], site: dict[str, str]) -> str:
    graph: list[dict[str, Any]] = [
        {
            "@type": "WebSite",
            "@id": base_url + "/#website",
            "url": base_url + "/",
            "name": site["community_name"],
            "inLanguage": "hu",
            "description": site["community_description"],
        }
    ]
    if category_name or page_key in {"all", ""}:
        items = [
            {"@type": "ListItem", "position": index, "name": str(partner.get("name") or "")}
            for index, partner in enumerate(partners[:50], start=1)
            if partner.get("name")
        ]
        graph.append(
            {
                "@type": "CollectionPage",
                "url": canonical_url,
                "name": category_name or site["community_name"],
                "inLanguage": "hu",
                "isPartOf": {"@id": base_url + "/#website"},
                "mainEntity": {"@type": "ItemList", "numberOfItems": len(partners), "itemListElement": items},
            }
        )
    payload = {"@context": "https://schema.org", "@graph": graph}
    return json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _apply_seo(document: str, *, page_key: str, category_name: str | None, partners: list[dict[str, Any]], site: dict[str, str], canonical_url: str, base_url: str) -> str:
    title, description = _seo_title_and_description(page_key, category_name, partners, site)
    escaped_title = html.escape(title, quote=True)
    escaped_description = html.escape(description, quote=True)
    escaped_url = html.escape(canonical_url, quote=True)
    document = re.sub(r"<title>.*?</title>", f"<title>{escaped_title}</title>", document, count=1, flags=re.S)
    document = re.sub(r'<meta name="description" content="[^"]*">', f'<meta name="description" content="{escaped_description}">', document, count=1)
    document = re.sub(r'<meta property="og:title" content="[^"]*">', f'<meta property="og:title" content="{escaped_title}">', document, count=1)
    document = re.sub(r'<meta property="og:description" content="[^"]*">', f'<meta property="og:description" content="{escaped_description}">', document, count=1)
    head_extra = (
        f'<link rel="canonical" href="{escaped_url}">'
        f'<meta property="og:url" content="{escaped_url}">'
        '<meta name="twitter:card" content="summary">'
        f'<meta name="twitter:title" content="{escaped_title}">'
        f'<meta name="twitter:description" content="{escaped_description}">'
        f'<script type="application/ld+json">{_seo_json_ld(page_key, canonical_url, base_url, category_name, partners, site)}</script>'
    )
    return document.replace("</head>", head_extra + "</head>", 1)


def _render_index(request: Request, path: str) -> HTMLResponse:
    page_key = _page_key(path)
    html_document = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    show_expired = db.get_setting("show_expired_links", "1") == "1"
    category = None if page_key in {"home", "all"} else page_key
    partners = [] if page_key == "home" else db.list_partners(
        include_expired=show_expired,
        category=category,
        sort="newest",
    )
    categories = db.public_categories()
    stats = db.get_stats()
    site = {
        "community_name": "MCSERVER NETWORK┃HU",
        "community_description": "Magyar Minecraft-szerverek, partnerkedés és közösségi lehetőségek egy helyen.",
    }
    initial_partners = []
    for partner in partners:
        item = dict(partner)
        raw_description = str(partner.get("description") or "")
        item["description"] = "" if is_metadata_dump(raw_description) else clean_human_description(
            clean_partner_summary(raw_description)
        )
        initial_partners.append(item)
    initial_payload = {
        "page": page_key,
        "partners": initial_partners,
        "categories": categories,
        "stats": stats,
        "site": site,
        "build": BUILD_VERSION,
    }
    initial_json = json.dumps(initial_payload, ensure_ascii=False, separators=(",", ":"))
    initial_json = initial_json.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")

    html_document = html_document.replace('<body class="site-body">', f'<body class="site-body" data-page="{html.escape(page_key, quote=True)}">', 1)
    rendered = _render_partner_content(page_key, partners, categories)
    replacement_count = html_document.count("<!--SERVER_RENDERED_PARTNERS-->")
    html_document = html_document.replace("<!--SERVER_RENDERED_PARTNERS-->", rendered, 1)
    base_url = str(request.base_url).rstrip("/")
    canonical_url = base_url + (request.url.path or "/")
    category_name = next((item["name"] for item in categories if item["key"] == category), None)
    html_document = _apply_seo(
        html_document,
        page_key=page_key,
        category_name=category_name,
        partners=partners,
        site=site,
        canonical_url=canonical_url,
        base_url=base_url,
    )
    html_document = html_document.replace(
        '<span id="result-count">Partnerek betöltése…</span>',
        f'<span id="result-count">{len(partners)} partner szerver</span>',
    )
    html_document = html_document.replace(
        "</body>",
        f'<script id="initial-page-data" type="application/json">{initial_json}</script></body>',
        1,
    )
    if replacement_count != 1:
        logger.error("A szerveroldali partnerkártyák helye nem található a HTML-ben.")
    return HTMLResponse(html_document)


@app.get("/", include_in_schema=False)
def homepage(request: Request) -> HTMLResponse:
    return _render_index(request, "/")


@app.get("/kitpvp", include_in_schema=False)
@app.get("/kingdoms", include_in_schema=False)
@app.get("/smp", include_in_schema=False)
@app.get("/minigames", include_in_schema=False)
@app.get("/oneblock", include_in_schema=False)
@app.get("/skypvp", include_in_schema=False)
@app.get("/duels", include_in_schema=False)
@app.get("/egyeb", include_in_schema=False)
def category_page(request: Request) -> HTMLResponse:
    """Render the selected game-mode category with its matching partner servers."""
    return _render_index(request, request.url.path)


@app.get("/jatekmodok", include_in_schema=False)
def modes_page() -> HTMLResponse:
    document = (STATIC_DIR / "jatekmodok.html").read_text(encoding="utf-8")
    counts = {item["key"]: int(item.get("count") or 0) for item in db.public_categories()}
    document = re.sub(
        r'(<span class="mode-row-count" data-count-for="([a-z0-9_-]+)">)…(</span>)',
        lambda m: f"{m.group(1)}{counts.get(m.group(2), 0)} szerver{m.group(3)}",
        document,
    )
    return HTMLResponse(document)


@app.get("/bemutatkozas", include_in_schema=False)
def about_page(request: Request) -> HTMLResponse:
    return _render_index(request, "/bemutatkozas")


@app.get("/partnerek", include_in_schema=False)
def themed_page(request: Request) -> HTMLResponse:
    return _render_index(request, request.url.path)


@app.get("/admin", include_in_schema=False)
def admin_page(request: Request) -> FileResponse:
    """Only send the protected admin application after validating its session cookie."""
    session_token = request.cookies.get(SESSION_COOKIE, "")
    is_authenticated = bool(settings.admin_password) and verify_session_token(session_token)

    if is_authenticated:
        return FileResponse(
            PROJECT_ROOT / "web" / "private" / "admin.html",
            headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0", "Vary": "Cookie"},
        )

    return FileResponse(
        STATIC_DIR / "admin-login.html",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0", "Vary": "Cookie"},
    )


@app.get("/eula", include_in_schema=False)
def eula_page() -> HTMLResponse:
    return _render_legal("eula")


@app.get("/adatkezeles", include_in_schema=False)
def privacy_page() -> HTMLResponse:
    return _render_legal("adatkezeles")


@app.get("/sutik", include_in_schema=False)
def cookies_page() -> HTMLResponse:
    return _render_legal("sutik")


@app.get("/impresszum", include_in_schema=False)
def imprint_page() -> HTMLResponse:
    return _render_legal("impresszum")


@app.get("/404", include_in_schema=False)
def explicit_not_found_page() -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "404.html").read_text(encoding="utf-8"), status_code=404)


@app.get("/robots.txt", include_in_schema=False)
def robots_txt() -> PlainTextResponse:
    return PlainTextResponse(
        "User-agent: *\nAllow: /\nDisallow: /admin\nDisallow: /api/admin/\nDisallow: /health\nSitemap: /sitemap.xml\n",
        media_type="text/plain",
    )


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap_xml(request: Request) -> Response:
    base = str(request.base_url).rstrip("/")
    routes = ["/", "/partnerek", "/bemutatkozas", "/jatekmodok", "/kitpvp", "/kingdoms", "/smp", "/minigames", "/oneblock", "/skypvp", "/duels", "/egyeb", "/eula", "/adatkezeles", "/sutik", "/impresszum"]
    urls = "".join(f"<url><loc>{html.escape(base + route)}</loc></url>" for route in routes)
    body = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    return Response(content=body, media_type="application/xml")


@app.get("/health", include_in_schema=False)
def health() -> dict[str, Any]:
    stats = db.get_stats()
    bridge = db.get_bridge_status()
    return {
        "status": "ok",
        "build": BUILD_VERSION,
        "partners": stats["total"],
        "categories": len(stats["categories"]),
        "bridge_enabled": bool(settings.bot_bridge_token),
        "bot_transport_online": bridge["transport_online"],
        "discord_connected": bridge["discord_connected"],
        "bot_last_seen_at": bridge["last_seen_at"],
        "bot_last_seen_seconds_ago": bridge.get("last_seen_seconds_ago"),
    }
