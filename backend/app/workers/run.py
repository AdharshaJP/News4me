"""Worker process: `python -m app.workers.run`.

Runs three loops (ingestion, edition preparation, housekeeping). A Redis lock stops several worker
replicas from doing the same job at once; without Redis a single worker is assumed.
"""
import asyncio
import logging
import signal

from app import demo_data
from app.core.cache import get_cache
from app.core.config import get_settings
from app.core.logging import log_event, setup_logging
from app.db.session import dispose_engine, get_sessionmaker
from app.workers import jobs

logger = logging.getLogger("news4me.worker")


async def _loop(name: str, job, every: int, initial_delay: int = 0) -> None:
    await asyncio.sleep(initial_delay)
    while True:
        if await get_cache().acquire_lock(name, ttl=max(every - 5, 30)):
            try:
                await job()
            except Exception as exc:  # noqa: BLE001 - the loop must survive any job failure
                log_event(logger, "job_failed", logging.ERROR, job=name, error=type(exc).__name__)
        await asyncio.sleep(every)


async def main() -> None:
    s = get_settings()
    setup_logging(s.log_level)
    s.assert_production_safe()
    if s.is_production:
        async with get_sessionmaker()() as db:
            await demo_data.refuse_demo_accounts_in_production(db)
    log_event(logger, "worker_started", mock_news=s.use_mock_news)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows
            pass
    tasks = [
        asyncio.create_task(_loop("ingest", jobs.run_ingestion, jobs.ingest_interval_seconds())),
        asyncio.create_task(_loop("editions", jobs.prepare_daily_editions, 15 * 60, initial_delay=60)),
        asyncio.create_task(_loop("trending", jobs.refresh_trending, get_settings().trend_refresh_minutes * 60, initial_delay=90)),
        asyncio.create_task(_loop("prune", jobs.prune, 6 * 3600, initial_delay=120)),
    ]
    await stop.wait()
    for t in tasks:
        t.cancel()
    await dispose_engine()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
