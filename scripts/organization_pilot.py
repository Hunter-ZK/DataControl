"""Initialize or serve a separate, loopback-only synthetic organization pilot.

This does not touch the regular DataControl metadata database or start Agent.
Run from the repository root: python scripts/organization_pilot.py init|serve
"""
import argparse
import getpass
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DB = ROOT / ".local" / "organization-pilot.db"


def configure():
    os.environ["DATACONTROL_ENV"] = "development"
    os.environ["DATACONTROL_SCOPED_PILOT"] = "1"
    os.environ["DATACONTROL_DATABASE_URL"] = "sqlite:///" + DB.as_posix()
    os.environ["DATACONTROL_SEARCH_DB"] = str(DB.with_name("organization-pilot-search.db"))
    os.environ.pop("DATACONTROL_ALLOW_EXTERNAL_TEST", None)


def initialize():
    from backend.app.core.account_management import validate_password
    from backend.app.core.security import hash_password
    from backend.app.db.models import Catalog, Column, Dataset, User
    from backend.app.db.session import SessionLocal

    if DB.exists():
        raise SystemExit(f"Pilot database already exists: {DB}. Use serve; no data was overwritten.")
    first = getpass.getpass("Set password for pilot_admin (15–128 characters): ")
    if first != getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords differ")
    validate_password(first, "pilot_admin")
    DB.parent.mkdir(parents=True, exist_ok=True)
    DB.touch(mode=0o600, exist_ok=False)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True)
    with SessionLocal() as db:
        db.add(User(username="pilot_admin", display_name="试点平台管理员", role="ADMIN",
                    status="ENABLED", password_hash=hash_password(first)))
        db.add(Catalog(catalog_code="PILOT", catalog_name="合成验收数据"))
        for asset, label in [("PILOT_A1", "合成统计表 A1"), ("PILOT_A2", "合成科技表 A2"),
                             ("PILOT_B1", "合成业务表 B1")]:
            db.add(Dataset(asset_id=asset, table_name="synthetic." + asset.lower(), biz_name=label,
                           biz_definition="人工构造的元数据，仅用于权限验收", workspace_code="PILOT",
                           layer_code="ODS", catalog_code="PILOT"))
            db.add(Column(asset_id=asset + "_COL", dataset_id=asset, column_name="sample_id",
                          cn_name="样例编号", ordinal_no=1, data_type="BIGINT",
                          biz_definition="合成字段，无真实业务记录"))
        db.commit()
    print("Initialized isolated synthetic pilot:", DB)
    print("Bootstrap account: pilot_admin (password set interactively)")
    print("Dataset IDs: PILOT_A1, PILOT_A2, PILOT_B1")


def serve():
    if not DB.is_file():
        raise SystemExit("Initialize the separate synthetic pilot database first.")
    import uvicorn
    uvicorn.run("backend.app.main:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "serve"])
    args = parser.parse_args()
    configure()
    if args.action == "init":
        initialize()
    else:
        serve()
