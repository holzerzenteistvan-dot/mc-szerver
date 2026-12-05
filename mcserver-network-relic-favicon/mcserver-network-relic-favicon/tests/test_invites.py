from __future__ import annotations

import asyncio

import httpx

from bot.invites import InviteResolver, extract_invite_links, invite_code_from_url


def test_invite_parsing_rejects_untrusted_hosts() -> None:
    assert invite_code_from_url("https://discord.gg/exampleCode") == "exampleCode"
    assert invite_code_from_url("discord.com/invite/exampleCode") == "exampleCode"
    assert invite_code_from_url("https://discord.gg.evil.test/exampleCode") is None
    assert invite_code_from_url("javascript://discord.gg/exampleCode") is None
    assert extract_invite_links("Join: discord.gg/abc and https://discord.com/invite/xyz") == [
        {"code": "abc", "url": "https://discord.gg/abc"},
        {"code": "xyz", "url": "https://discord.gg/xyz"},
    ]


def test_invite_resolver_honors_retry_after_and_caches_success() -> None:
    async def scenario() -> None:
        calls = 0
        delays: list[float] = []

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if calls == 1:
                return httpx.Response(
                    429,
                    headers={"Retry-After": "2.5"},
                    json={"message": "rate limited", "retry_after": 2.5},
                    request=request,
                )
            return httpx.Response(
                200,
                json={
                    "guild": {"id": "123456789", "name": "Teszt SMP", "icon": "abc123"},
                    "approximate_member_count": 234,
                    "approximate_presence_count": 41,
                },
                request=request,
            )

        resolver = InviteResolver()
        await resolver.client.aclose()
        resolver.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        resolver.min_interval_seconds = 0

        async def fake_sleep(seconds: float) -> None:
            delays.append(seconds)

        async def no_wait_for_slot() -> None:
            return None

        resolver._sleep = fake_sleep  # type: ignore[method-assign]
        resolver._wait_for_request_slot = no_wait_for_slot  # type: ignore[method-assign]
        try:
            result = await resolver.resolve("exampleCode")
            cached = await resolver.resolve("exampleCode")
            assert result["valid"] is True
            assert result["guild_id"] == "123456789"
            assert result["member_count"] == 234
            assert result["online_count"] == 41
            assert cached == result
            assert calls == 2, "the second resolve must use the in-memory TTL cache"
            assert 2.5 in delays, "the full Retry-After value must be respected"
        finally:
            await resolver.close()

    asyncio.run(scenario())


def test_invite_resolver_caches_not_found_with_short_ttl() -> None:
    async def scenario() -> None:
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(404, json={"message": "Unknown Invite"}, request=request)

        resolver = InviteResolver()
        await resolver.client.aclose()
        resolver.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        resolver.min_interval_seconds = 0
        try:
            first = await resolver.resolve("missingCode")
            second = await resolver.resolve("missingCode")
            assert first["valid"] is False
            assert second == first
            assert calls == 1
        finally:
            await resolver.close()

    asyncio.run(scenario())
