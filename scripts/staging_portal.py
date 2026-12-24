"""Local operator commands for the scoped staging server. Never seeds demo data."""
import argparse
import getpass
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.core import account_management, portal_runtime
from backend.app.core.security import hash_password
from backend.app.db.application_models import AuditLog
from backend.app.db.models import User
from backend.app.db.session import SessionLocal


def bootstrap(db, username):
    if not username or not re.fullmatch(r"[a-z][a-z0-9_.-]{2,63}", username) or username in {
            "admin", "demo", "pilot_admin"}:
        raise ValueError("Choose a distinct lowercase bootstrap login")
    if not sys.stdin.isatty():
        raise ValueError("Interactive terminal required")
    password = getpass.getpass("New staging administrator password: ")
    if password != getpass.getpass("Confirm: "):
        raise ValueError("Passwords differ")
    account_management.validate_password(password, username)
    digest = hash_password(password)
    if db.execute(text("SELECT version_num FROM alembic_version")).scalar_one() != portal_runtime.SCHEMA:
        raise RuntimeError("Upgrade the staging schema before bootstrap")
    db.execute(text("LOCK TABLE sys_user IN SHARE ROW EXCLUSIVE MODE"))
    if db.scalar(select(User.id).limit(1)) is not None:
        raise RuntimeError("Bootstrap requires an empty account directory")
    user = User(username=username, display_name="预发布组织管理员", role="ADMIN",
                status="ENABLED", password_hash=digest)
    db.add(user)
    db.flush()
    db.add(AuditLog(action="STAGING_BOOTSTRAP", target_type="USER", target_id=str(user.id)))
    portal_runtime.assert_ready(db)
    db.commit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["bootstrap", "check"])
    parser.add_argument("--username")
    args = parser.parse_args()
    portal_runtime.validate()
    with SessionLocal() as db:
        if args.action == "bootstrap":
            bootstrap(db, args.username)
            print("Created initial staging account. No business reading permission granted.")
        else:
            portal_runtime.assert_ready(db)
            for frontend in ("web", "admin-web"):
                dist = ROOT / frontend / "dist"
                if not (dist / "index.html").is_file() or not any((dist / "assets").glob("*.js")):
                    raise RuntimeError(f"Missing build artifacts for {frontend}")
            print("Scoped staging checks passed. Agent and production remain disabled.")


if __name__ == "__main__":
    try:
        main()
    except SQLAlchemyError:
        raise SystemExit("Staging database check failed. Verify credentials, grants and schema.") from None
    except (RuntimeError, ValueError) as error:
        raise SystemExit(str(error)) from None
