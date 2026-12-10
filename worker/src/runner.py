"""Claim and finish verification jobs without holding DB locks during TLC."""

import logging
import os
import signal
from threading import Event, Thread

from compiler.formal_check.src.services.checker import aggregate_verification, check_model
from dotenv import load_dotenv
from pipeline_generator.errors import PipelineError
from pipeline_generator.storage import PostgresRepository

logger = logging.getLogger(__name__)


def process_one(repository, checker=check_model) -> bool:
    run = repository.claim_verification()
    if run is None:
        return False
    try:
        specification = repository.get_specification(run["spec_id"])
    except PipelineError as exc:
        if exc.code == "NOT_FOUND":
            logger.info("Discarding verification %s: its project was deleted", run["id"])
            return True
        raise
    stop_heartbeat = Event()

    def heartbeat():
        while not stop_heartbeat.wait(20):
            try:
                if not repository.heartbeat_verification(run["id"], run["lease_token"]):
                    return
            except Exception:
                logger.exception("Verification heartbeat failed")

    heartbeat_thread = Thread(target=heartbeat, daemon=True)
    heartbeat_thread.start()
    try:
        stage_result = checker(specification["spec_json"])
        if isinstance(stage_result, dict) and {
            "validation",
            "compilation",
            "runner",
            "parsed",
        }.issubset(stage_result):
            result = aggregate_verification(stage_result)
        else:
            result = stage_result
    except Exception as exc:
        logger.exception("Verification job %s failed", run["id"])
        result = {
            "status": "INFRASTRUCTURE_ERROR",
            "engine": "TLC",
            "error": f"Verification worker failed: {type(exc).__name__}: {exc}",
        }
    finally:
        stop_heartbeat.set()
        heartbeat_thread.join()
    try:
        repository.finish_verification(run["id"], result, run["lease_token"])
    except PipelineError as exc:
        if exc.code not in {"NOT_FOUND", "LEASE_CONFLICT"}:
            raise
        logger.info("Discarding verification %s: deleted or lease expired", run["id"])
    return True


def main() -> None:
    load_dotenv()
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    repository = PostgresRepository(
        os.environ["DATABASE_URL"], schema=os.getenv("DATABASE_SCHEMA", "public")
    )
    stopped = Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stopped.set())
    poll_interval = max(0.05, float(os.getenv("WORKER_POLL_INTERVAL", "1")))
    timeout = float(os.getenv("TLC_TIMEOUT", "30"))

    def check(data):
        return check_model(data, timeout=timeout)

    while not stopped.is_set():
        try:
            handled = process_one(repository, checker=check)
        except Exception:
            logger.exception("Verification queue operation failed")
            handled = False
        if not handled:
            stopped.wait(poll_interval)


if __name__ == "__main__":
    main()
