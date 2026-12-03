from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.intel.db import DEFAULT_DB_PATH
from app.intel.pipeline import run_ingest_with_report

logger = logging.getLogger("aurum.scheduler")
CN_TZ = timezone(timedelta(hours=8))


def _parse_watchlist(raw: str) -> list[str]:
    codes = [c.strip() for c in raw.split(",") if c.strip()]
    return codes or ["600519", "300750", "000001"]


@dataclass
class SchedulerState:
    enabled: bool = True
    interval_minutes: int = 5
    watchlist: list[str] = field(default_factory=lambda: ["600519", "300750", "000001"])
    running: bool = False
    run_count: int = 0
    last_run_at: str | None = None
    last_run_hhmm: str | None = None
    next_run_at: str | None = None
    last_summary: list[dict[str, Any]] = field(default_factory=list)


class IntelScheduler:
    """
    Lightweight async periodic watchlist scraper powered by FastAPI lifespan.
    Polls configured A-share stocks every N minutes (default 5 min), logs structured
    progress to terminal, and exposes status for frontend '上次自动更新于 HH:MM'.
    """

    def __init__(self) -> None:
        self.state = SchedulerState(
            enabled=os.getenv("INTEL_AUTO_POLL", "1") != "0",
            interval_minutes=max(1, int(os.getenv("INTEL_POLL_MINUTES", "5"))),
            watchlist=_parse_watchlist(os.getenv("INTEL_WATCHLIST", "600519,300750,000001")),
        )
        self._task: asyncio.Task[None] | None = None

    def _db_path(self) -> Path:
        return Path(os.getenv("INTEL_DB_PATH", str(DEFAULT_DB_PATH)))

    def run_once_sync(self, db_path: Path | None = None, from_sample: bool | None = None) -> SchedulerState:
        target_db = db_path or self._db_path()
        use_sample = (os.getenv("INTEL_USE_SAMPLE", "0") == "1") if from_sample is None else from_sample

        self.state.running = True
        summary: list[dict[str, Any]] = []
        log_parts: list[str] = []

        try:
            for code in self.state.watchlist:
                try:
                    report, _ = run_ingest_with_report(
                        query=code,
                        source="eastmoney",
                        limit=15,
                        from_sample=use_sample,
                        db_path=target_db,
                    )
                    entry = {
                        "stock_code": report.stats.query,
                        "fetched": report.stats.fetched,
                        "inserted": report.stats.inserted,
                        "skipped": report.stats.skipped,
                        "error": "; ".join(report.errors) if report.errors else None,
                    }
                    summary.append(entry)
                    log_parts.append(
                        f"{report.stats.query}(抓{report.stats.fetched}/新{report.stats.inserted}/跳{report.stats.skipped})"
                    )
                except Exception as exc:  # noqa: BLE001
                    summary.append(
                        {
                            "stock_code": code,
                            "fetched": 0,
                            "inserted": 0,
                            "skipped": 0,
                            "error": str(exc),
                        }
                    )
                    log_parts.append(f"{code}(失败:{exc})")

            now_dt = datetime.now(CN_TZ)
            next_dt = now_dt + timedelta(minutes=self.state.interval_minutes)
            self.state.run_count += 1
            self.state.last_run_at = now_dt.strftime("%Y-%m-%d %H:%M:%S")
            self.state.last_run_hhmm = now_dt.strftime("%H:%M")
            self.state.next_run_at = next_dt.strftime("%H:%M")
            self.state.last_summary = summary

            msg = (
                f"[SCHEDULER] {self.state.last_run_at} 定时轮询完成 "
                f"(第 {self.state.run_count} 次) | {' | '.join(log_parts)} "
                f"| 下次更新 {self.state.next_run_at}"
            )
            print(msg, flush=True)
            logger.info(msg)
        finally:
            self.state.running = False

        return self.state

    async def _loop(self) -> None:
        try:
            # Brief initial delay so Uvicorn finishes startup before first poll
            await asyncio.sleep(3)
            while True:
                await asyncio.to_thread(self.run_once_sync)
                await asyncio.sleep(self.state.interval_minutes * 60)
        except asyncio.CancelledError:
            print("[SCHEDULER] 定时轮询任务已优雅停止", flush=True)
            raise

    def start(self) -> None:
        if not self.state.enabled:
            return
        if self._task is None or self._task.done():
            now_dt = datetime.now(CN_TZ)
            self.state.next_run_at = now_dt.strftime("%H:%M")
            self._task = asyncio.create_task(self._loop(), name="intel-auto-poll")
            print(
                f"[SCHEDULER] 已启动每 {self.state.interval_minutes} 分钟自动抓取任务 | "
                f"自选股: {', '.join(self.state.watchlist)}",
                flush=True,
            )

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
