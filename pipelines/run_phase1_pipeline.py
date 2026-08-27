"""
DataPilot :: Phase 1 pipeline entrypoint.

Runs the full Phase 1 data-foundation pipeline against an already
provisioned database (run scripts/setup_db.sh first):

  1. Verify connectivity (both app and read-only roles)
  2. Extract & cache schema metadata (ai/schema/metadata_extractor.py)
  3. Run data-quality checks (pipelines/data_quality_checks.py)

Run: `python -m pipelines.run_phase1_pipeline`
"""
from __future__ import annotations

import sys

from config.logging_config import get_logger
from database.connection.engine import check_connectivity
from ai.schema.metadata_extractor import save_metadata
from pipelines.data_quality_checks import save_report

log = get_logger(__name__)


def main() -> int:
    log.info("=== DataPilot Phase 1 pipeline ===")

    log.info("Step 1/3: checking DB connectivity")
    status = check_connectivity()
    if not (status["app"] and status["readonly"]):
        log.error("Connectivity check failed: %s", status["error"])
        log.error("Run ./scripts/setup_db.sh first.")
        return 1
    log.info("  app engine: OK | readonly engine: OK")

    log.info("Step 2/3: extracting schema metadata")
    save_metadata()

    log.info("Step 3/3: running data quality checks")
    report = save_report()
    log.info("  quality score: %s/100 | issues flagged: %s",
              report["quality_score"], report["total_issues_found"])

    log.info("=== Phase 1 pipeline complete ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
