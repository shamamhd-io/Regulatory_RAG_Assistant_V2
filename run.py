import logging

from app.ingestion.database import initialize_database
from app.ingestion.rss_poller import poll_feeds
from app.ingestion.scheduler import start_scheduler


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    initialize_database()
    poll_feeds()
    start_scheduler()


if __name__ == "__main__":
    main()