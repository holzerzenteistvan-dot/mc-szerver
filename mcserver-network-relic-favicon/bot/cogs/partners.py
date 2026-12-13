from __future__ import annotations

import asyncio
import logging
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands, tasks

from bot.backfill import BackfillRunner
from bot.processor import PartnerProcessor
from core import db
from core.config import settings

logger = logging.getLogger(__name__)


def _is_admin(interaction: discord.Interaction) -> bool:
    if not settings.admin_role_ids or not isinstance(interaction.user, discord.Member):
        return False
    return any(role.id in settings.admin_role_ids for role in interaction.user.roles)


async def partner_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    if not _is_admin(interaction):
        return []
    rows = await asyncio.to_thread(db.get_partner_name_matches, current)
    return [
        app_commands.Choice(name=f"{row['name'][:82]} · #{row['id']}", value=str(row["id"]))
        for row in rows[:25]
    ]


async def category_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    if not _is_admin(interaction):
        return []
    categories = await asyncio.to_thread(db.get_categories)
    query = current.casefold()
    return [
        app_commands.Choice(name=f"{row['emoji']} {row['name']}", value=row["key"])
        for row in categories
        if query in row["name"].casefold() or query in row["key"].casefold()
    ][:25]


BRAND = discord.Color(0xC9804A)


def _card(text: str) -> discord.Embed:
    embed = discord.Embed(description=text, color=BRAND)
    embed.set_footer(text="MCSERVER NETWORK┃HU")
    return embed


class PartnerGroup(app_commands.Group):
    def __init__(self, cog: "PartnerCog") -> None:
        self.cog = cog
        super().__init__(name="partner", description="Partnerhirdetések kezelése")

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if _is_admin(interaction):
            return True
        await interaction.response.send_message(
            embed=_card("Ehhez a parancshoz nincs jogosultságod."), ephemeral=True
        )
        return False

    @app_commands.command(name="szinkron", description="Újra feldolgozza a partnercsatornák teljes előzményét.")
    async def szinkron(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        task = asyncio.create_task(self.cog.backfill.run(force_reprocess=True))
        await asyncio.sleep(0)
        state = "elindult" if not task.done() else "sorba került"
        await interaction.followup.send(
            embed=_card(f"A teljes előzmény újrafeldolgozása {state}.\n"
            "A részletes állapotot az adminfelület Áttekintés oldalán követheted.\n"
            "A Groq kvótakorlátja esetén a bot helyi kategorizálással folytatja, ezért a partnerhirdetések nem vesznek el."),
            ephemeral=True,
        )

    @app_commands.command(name="kategoria", description="Megváltoztatja egy partner kategóriáját.")
    @app_commands.describe(partner="A módosítandó partner", uj_kategoria="Az új kategória")
    @app_commands.autocomplete(partner=partner_autocomplete, uj_kategoria=category_autocomplete)
    async def kategoria(self, interaction: discord.Interaction, partner: str, uj_kategoria: str) -> None:
        if not partner.isdigit():
            await interaction.response.send_message(embed=_card("Válassz egy érvényes partnert a listából."), ephemeral=True)
            return
        partner_id = int(partner)
        categories = await asyncio.to_thread(db.get_categories)
        category_item = next((item for item in categories if item["key"] == uj_kategoria), None)
        if category_item is None:
            await interaction.response.send_message(embed=_card("Ilyen kategória nem létezik."), ephemeral=True)
            return
        updated = await asyncio.to_thread(db.set_partner_category, partner_id, uj_kategoria)
        if not updated:
            await interaction.response.send_message(embed=_card("A partner nem található."), ephemeral=True)
            return
        await interaction.response.send_message(
            embed=_card(f"A **{updated['name']}** partner kategóriája módosult erre: **{category_item['name']}**."),
            ephemeral=True,
        )

    @app_commands.command(name="elrejtes", description="Elrejti a kiválasztott partnert a weboldalról.")
    @app_commands.describe(partner="Az elrejtendő partner")
    @app_commands.autocomplete(partner=partner_autocomplete)
    async def elrejtes(self, interaction: discord.Interaction, partner: str) -> None:
        if not partner.isdigit():
            await interaction.response.send_message(embed=_card("Válassz egy érvényes partnert a listából."), ephemeral=True)
            return
        updated = await asyncio.to_thread(db.set_partner_status, int(partner), False)
        if not updated:
            await interaction.response.send_message(embed=_card("A partner nem található."), ephemeral=True)
            return
        await interaction.response.send_message(embed=_card(f"A **{updated['name']}** partner elrejtve."), ephemeral=True)

    @app_commands.command(name="megjelenites", description="Újra megjeleníti a korábban elrejtett partnert.")
    @app_commands.describe(partner="A megjelenítendő partner")
    @app_commands.autocomplete(partner=partner_autocomplete)
    async def megjelenites(self, interaction: discord.Interaction, partner: str) -> None:
        if not partner.isdigit():
            await interaction.response.send_message(embed=_card("Válassz egy érvényes partnert a listából."), ephemeral=True)
            return
        updated = await asyncio.to_thread(db.set_partner_status, int(partner), True)
        if not updated:
            await interaction.response.send_message(embed=_card("A partner nem található."), ephemeral=True)
            return
        await interaction.response.send_message(embed=_card(f"A **{updated['name']}** partner ismét megjelenik."), ephemeral=True)

    @app_commands.command(name="lista", description="Listázza az összes partnert kategóriák szerint.")
    async def lista(self, interaction: discord.Interaction) -> None:
        rows = await asyncio.to_thread(db.list_partners, True)
        categories = await asyncio.to_thread(db.get_categories)
        embed = discord.Embed(title="Partnerlista", color=BRAND, timestamp=discord.utils.utcnow())
        for category in categories:
            members = [
                row for row in rows
                if category["key"] in row.get("categories", [row["category"]])
                and row["status"] != "deleted"
            ]
            if not members:
                continue
            lines = []
            for row in members[:10]:
                state = " · rejtett" if row["status"] == "hidden" else (" · lejárt meghívó" if row["link_status"] == "expired" else "")
                lines.append(f"• **{row['name'][:72]}**{state} (`#{row['id']}`)")
            if len(embed.fields) < 25:
                embed.add_field(name=f"{category['emoji']} {category['name']} ({len(members)})", value="\n".join(lines), inline=False)
        if not embed.fields:
            embed.description = "Még nincs partner a nyilvántartásban."
        embed.set_footer(text="MCSERVER NETWORK┃HU")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="statisztika", description="Megmutatja a partnerek és a feldolgozási hibák statisztikáját.")
    async def statisztika(self, interaction: discord.Interaction) -> None:
        stats = await asyncio.to_thread(db.get_stats)
        lines = [f"{item['emoji']} **{item['name']}:** {item['count']}" for item in stats["categories"]]
        embed = discord.Embed(title="Partnerstatisztika", color=BRAND, timestamp=discord.utils.utcnow())
        embed.description = "\n".join(lines) or "Nincsenek kategóriák."
        embed.add_field(name="Megjelenő partnerek", value=str(stats["total"]))
        embed.add_field(name="Lejárt meghívók", value=str(stats["expired"]))
        embed.add_field(name="Feldolgozási hibák", value=str(stats["failed_messages"]))
        embed.set_footer(text="MCSERVER NETWORK┃HU")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="kategoria_hozzaad", description="Új partnerkategóriát hoz létre.")
    @app_commands.describe(kulcs="Angol kategóriakulcs", nev="Magyar megjelenített név", emodzsi="Kategóriaemodzsi", szin="Hex szín, például #5865F2")
    async def kategoria_hozzaad(
        self, interaction: discord.Interaction, kulcs: str, nev: str, emodzsi: str = "📁", szin: str = "#8993a4"
    ) -> None:
        from core.models import CategoryCreate
        try:
            item = CategoryCreate(key=kulcs, name=nev, emoji=emodzsi, color=szin, sort_order=100)
            await asyncio.to_thread(db.create_category, item.model_dump())
        except Exception as exc:
            logger.warning("Kategória létrehozása sikertelen: %s", type(exc).__name__)
            await interaction.response.send_message(embed=_card("A kategória nem hozható létre. Ellenőrizd a kulcsot, a színt és azt, hogy létezik-e már."), ephemeral=True)
            return
        await interaction.response.send_message(embed=_card(f"A(z) **{item.name}** kategória létrejött."), ephemeral=True)

    @app_commands.command(name="kategoria_atnevez", description="Átnevezi egy meglévő kategória megjelenített nevét.")
    @app_commands.describe(kulcs="A kategória kulcsa", uj_nev="Az új magyar név")
    async def kategoria_atnevez(self, interaction: discord.Interaction, kulcs: str, uj_nev: str) -> None:
        cleaned_name = uj_nev.strip()[:60]
        if not cleaned_name:
            await interaction.response.send_message(embed=_card("A kategória neve nem lehet üres."), ephemeral=True)
            return
        ok = await asyncio.to_thread(db.update_category, kulcs, {"name": cleaned_name})
        if not ok:
            await interaction.response.send_message(embed=_card("A kategória nem található."), ephemeral=True)
            return
        await interaction.response.send_message(embed=_card("A kategória neve frissült."), ephemeral=True)

    @app_commands.command(name="kategoria_torles", description="Töröl egy üres kategóriát.")
    @app_commands.describe(kulcs="A törlendő kategória kulcsa")
    async def kategoria_torles(self, interaction: discord.Interaction, kulcs: str) -> None:
        ok = await asyncio.to_thread(db.delete_category, kulcs)
        if not ok:
            await interaction.response.send_message(embed=_card("A kategória nem található, vagy még partnerek tartoznak hozzá."), ephemeral=True)
            return
        await interaction.response.send_message(embed=_card("A kategória törölve."), ephemeral=True)


class PartnerCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.processor = PartnerProcessor()
        self.backfill = BackfillRunner(bot, self.processor)
        self.group = PartnerGroup(self)
        self.last_resync_request = ""

    async def cog_load(self) -> None:
        self.bot.tree.add_command(self.group)
        # Compare the durable request timestamp with its durable acknowledgement.
        # This catches a resync requested while the bot was offline.
        self.last_resync_request = await asyncio.to_thread(
            db.get_setting, "resync_acknowledged_at", ""
        )
        self.watch_resync_requests.start()
        self.retry_ai_queue.start()
        self.reconcile_deleted_ads.start()
        self.weekly_refresh.start()

    async def cog_unload(self) -> None:
        self.watch_resync_requests.cancel()
        self.retry_ai_queue.cancel()
        self.reconcile_deleted_ads.cancel()
        self.weekly_refresh.cancel()
        self.bot.tree.remove_command("partner", type=discord.AppCommandType.chat_input)
        await self.processor.close()

    def schedule_startup_backfill(self) -> None:
        if not settings.partner_channel_ids:
            logger.warning("Nincs beállítva partnerfigyelt csatorna.")
            return
        if not hasattr(self, "backfill_task") or self.backfill_task.done():
            sync_state = db.get_sync_status()
            current_status = sync_state.get("status", "idle")
            # A completed history scan does not need to be repeated on every
            # Discord reconnect. Resume only an interrupted or pending scan.
            has_pending_messages = int(sync_state.get("pending_messages", 0)) > 0
            if current_status not in {"idle", "queued", "running", "interrupted", "failed"} and not has_pending_messages:
                logger.info("A korábbi előzmény-szinkron már befejeződött; csak az új üzeneteket figyeljük.")
                return
            resume_force = bool(
                sync_state.get("force_reprocess")
                and current_status in {"queued", "running", "interrupted"}
            )
            self.backfill_task = asyncio.create_task(
                self.backfill.run(force_reprocess=resume_force)
            )

    def _push_to_web(self) -> None:
        bridge = getattr(self.bot, "bridge", None)
        if bridge is not None:
            bridge.request_push()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.channel.id not in settings.partner_channel_ids:
            return
        await self.processor.process_message(message, live=True)
        self._push_to_web()

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if after.author.bot or after.channel.id not in settings.partner_channel_ids:
            return
        await self.processor.process_message(after, live=True)
        self._push_to_web()

    @commands.Cog.listener()
    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent) -> None:
        if payload.channel_id not in settings.partner_channel_ids or payload.cached_message is not None:
            return
        try:
            channel = self.bot.get_channel(payload.channel_id)
            if channel is None:
                channel = await self.bot.fetch_channel(payload.channel_id)
            message = await channel.fetch_message(payload.message_id)
            if not message.author.bot:
                await self.processor.process_message(message, live=True)
                self._push_to_web()
        except discord.NotFound:
            return
        except discord.Forbidden:
            logger.warning("Nincs jogosultság a szerkesztett üzenet újraolvasásához.", extra={"event": "raw_edit_forbidden", "message_id": str(payload.message_id)})
        except discord.HTTPException:
            logger.exception("A szerkesztett üzenet nem olvasható be.", extra={"event": "raw_edit_failed", "message_id": str(payload.message_id)})

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message) -> None:
        if message.channel.id in settings.partner_channel_ids:
            await self.processor.delete_message(message.id)
            self._push_to_web()

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent) -> None:
        if payload.channel_id in settings.partner_channel_ids:
            await self.processor.delete_message(payload.message_id)
            self._push_to_web()

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(self, payload: discord.RawBulkMessageDeleteEvent) -> None:
        if payload.channel_id in settings.partner_channel_ids:
            await self.processor.delete_messages(payload.message_ids)
            self._push_to_web()

    @tasks.loop(hours=6)
    async def reconcile_deleted_ads(self) -> None:
        # Also catches posts deleted while this computer/bot was offline, when
        # Discord could not deliver a live on_raw_message_delete gateway event.
        await self.backfill.reconcile_deleted_sources()

    @reconcile_deleted_ads.before_loop
    async def before_reconcile_deleted_ads(self) -> None:
        await self.bot.wait_until_ready()

    @tasks.loop(seconds=5)
    async def watch_resync_requests(self) -> None:
        await asyncio.to_thread(db.set_setting, "bot_last_heartbeat", db.utc_now())
        requested = await asyncio.to_thread(db.get_resync_request)
        if requested and requested != self.last_resync_request:
            # Run the long history scan in its own task. The watcher remains
            # responsive, keeps the bot heartbeat fresh, and can queue another
            # request without blocking for the entire Discord history.
            task = asyncio.create_task(self.backfill.run(force_reprocess=True))
            await asyncio.sleep(0)
            await asyncio.to_thread(db.set_setting, "resync_acknowledged_at", requested)
            self.last_resync_request = requested
            logger.info(
                "Webes adminfelületről érkezett szinkronkérés átvéve.",
                extra={"event": "admin_resync_accepted", "task_created": not task.done()},
            )

    @watch_resync_requests.before_loop
    async def before_watch_resync_requests(self) -> None:
        await self.bot.wait_until_ready()


    @tasks.loop(seconds=20)
    async def retry_ai_queue(self) -> None:
        # Do not compete with the main backfill; one low-volume retry runs only
        # after the Discord history scan has released its lock.
        if self.backfill.lock.locked():
            return
        result = await self.processor.retry_pending_ai(self.bot, limit=1)
        if result.get("retried"):
            self._push_to_web()
            sync = await asyncio.to_thread(db.get_sync_status)
            await asyncio.to_thread(
                db.update_sync_status,
                deferred=int(sync.get("pending_ai", 0)),
                message=(
                    f"A Discord-előzmények feldolgozása kész. "
                    f"AI-újrapróbálásra váró üzenetek: {int(sync.get('pending_ai', 0))}."
                ),
            )

    @retry_ai_queue.before_loop
    async def before_retry_ai_queue(self) -> None:
        await self.bot.wait_until_ready()

    @tasks.loop(hours=168)
    async def weekly_refresh(self) -> None:
        await self.processor.refresh_invites()

    @weekly_refresh.before_loop
    async def before_weekly_refresh(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(PartnerCog(bot))
