from __future__ import annotations

from core import db
from core.structured_data import clean_human_description, extract_server_fields, is_metadata_dump
from web.api import _public_partner


def test_extracts_labelled_server_facts_from_discord_embed() -> None:
    source = (
        "**SZERVER IP-CÍME** `play.example.hu` "
        "**TÁMOGATOTT VERZIÓ** `1.20.4-1.21.11` "
        "**SZERVER ÁLLAPOTA** `Karbantartás` "
        "**JÁTÉKOSOK** `12 / 100` "
        "**JÁTÉKMÓD** `Kingdoms`"
    )
    facts = extract_server_fields(source)

    assert facts["server_address"] == "play.example.hu"
    assert facts["minecraft_version"] == "1.20.4–1.21.11"
    assert facts["server_status"] == "Karbantartás"
    assert facts["minecraft_players"] == "12 / 100"
    assert facts["game_mode"] == "Kingdoms"
    # The processor feeds this extracted value into its source-category matcher.
    assert facts["game_mode"] == "Kingdoms"


def test_metadata_labels_are_not_rendered_as_description() -> None:
    bad = "TÁMOGATOTT VERZIÓ SZERVER ÁLLAPOTA"
    assert is_metadata_dump(bad)
    assert clean_human_description(bad) == ""


def test_public_partner_payload_contains_structured_facts() -> None:
    row = {
        "id": 5, "name": "Example Network", "description": "TÁMOGATOTT VERZIÓ SZERVER ÁLLAPOTA",
        "minecraft_version": "1.21.11", "minecraft_players": "12 / 100",
        "server_status": "Online", "server_address": "play.example.hu",
        "platform": "Java", "website_url": "https://example.hu",
        "category": "kingdoms", "categories": ["kingdoms"], "tags": ["PvP"],
        "invite_code": "abc123", "icon_url": None, "member_count": 45, "online_count": 20,
        "status": "active", "confidence": 0.9, "created_at": "2026-12-06T00:00:00+00:00",
    }
    payload = _public_partner(row)
    assert payload["description"] == ""
    assert payload["minecraft_version"] == "1.21.11"
    assert payload["minecraft_players"] == "12 / 100"
    assert payload["server_status"] == "Online"
    assert payload["server_address"] == "play.example.hu"
    assert payload["platform"] == "Java"
    assert payload["website_url"] == "https://example.hu"


def test_partner_insert_persists_structured_fields_and_searches_them(tmp_path) -> None:
    from core.config import settings

    original_path = settings.database_path
    object.__setattr__(settings, "database_path", tmp_path / "structured.db")
    try:
        db.initialize_database()
        facts = extract_server_fields(
            "**SZERVER IP-CÍME** `play.example.hu` **TÁMOGATOTT VERZIÓ** `1.21.11` "
            "**SZERVER ÁLLAPOTA** `Online` **JÁTÉKOSOK** `12 / 100` **JÁTÉKMÓD** `KitPvP`"
        )
        created, ids = db.replace_message_partners(
            "message-structured", "channel-structured", [{
                "name": "Example Network", "description": "", "category": "kitpvp", "categories": ["kitpvp"],
                "tags": ["PvP"], "invite_code": "abc123", "invite_url": "https://discord.gg/abc123",
                "discord_guild_id": "123456", "icon_url": None, "member_count": 45, "online_count": 20,
                "minecraft_version": facts["minecraft_version"], "minecraft_players": facts["minecraft_players"],
                "server_status": facts["server_status"], "server_address": facts["server_address"],
                "platform": "Java", "website_url": None, "confidence": 0.9, "link_valid": True,
            }], "done", {}, 0,
        )
        assert created == 1
        partner = db.get_partner(ids[0])
        assert partner["minecraft_players"] == "12 / 100"
        assert partner["minecraft_version"] == "1.21.11"
        assert len(db.list_partners(query="play.example.hu", include_expired=True)) == 1
        assert len(db.list_partners(query="1.21.11", include_expired=True)) == 1
    finally:
        object.__setattr__(settings, "database_path", original_path)


def test_bridge_snapshot_transfers_and_preserves_structured_facts(tmp_path) -> None:
    from core.config import settings

    original_path = settings.database_path
    object.__setattr__(settings, "database_path", tmp_path / "bridge-structured.db")
    try:
        db.initialize_database()
        categories = [{"key": "kitpvp", "name": "KitPvP", "emoji": "⚡", "color": "#e2a932", "sort_order": 10}]
        partner = {
            "id": "local-partner-10", "name": "Bridge Network", "description": "",
            "category": "kitpvp", "categories": ["kitpvp"], "tags": [],
            "invite_code": "bridge123", "invite_url": "https://discord.gg/bridge123",
            "discord_guild_id": "987654321", "icon_url": None, "member_count": 30, "online_count": 12,
            "minecraft_version": "1.21.11", "minecraft_players": "12 / 100", "server_status": "Online",
            "server_address": "play.bridge.example", "platform": "Java", "website_url": None,
            "source_message_id": "source-msg", "source_channel_id": "source-channel",
            "status": "active", "manual_fields": [], "confidence": 0.9, "link_status": "valid",
        }
        db.apply_bridge_snapshot(categories, [partner])
        rows = db.list_partners(include_all=True)
        assert len(rows) == 1
        assert rows[0]["minecraft_players"] == "12 / 100"
        assert rows[0]["server_address"] == "play.bridge.example"

        partial = {**partner, "minecraft_version": None, "minecraft_players": None, "server_status": None, "server_address": None}
        db.apply_bridge_snapshot(categories, [partial])
        preserved = db.list_partners(include_all=True)[0]
        assert preserved["minecraft_version"] == "1.21.11"
        assert preserved["minecraft_players"] == "12 / 100"
        assert preserved["server_status"] == "Online"
        assert preserved["server_address"] == "play.bridge.example"
    finally:
        object.__setattr__(settings, "database_path", original_path)


def test_server_card_renders_metadata_rows_and_not_field_labels_as_description() -> None:
    from web.app import _server_card

    partner = {
        "id": 5, "name": "Example Network", "description": "TÁMOGATOTT VERZIÓ SZERVER ÁLLAPOTA",
        "minecraft_version": "1.21.11", "minecraft_players": "12 / 100", "server_status": "Online",
        "server_address": "play.example.hu", "platform": "Java", "website_url": None,
        "category": "kingdoms", "categories": ["kingdoms"], "tags": [], "invite_code": "abc123",
        "invite_url": "https://discord.gg/abc123", "icon_url": None, "member_count": 45,
        "online_count": 20, "status": "active",
    }
    html = _server_card(partner, {"kingdoms": {"name": "Kingdoms", "color": "#bd8755"}})
    assert "Minecraft-játékosok" in html
    assert "Szerver állapota" in html
    assert "Minecraft-verzió" in html
    assert "Szervercím" in html
    assert "Játékmód" in html
    assert "TÁMOGATOTT VERZIÓ SZERVER ÁLLAPOTA" not in html
    assert "online a Discordon" in html


def test_explicit_game_mode_values_map_to_site_categories(monkeypatch) -> None:
    import sys
    import types

    fake_groq = types.ModuleType("groq")
    fake_groq.APIConnectionError = type("APIConnectionError", (Exception,), {})
    fake_groq.APIStatusError = type("APIStatusError", (Exception,), {})
    fake_groq.AsyncGroq = type("AsyncGroq", (), {})
    monkeypatch.setitem(sys.modules, "groq", fake_groq)

    from bot.processor import detect_content_categories

    allowed = {"kitpvp", "kingdoms", "smp", "minigames", "oneblock", "skypvp", "duels", "other"}
    cases = {
        "OpKitPvP": ["kitpvp"],
        "Kingdoms": ["kingdoms"],
        "SMP": ["smp"],
        "BedWars": ["minigames"],
        "OneBlock": ["oneblock"],
        "SkyPvP": ["skypvp"],
        "Practice": ["duels"],
        "SMP, Kingdoms": ["smp", "kingdoms"],
    }
    for mode, expected in cases.items():
        source = f"**JÁTÉKMÓD** `{mode}`"
        facts = extract_server_fields(source)
        assert detect_content_categories(source, allowed) == expected
        assert facts["game_mode"] == mode


def test_plugin_studio_is_not_classified_by_plugin_game_mode_mentions(monkeypatch) -> None:
    import sys
    import types

    fake_groq = types.ModuleType("groq")
    fake_groq.APIConnectionError = type("APIConnectionError", (Exception,), {})
    fake_groq.APIStatusError = type("APIStatusError", (Exception,), {})
    fake_groq.AsyncGroq = type("AsyncGroq", (), {})
    monkeypatch.setitem(sys.modules, "groq", fake_groq)

    from bot.processor import detect_content_categories

    allowed = {"kitpvp", "kingdoms", "smp", "minigames", "oneblock", "skypvp", "duels", "other"}
    plugin_ad = (
        "SOLAR STUDIOS – Minecraft Plugin Fejlesztés. A Solar Studios egy aktív "
        "Minecraft fejlesztőcsapat, amely Kingdoms és SMP pluginokat készít."
    )
    assert detect_content_categories(plugin_ad, allowed) == []


def test_freeform_server_ad_requires_one_unambiguous_mode(monkeypatch) -> None:
    import sys
    import types

    fake_groq = types.ModuleType("groq")
    fake_groq.APIConnectionError = type("APIConnectionError", (Exception,), {})
    fake_groq.APIStatusError = type("APIStatusError", (Exception,), {})
    fake_groq.AsyncGroq = type("AsyncGroq", (), {})
    monkeypatch.setitem(sys.modules, "groq", fake_groq)

    from bot.processor import detect_content_categories

    allowed = {"kitpvp", "kingdoms", "smp", "minigames", "oneblock", "skypvp", "duels", "other"}
    assert detect_content_categories("Strivex SMP – ranked SMP szerver, eventekkel", allowed) == ["smp"]
    # Multiple mode names in an unlabelled paragraph are not proof that the
    # community operates every mentioned mode. An explicit JÁTÉKMÓD field is
    # required to assign multiple categories.
    assert detect_content_categories("Minecraft szerverünk Kingdoms és SMP pluginokat kínál", allowed) == []
    assert detect_content_categories("Szerverünkön nem SMP, hanem Kingdoms játékmód van.", allowed) == ["kingdoms"]


def test_ai_tags_must_be_specific_and_present_in_source(monkeypatch) -> None:
    import sys
    import types

    fake_groq = types.ModuleType("groq")
    fake_groq.APIConnectionError = type("APIConnectionError", (Exception,), {})
    fake_groq.APIStatusError = type("APIStatusError", (Exception,), {})
    fake_groq.AsyncGroq = type("AsyncGroq", (), {})
    monkeypatch.setitem(sys.modules, "groq", fake_groq)

    from bot.processor import clean_partner_tags

    assert clean_partner_tags(
        ["SMP", "event", "community", "ranked", "economy", "crossplay"],
        "Ranked SMP szerver, gazdasággal és eventekkel.",
    ) == ["ranked"]


def test_explicit_mode_field_overrides_conflicting_ai_or_channel_hint(monkeypatch) -> None:
    import sys
    import types

    fake_groq = types.ModuleType("groq")
    fake_groq.APIConnectionError = type("APIConnectionError", (Exception,), {})
    fake_groq.APIStatusError = type("APIStatusError", (Exception,), {})
    fake_groq.AsyncGroq = type("AsyncGroq", (), {})
    monkeypatch.setitem(sys.modules, "groq", fake_groq)

    from bot.processor import resolve_message_categories

    allowed = {"kitpvp", "kingdoms", "smp", "minigames", "oneblock", "skypvp", "duels", "other"}
    source = "**JÁTÉKMÓD** `SMP`\nMinecraft SMP szerverünk."
    facts = extract_server_fields(source)
    assert resolve_message_categories(source, facts, "kitpvp", allowed) == ["smp"]


def test_unlabeled_plugin_service_falls_back_to_other_not_ai_category(monkeypatch) -> None:
    import sys
    import types

    fake_groq = types.ModuleType("groq")
    fake_groq.APIConnectionError = type("APIConnectionError", (Exception,), {})
    fake_groq.APIStatusError = type("APIStatusError", (Exception,), {})
    fake_groq.AsyncGroq = type("AsyncGroq", (), {})
    monkeypatch.setitem(sys.modules, "groq", fake_groq)

    from bot.processor import resolve_message_categories

    allowed = {"kitpvp", "kingdoms", "smp", "minigames", "oneblock", "skypvp", "duels", "other"}
    source = "Solar Studios Minecraft Plugin Fejlesztés; aktív Minecraft fejlesztőcsapat, SMP és Kingdoms pluginokat készítünk."
    facts = extract_server_fields(source)
    assert resolve_message_categories(source, facts, "smp", allowed) == ["other"]


def test_reprocessing_message_replaces_its_old_category_links(tmp_path) -> None:
    from core.config import settings

    original_path = settings.database_path
    object.__setattr__(settings, "database_path", tmp_path / "category-reprocess.db")
    try:
        db.initialize_database()
        base = {
            "name": "Mode Test Network", "description": "", "category": "kingdoms",
            "categories": ["kingdoms", "smp"], "tags": [], "invite_code": "modetest1",
            "invite_url": "https://discord.gg/modetest1", "discord_guild_id": "123450001",
            "confidence": 0.9, "link_valid": True,
        }
        created, ids = db.replace_message_partners("mode-message", "mode-channel", [base])
        assert created == 1
        assert set(db.get_partner(ids[0])["categories"]) == {"kingdoms", "smp"}

        corrected = {**base, "category": "smp", "categories": ["smp"]}
        db.replace_message_partners("mode-message", "mode-channel", [corrected])
        current = db.get_partner(ids[0])
        assert current["categories"] == ["smp"]
        assert current["category"] == "smp"
    finally:
        object.__setattr__(settings, "database_path", original_path)
