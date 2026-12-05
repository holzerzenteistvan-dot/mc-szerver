from __future__ import annotations

import asyncio
import logging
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

        result: dict[str, Any] = {"queued": False, "scanned": 0, "created": 0, "errors": 0, "reprocessed": 0, "pending_ai": 0}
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
                    for attempt in range(3):
                        try:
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
                        logger.error("A csatorna három próbálkozás után sem volt feldolgozható.", extra={"event": "backfill_channel_giveup", "channel_id": str(channel_id)})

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
