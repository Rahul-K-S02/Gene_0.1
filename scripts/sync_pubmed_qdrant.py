#!/usr/bin/env python3
"""
Standalone PubMed -> Qdrant Knowledge Synchronization Job
=========================================================
Intended to run on a schedule (e.g., weekly GitHub Actions cron) so the
production API container can start immediately with PUBMED_SYNC_ENABLED=false
without blocking startup on NCBI E-utilities fetches or embedding generation.
"""

import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

env_path = BACKEND_DIR / ".env"
if env_path.exists():
    load_dotenv(env_path)

from app.config import settings
from app.database import init_tables
from app.pubmed_service import pubmed_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("generisk.pubmed_sync_job")


def main() -> int:
    if not settings.QDRANT_URL:
        logger.error("QDRANT_URL is not set. Cannot sync PubMed articles to Qdrant.")
        return 1

    init_tables()
    logger.info(
        "Starting scheduled PubMed -> Qdrant sync for collection '%s' (max_per_disease=%d)...",
        settings.QDRANT_COLLECTION_NAME,
        settings.PUBMED_MAX_ARTICLES_PER_DISEASE,
    )
    upserted = pubmed_service.sync_pubmed_to_qdrant(
        max_per_disease=settings.PUBMED_MAX_ARTICLES_PER_DISEASE
    )
    logger.info("Scheduled PubMed sync finished. Total points upserted: %d", upserted)
    return 0 if upserted > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
