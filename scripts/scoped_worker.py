"""Process authorized static metadata work. Run two independent copies for failover."""
import argparse
from pathlib import Path
import signal
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from backend.app.core import access_policy, portal_runtime, work_queue
from backend.app.db.session import SessionLocal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Process at most one task and exit")
    parser.add_argument("--poll", type=float, default=1.0, help="Idle poll interval in seconds (0.25 to 30)")
    args = parser.parse_args()
    if not 0.25 <= args.poll <= 30:
        parser.error("Poll interval must be in [0.25, 30]")
    work_queue.require_enabled()
    access_policy.check_startup()
    if access_policy.ENV == "staging":
        with SessionLocal() as db:
            portal_runtime.assert_ready(db)
    stopping = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stopping.set())
    next_sweep = 0.0
    while not stopping.is_set():
        if time.monotonic() >= next_sweep:
            with SessionLocal() as db:
                work_queue.sweep(db)
            next_sweep = time.monotonic() + 60
        outcome = work_queue.run_once(SessionLocal)
        if args.once or outcome != "idle":
            print("scoped work", outcome, flush=True)
        if args.once:
            if outcome == "failed":
                raise SystemExit(1)
            return
        if outcome == "idle":
            stopping.wait(args.poll)


if __name__ == "__main__":
    try:
        main()
    except HTTPException as exc:
        raise SystemExit(f"Scoped worker stopped ({exc.status_code}). Check profile and permissions.") from None
    except (RuntimeError, SQLAlchemyError):
        raise SystemExit("Scoped worker stopped. Verify runtime configuration, schema and database access.") from None
