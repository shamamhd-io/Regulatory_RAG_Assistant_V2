import logging

from apscheduler.schedulers.blocking import BlockingScheduler

from app.config import POLL_INTERVAL_MINUTES
from app.ingestion.rss_poller import poll_feeds

logger = logging.getLogger(__name__)


def start_scheduler() -> None:
    scheduler = BlockingScheduler()

    scheduler.add_job(
        poll_feeds,
        trigger="interval",
        minutes=POLL_INTERVAL_MINUTES,
        id="regulatory_rss_poll",
        max_instances=1,
        coalesce=True,
    )

    logger.info(
        "Starting RSS poll schedule (every %d minutes)",
        POLL_INTERVAL_MINUTES,
    )

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Stopping RSS poll scheduler...")
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=True)
        logger.info("RSS poll scheduler stopped.")
