"""Put the vendored network into the database.

    python scripts/seed_stations.py
    python scripts/seed_stations.py --database-url sqlite:///./skyguard.db

Every other route reads `stations`: the grid, the detail page, the network
consistency panel, and the foreign key on every observation. A migrated but
unseeded database is therefore a service that starts, reports its schema
present, and has nothing to show — which is why this runs beside `make migrate`
rather than being something a person remembers.

It is safe to run repeatedly and it never updates an existing row (see
`seed_stations`), so wiring it into a container entrypoint costs one query on
every start and cannot clobber a correction someone made by hand.
"""

from __future__ import annotations

import argparse
import logging

from data_acquisition import STATIONS

from app.core.config import settings
from app.db.repositories.stations import seed_stations
from app.db.session import create_sync_engine

logger = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        default=None,
        help="Synchronous SQLAlchemy URL. Defaults to settings.sync_database_url.",
    )
    arguments = parser.parse_args()

    url = arguments.database_url or settings.sync_database_url
    engine = create_sync_engine(url)
    inserted = seed_stations(engine, STATIONS)
    engine.dispose()

    # The count distinguishes the two cases a caller cares about, and saying
    # "already seeded" is worth more than silence: it tells an operator the
    # start-up step ran and found nothing to do, rather than leaving them to
    # wonder whether it ran at all.
    if inserted:
        logger.info("seeded %d station(s) into %s", inserted, url)
    else:
        logger.info("stations already present in %s; nothing to do", url)

    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    raise SystemExit(main())
