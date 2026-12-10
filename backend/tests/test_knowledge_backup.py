from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from backend.app.db.models import Base, BusinessRule, Catalog, CommonSql, Dataset
from scripts.backup_knowledge import backup, inspect_db, recovery_drill, quarantine_restored_runtime, verify_snapshot
from backend.app.db import organization_models  # noqa: F401
from backend.app.db.application_models import AuthSession, AgentRunGrant
from backend.app.db.models import User


def test_knowledge_backup_restore_and_index_rebuild_do_not_touch_source(tmp_path: Path):
    source = tmp_path / "application.db"
    snapshot = tmp_path / "backup.db"
    engine = create_engine(URL.create("sqlite", database=str(source)))
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(Catalog(catalog_code="SYN", catalog_name="Synthetic"))
        db.add(Dataset(asset_id="DS_SYN", table_name="demo.loan", biz_name="合成贷款",
                       workspace_code="demo", layer_code="DWD", catalog_code="SYN"))
        db.add(BusinessRule(rule_code="RULE_SYN", version=1, rule_name="合成规则",
                            rule_type="GENERAL", content="人工构造的规则内容。", status="PUBLISHED",
                            reviewed_at=datetime(2026, 1, 1), published_at=datetime(2026, 1, 1)))
        db.add(CommonSql(sql_code="SQL_SYN", title="合成案例", sql_text="SELECT 1",
                         status="VALID", review_status="PENDING"))
        db.commit()
    engine.dispose()
    before = source.read_bytes()
    report = backup(source, snapshot)
    assert report["integrity"] == "ok"
    assert report["counts"]["biz_business_rule"] == 1
    assert report["counts"]["ast_common_sql"] == 1
    assert report["organizationCounts"]["biz_scoped_knowledge_rule"] == 0
    restored = recovery_drill(snapshot)
    assert restored["passed"] and restored["rebuiltIndexCount"] == 1
    assert restored["restoredOrganizationCounts"] == report["organizationCounts"]
    assert verify_snapshot(snapshot, report["sha256"])["passed"]
    with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
        verify_snapshot(snapshot, "0" * 64)
    assert source.read_bytes() == before
    assert inspect_db(snapshot) == inspect_db(source)
    with pytest.raises(FileExistsError):
        backup(source, snapshot)
    with pytest.raises(ValueError):
        backup(source, source)


def test_restored_session_and_run_grants_are_revoked(tmp_path):
    source = tmp_path / "restore.db"
    engine = create_engine(URL.create("sqlite", database=str(source)))
    Base.metadata.create_all(engine)
    stamp = datetime(2026, 1, 1)
    expiry = datetime(2027, 1, 1)
    with Session(engine) as db:
        db.add(User(id=1, username="synthetic-user", display_name="Synthetic"))
        db.add(AuthSession(token_sha256="a"*64, user_id=1, created_at=stamp, expires_at=expiry))
        db.add(AgentRunGrant(token_sha256="b"*64, user_id=1, run_id="synthetic",
                             purpose="one_shot", model_mode="local-deepseek", task_tier="standard",
                             created_at=stamp, expires_at=expiry))
        db.commit()
    engine.dispose()
    result = quarantine_restored_runtime(source)
    assert result["sys_auth_session"] == result["sys_agent_run_grant"] == 1
    engine = create_engine(URL.create("sqlite", database=str(source)))
    with Session(engine) as db:
        assert db.get(AuthSession, "a"*64).revoked_at is not None
        assert db.get(AgentRunGrant, "b"*64).revoked_at is not None
    engine.dispose()
