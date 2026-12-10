"""Trusted offline application account administration. Stop Portal/Worker first.

No business data access. No password in command-line arguments or logs.
"""
from __future__ import annotations
import argparse
import getpass
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select
from backend.app.core import account_management, access_policy, scoped_boundary
from backend.app.core.security import hash_password
from backend.app.db.application_models import AuditLog
from backend.app.db.models import User
from backend.app.db.session import SessionLocal


def password_prompt(username):
    first = getpass.getpass("New password: ")
    if first != getpass.getpass("Repeat password: "):
        raise ValueError("Passwords differ")
    account_management.validate_password(first, username)
    return first


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["list", "create", "reset-password", "enable", "disable"])
    parser.add_argument("--username")
    parser.add_argument("--display-name")
    parser.add_argument("--role", choices=["USER", "ADMIN", "DEVELOPER"], default="USER")
    args = parser.parse_args()
    with SessionLocal() as db:
        if access_policy.scoped_pilot() or scoped_boundary.has_organizations(db):
            raise RuntimeError("Use organization account management; legacy CLI is disabled for the pilot")
        if args.action == "list":
            for user in db.scalars(select(User).order_by(User.id)):
                print(user.id, user.username, user.role, user.status)
            return
        if not args.username or not re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", args.username):
            parser.error("A valid --username is required")
        row = db.scalar(select(User).where(User.username == args.username))
        if args.action == "create":
            if row:
                raise ValueError("Account already exists")
            name = (args.display_name or args.username).strip()
            if not 1 <= len(name) <= 64:
                raise ValueError("Invalid display name")
            row = User(username=args.username, display_name=name, role=args.role,
                       status="ENABLED", password_hash=hash_password(password_prompt(args.username)))
            db.add(row)
            db.flush()
            db.add(AuditLog(action="ACCOUNT_CREATED_LOCAL_OPERATOR", target_type="USER", target_id=str(row.id)))
            db.commit()
        elif row is None:
            raise ValueError("Account not found")
        elif args.action == "reset-password":
            account_management.replace_password(db, row, password_prompt(row.username),
                                                 actor_id=None, previous_hash=row.password_hash)
        else:
            account_management.set_status(db, row, "ENABLED" if args.action == "enable" else "DISABLED",
                                          actor_id=None)
        print("Account operation completed:", args.action, args.username)


if __name__ == "__main__":
    main()
