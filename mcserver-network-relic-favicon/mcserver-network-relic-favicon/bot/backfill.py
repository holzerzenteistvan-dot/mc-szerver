from __future__ import annotations

import asyncio
import logging

import discord
from datetime import datetime, timezone
from typing import Any

from core import db
from core.config import settings

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class BackfillRunner:
    """Sequential, resumable history scanner with durable admin progress."""

    def __init__(self, bot: Any, processor: Any) -> None:
        self.bot = bot
        self.processor = processor
        self.lock = asyncio.Lock()
        self.pending_run = False
        self.pending_force_reprocess = False

    async def reconcile_deleted_sources(self) -> dict[str, int]:
        """Check only tracked source posts; remove confirmed Discord 404s."""
        if not settings.partner_channel_ids:
            return {"channels": 0, "failed_channels": 0, "messages_removed": 0, "partners_removed": 0}

        channels_checked = 0
        failed_channels = 0
        messages_removed = 0
        partners_removed = 0
        async with self.lock:
            for channel_id in settings.partner_channel_ids:
                candidates = await asyncio.to_thread(db.get_channel_partner_source_message_ids, channel_id)
                if not candidates:
                    continue

                missing_ids: list[str] = []
                channel_failed = False
                try:
                    channel = self.bot.get_channel(channel_id)
                    if channel is None:
                        channel = await self.bot.fetch_channel(channel_id)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    failed_channels += 1
                    logger.exception(
                        "A Discord-csatorna nem érhető el; a hozzá tartozó hirdetéseket nem töröljük.",
                        extra={"event": "source_reconcile_channel_unavailable", "channel_id": str(channel_id)},
                    )
                    continue

                for raw_message_id in candidates:
                    try:
                        message_id = int(raw_message_id)
                        await channel.fetch_message(message_id)
                    except asyncio.CancelledError:
                        raise
                    except discord.NotFound:
                        # A channel is known and accessible; a message-level 404 is
                        # definitive evidence that this tracked source post is gone.
                        missing_ids.append(str(raw_message_id))
                    except (discord.Forbidden, discord.HTTPException, ValueError, TypeError):
                        channel_failed = True
                        logger.warning(
                            "Egy Discord-hirdetés állapota nem ellenőrizhető; ezt a forrást megtartjuk.",
                            extra={"event": "source_reconcile_message_inconclusive", "channel_id": str(channel_id), "message_id": str(raw_message_id)},
                            exc_info=True,
                        )
                    except Exception:
                        channel_failed = True
                        logger.exception(
                            "Váratlan hiba történt egy Discord-hirdetés ellenőrzésekor; a forrást megtartjuk.",
                            extra={"event": "source_reconcile_message_error", "channel_id": str(channel_id), "message_id": str(raw_message_id)},
                        )

                if channel_failed:
                    failed_channels += 1
                else:
                    channels_checked += 1

                if missing_ids:
                    cleanup = await asyncio.to_thread(db.remove_message_sources, missing_ids)
                    messages_removed += int(cleanup.get("messages", 0))
                    partners_removed += int(cleanup.get("partners", 0))
                    logger.info(
                        "A Discordból eltűnt hirdetések eltávolítva a partneradatbázisból.",
                        extra={
                            "event": "deleted_ads_reconciled",
                            "channel_id": str(channel_id),
                            "messages_removed": cleanup.get("messages", 0),
                            "partners_affected": cleanup.get("partners", 0),
                        },
                    )

        await asyncio.to_thread(
            db.record_source_cleanup_result, messages_removed, channels_checked, failed_channels
        )
        logger.info(
            "A törölt hirdetések ellenőrzése befejeződött.",
            extra={
                "event": "source_reconcile_done",
                "channels_checked": channels_checked,
                "failed_channels": failed_channels,
                "messages_removed": messages_removed,
                "partners_removed": partners_removed,
            },
        )
        return {
            "channels": channels_checked,
            "failed_channels": failed_channels,
            "messages_removed": messages_removed,
            "partners_removed": partners_removed,
        }

    async def run(self, force_reprocess: bool = False) -> dict[str, Any]:
        if self.lock.locked():
            self.pending_run = True
            self.pending_force_reprocess = self.pending_force_reprocess or force_reprocess
            await asyncio.to_thread(
                db.update_sync_status,
                status="queued",
                force_reprocess=int(self.pending_force_reprocess),
                message="A szinkronizálási kérés sorban áll; az aktuális feldolgozás után automatikusan elindul.",
            )
            logger.info("A szinkronizálási kérés sorba került.", extra={"event": "backfill_queued"})
            return {"queued": True, "scanned": 0, "created": 0, "errors": 0, "reprocessed": 0}

        result: dict[str, Any] = {
            "queued": False, "scanned": 0, "created": 0, "errors": 0,
            "reprocessed": 0, "pending_ai": 0,
        }
        cleanup_channels_checked = 0
        cleanup_channels_failed = 0
        cleanup_messages_removed = 0
        async with self.lock:
            started_at = _now()
            await asyncio.to_thread(
                db.update_sync_status,
                status="running",
                force_reprocess=int(force_reprocess),
                scanned=0,
                processed=0,
                created=0,
                failed=0,
                deferred=0,
                current_channel_id="",
                message="A Discord-előzmények feldolgozása folyamatban van.",
                started_at=started_at,
                finished_at="",
            )
            try:
                for channel_id in settings.partner_channel_ids:
                    channel_succeeded = False
                    # Freeze the candidate set before scanning. Live messages arriving
                    # during the scan can therefore never be mistaken for deleted ads.
                    candidate_source_ids = await asyncio.to_thread(
                        db.get_channel_partner_source_message_ids, channel_id
                    )
                    candidate_source_id_set = set(candidate_source_ids)
                    for attempt in range(3):
                        try:
                            seen_source_ids: set[str] = set()
                            await self.bot.wait_until_ready()
                            channel = self.bot.get_channel(channel_id)
                            if channel is None:
                                channel = await self.bot.fetch_channel(channel_id)
                            await asyncio.to_thread(
                                db.update_sync_status,
                                current_channel_id=str(channel_id),
                                message=f"Csatorna feldolgozása: #{getattr(channel, 'name', channel_id)}",
                            )

                            async for message in channel.history(limit=None, oldest_first=True):
                                message_id = str(getattr(message, "id", ""))
                                if message_id and message_id in candidate_source_id_set:
                                    seen_source_ids.add(message_id)
                                if getattr(getattr(message, "author", None), "bot", False):
                                    continue
                                result["scanned"] += 1
                                try:
                                    processed = await self.processor.process_message(
                                        message,
                                        skip_processed=not force_reprocess,
                                    )
                                    if processed.get("failed"):
                                        result["errors"] += 1
                                    elif not processed.get("skipped"):
                                        result["reprocessed"] += 1
                                        result["created"] += int(processed.get("created", 0))
                                        if processed.get("pending_ai"):
                                            result["pending_ai"] += 1
                                except Exception:
                                    result["errors"] += 1
                                    logger.exception(
                                        "Egy Discord-üzenet feldolgozása hibázott; a szinkron folytatódik.",
                                        extra={"event": "backfill_message_error", "channel_id": str(channel_id), "message_id": str(getattr(message, 'id', ''))},
                                    )

                                # Persist after every message so progress never appears frozen.
                                await asyncio.to_thread(
                                    db.update_sync_status,
                                    scanned=result["scanned"],
                                    processed=result["reprocessed"],
                                    created=result["created"],
                                    failed=result["errors"],
                                    deferred=result["pending_ai"],
                                    message=(
                                        f"Feldolgozás: {result['scanned']} üzenet átvizsgálva; "
                                        f"{result['pending_ai']} AI-elemzés későbbi próbálkozásra vár."
                                    ),
                                )
                                if result["scanned"] % 25 == 0:
                                    logger.info(
                                        "Előzmény-feldolgozás folyamatban",
                                        extra={"event": "backfill_progress", "channel_id": str(channel_id), "scanned": result["scanned"], "created": result["created"], "errors": result["errors"]},
                                    )
                            # The iterator completed successfully. Only now is it safe
                            # to remove source messages that are absent from this channel.
                            if candidate_source_ids:
                                cleanup = await asyncio.to_thread(
                                    db.reconcile_missing_channel_sources,
                                    channel_id,
                                    candidate_source_ids,
                                    seen_source_ids,
                                )
                                cleanup_channels_checked += 1
                                cleanup_messages_removed += int(cleanup.get("messages", 0))
                                if cleanup.get("messages"):
                                    logger.info(
                                        "A teljes csatornaszinkron eltávolította a Discordból hiányzó hirdetéseket.",
                                        extra={
                                            "event": "deleted_ads_reconciled",
                                            "channel_id": str(channel_id),
                                            "messages_removed": cleanup["messages"],
                                            "partners_affected": cleanup["partners"],
                                        },
                                    )
                            channel_succeeded = True
                            break
                        except asyncio.CancelledError:
                            raise
                        except Exception:
                            result["errors"] += 1
                            logger.exception(
                                "Csatorna előzményeinek beolvasása megszakadt; újrapróbálkozás következik.",
                                extra={"event": "backfill_channel_error", "channel_id": str(channel_id)},
                            )
                            if attempt < 2:
                                await asyncio.sleep(5 * (attempt + 1))
                    if not channel_succeeded:
                        cleanup_channels_failed += 1
                        logger.error("A csatorna három próbálkozás után sem volt feldolgozható.", extra={"event": "backfill_channel_giveup", "channel_id": str(channel_id)})

                await asyncio.to_thread(
                    db.record_source_cleanup_result,
                    cleanup_messages_removed,
                    cleanup_channels_checked,
                    cleanup_channels_failed,
                )
                pending_counts = await asyncio.to_thread(db.get_sync_status)
                if force_reprocess and result["errors"] == 0 and int(pending_counts.get("pending_messages", 0)) == 0:
                    await asyncio.to_thread(db.finalize_category_migration)

                final_status = (
                    "completed_with_errors" if result["errors"] else
                    "completed_with_pending_ai" if result["pending_ai"] or int(pending_counts.get("pending_ai", 0)) else
                    "completed"
                )
                await asyncio.to_thread(
                    db.update_sync_status,
                    status=final_status,
                    scanned=result["scanned"],
                    processed=result["reprocessed"],
                    created=result["created"],
                    failed=result["errors"],
                    deferred=int(pending_counts.get("pending_ai", 0)),
                    current_channel_id="",
                    message=(
                        f"A szinkron befejeződött {result['errors']} hibával. A hibás üzenetek a Hibaközpontban láthatók."
                        if result["errors"] else
                        f"A Discord-előzmények feldolgozása kész. {result['reprocessed']} üzenet feldolgozva; "
                        f"{int(pending_counts.get('pending_ai', 0))} általános hirdetés AI-újrapróbálásra vár. "
                        f"A partnerhirdetések a helyi kategorizálással már megjelentek."
                    ),
                    finished_at=_now(),
                )
                logger.info(
                    "Előzmény-feldolgozás befejeződött",
                    extra={"event": "backfill_done", "scanned": result["scanned"], "created": result["created"], "errors": result["errors"], "pending_ai": result["pending_ai"], "force_reprocess": force_reprocess},
                )
            except asyncio.CancelledError:
                await asyncio.to_thread(
                    db.update_sync_status,
                    status="interrupted",
                    message="A szinkron megszakadt. Újraindításkor a feldolgozatlan üzenetek folytathatók.",
                    finished_at=_now(),
                )
                raise
            except Exception as exc:
                result["errors"] += 1
                await asyncio.to_thread(
                    db.update_sync_status,
                    status="failed",
                    message=f"A szinkron váratlan hibával leállt: {type(exc).__name__}",
                    failed=result["errors"],
                    finished_at=_now(),
                )
                logger.exception("A teljes előzményfeldolgozás váratlan hibával leállt.", extra={"event": "backfill_fatal"})

        # A lock feloldása után indítjuk el a futás közben beérkezett admin-kérést.
        if self.pending_run:
            queued_force = self.pending_force_reprocess
            self.pending_run = False
            self.pending_force_reprocess = False
            asyncio.create_task(self.run(force_reprocess=queued_force))

        return result
