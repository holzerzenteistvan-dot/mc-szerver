from __future__ import annotations

import pytest

from core import db
from core.config import settings


@pytest.fixture
def isolated_database(tmp_path):
    database_path = tmp_path / "partners-test.db"
    original_path = settings.database_path
    object.__setattr__(settings, "database_path", database_path)
    try:
        db.initialize_database()
        yield database_path
    finally:
        object.__setattr__(settings, "database_path", original_path)


def partner_item(invite_code: str) -> dict:
    return {
        "name": "Example SMP",
        "source_name": "Example SMP",
        "description": "Magyar túlélő Minecraft-közösség.",
        "category": "smp",
        "categories": ["smp"],
        "tags": ["survival"],
        "confidence": 0.95,
        "invite_code": invite_code,
        "invite_url": f"https://discord.gg/{invite_code}",
        "discord_guild_id": "900000000000000001",
        "icon_url": None,
        "member_count": 120,
        "online_count": 18,
        "link_valid": True,
    }


def test_deleted_source_keeps_partner_until_last_ad_is_gone(isolated_database) -> None:
    created, ids = db.replace_message_partners("1001", "2001", [partner_item("inviteOne")])
    assert created == 1
    partner_id = ids[0]

    _, second_ids = db.replace_message_partners("1002", "2002", [partner_item("inviteTwo")])
    assert second_ids == [partner_id]
    assert len(db.get_channel_partner_source_message_ids("2001")) == 1

    db.remove_message_source("1001")
    partner = db.get_partner(partner_id)
    assert partner is not None
    assert partner["status"] == "active"

    db.remove_message_source("1002")
    partner = db.get_partner(partner_id)
    assert partner is not None
    assert partner["status"] == "deleted"
    assert db.list_partners() == []


def test_complete_history_reconciliation_removes_missing_ad(isolated_database) -> None:
    _, ids = db.replace_message_partners("3001", "4001", [partner_item("inviteThree")])
    partner_id = ids[0]
    candidates = db.get_channel_partner_source_message_ids("4001")
    assert candidates == ["3001"]

    result = db.reconcile_missing_channel_sources("4001", candidates, seen_message_ids=set())
    assert result == {"messages": 1, "partners": 1}
    partner = db.get_partner(partner_id)
    assert partner is not None and partner["status"] == "deleted"


def test_history_scan_with_still_existing_ad_does_not_remove_partner(isolated_database) -> None:
    _, ids = db.replace_message_partners("5001", "6001", [partner_item("inviteFour")])
    partner_id = ids[0]
    candidates = db.get_channel_partner_source_message_ids("6001")

    result = db.reconcile_missing_channel_sources("6001", candidates, seen_message_ids={"5001"})
    assert result == {"messages": 0, "partners": 0}
    partner = db.get_partner(partner_id)
    assert partner is not None and partner["status"] == "active"


def test_bridge_online_threshold_tracks_configured_heartbeat_interval(isolated_database) -> None:
    from datetime import datetime, timedelta, timezone
    import sqlite3

    from core.config import settings

    db.record_bridge_heartbeat(
        {"discord_connected": True, "guild_count": 1, "user": "TestBot"},
        {"status": "running"},
    )
    online = db.get_bridge_status()
    assert online["transport_online"] is True
    assert online["discord_connected"] is True
    assert online["last_seen_seconds_ago"] is not None

    old_interval = settings.bot_bridge_interval
    object.__setattr__(settings, "bot_bridge_interval", 60)
    try:
        stale_time = (datetime.now(timezone.utc) - timedelta(seconds=150)).isoformat()
        with sqlite3.connect(settings.database_path) as connection:
            connection.execute("UPDATE bot_bridge_state SET last_seen_at = ? WHERE id = 1", (stale_time,))
        # 60-second polling allows up to 3 * interval + 15 seconds of lag.
        assert db.get_bridge_status()["transport_online"] is True
    finally:
        object.__setattr__(settings, "bot_bridge_interval", old_interval)
