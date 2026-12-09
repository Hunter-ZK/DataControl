from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from backend.app.api import business_rules, sql_examples
from backend.app.core import access_policy
from backend.app.db.models import Base, BusinessRule, CommonSql


@pytest.mark.parametrize("model,key,values", [
    (BusinessRule, 1, dict(id=1, rule_code="SYN_RULE", version=1,
                         rule_name="Synthetic", rule_type="GENERAL", content="Synthetic rule")),
    (CommonSql, "SYN_SQL", dict(sql_code="SYN_SQL", title="Synthetic",
                              sql_text="SELECT 1", version=1)),
])
def test_conflicting_sessions_cannot_overwrite_review_state(tmp_path, model, key, values):
    engine = create_engine(f"sqlite:///{tmp_path / 'governance.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(model(**values))
        db.commit()
    with Session(engine) as a, Session(engine) as b:
        first, stale = a.get(model, key), b.get(model, key)
        assert first.row_revision == stale.row_revision == 1
        first.status = "APPROVED"
        a.commit()
        stale.status = "REJECTED"
        with pytest.raises(StaleDataError):
            b.commit()
        b.rollback()
        assert b.get(model, key).status == "APPROVED"
        assert b.get(model, key).row_revision == 2
    engine.dispose()


def test_protected_api_requires_current_row_revision(monkeypatch):
    monkeypatch.setattr(access_policy, "ENV", "development")
    row = SimpleNamespace(version=2, row_revision=4)
    for rev in (None, 3):
        with pytest.raises(HTTPException) as rule_error:
            business_rules._check_version(row, 2, rev)
        assert rule_error.value.status_code == 409
        with pytest.raises(HTTPException) as sql_error:
            sql_examples._check_version(row, SimpleNamespace(expected_version=2, expected_row_revision=rev))
        assert sql_error.value.status_code == 409
    business_rules._check_version(row, 2, 4)
    sql_examples._check_version(row, SimpleNamespace(expected_version=2, expected_row_revision=4))
