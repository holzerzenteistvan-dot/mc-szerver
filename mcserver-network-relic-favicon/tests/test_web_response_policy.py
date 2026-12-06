from __future__ import annotations

import asyncio

import httpx

from web.app import app


def test_site_api_has_current_build_and_no_cache() -> None:
    async def scenario() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            response = await client.get("/api/site")
        assert response.status_code == 200
        assert response.json()["build"] == "2026.12.06-v22-structured-server-profiles"
        assert response.headers["cache-control"].startswith("no-store")
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"

    asyncio.run(scenario())


def test_versioned_frontend_assets_are_compressed_and_cacheable() -> None:
    async def scenario() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            response = await client.get(
                "/static/atlas.css?v=20261206-v22-structured-server-profiles",
                headers={"Accept-Encoding": "gzip"},
            )
        assert response.status_code == 200
        assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
        assert response.headers.get("content-encoding") == "gzip"
        assert "--ink" in response.text

    asyncio.run(scenario())


def test_bridge_rejects_malformed_snapshot_before_database_write() -> None:
    async def scenario() -> None:
        from core.config import settings

        original_token = settings.bot_bridge_token
        object.__setattr__(settings, "bot_bridge_token", "test-bridge-secret")
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                response = await client.post(
                    "/api/bridge/heartbeat",
                    headers={"X-Bridge-Token": "test-bridge-secret"},
                    json={
                        "bot": {"discord_connected": True, "guild_count": 0},
                        "sync": {},
                        "snapshot": {"categories": [None], "partners": []},
                    },
                )
            assert response.status_code == 400
            assert "objektum" in response.json()["detail"]
        finally:
            object.__setattr__(settings, "bot_bridge_token", original_token)

    asyncio.run(scenario())


def test_admin_cookie_is_secure_behind_https_reverse_proxy() -> None:
    async def scenario() -> None:
        from core.config import settings

        original_password = settings.admin_password
        object.__setattr__(settings, "admin_password", "A-strong-example-password-123")
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                response = await client.post(
                    "/api/admin/login",
                    headers={"x-forwarded-proto": "https"},
                    json={"password": "A-strong-example-password-123"},
                )
            assert response.status_code == 200
            set_cookie = response.headers.get("set-cookie", "").lower()
            assert "secure" in set_cookie
            assert "httponly" in set_cookie
            assert "samesite=strict" in set_cookie
        finally:
            object.__setattr__(settings, "admin_password", original_password)

    asyncio.run(scenario())


def test_all_public_routes_render_with_isolated_database(tmp_path) -> None:
    async def scenario() -> None:
        from core.config import settings

        original_path = settings.database_path
        object.__setattr__(settings, "database_path", tmp_path / "route-smoke.db")
        try:
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://testserver",
                ) as client:
                    routes = [
                        "/", "/partnerek", "/bemutatkozas", "/jatekmodok",
                        "/kitpvp", "/kingdoms", "/smp", "/minigames",
                        "/oneblock", "/skypvp", "/duels", "/egyeb",
                        "/admin", "/eula", "/adatkezeles", "/sutik",
                        "/impresszum", "/robots.txt", "/sitemap.xml", "/health",
                    ]
                    for route in routes:
                        response = await client.get(route)
                        assert response.status_code == 200, f"{route}: {response.status_code}"
                    category = await client.get("/kitpvp")
                    assert 'data-page="kitpvp"' in category.text
                    about = await client.get("/bemutatkozas")
                    assert 'data-page="home"' in about.text
        finally:
            object.__setattr__(settings, "database_path", original_path)

    asyncio.run(scenario())
