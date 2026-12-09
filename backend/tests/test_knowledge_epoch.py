from uuid import uuid4

import pytest
from sqlalchemy import text
from backend.app.agent import run_grants
from backend.app.core import knowledge_epoch
from backend.app.db.application_models import KnowledgeEpoch
from backend.tests.test_business_tasks import db  # noqa: F401


def test_changed_knowledge_revokes_inflight_grant(db):  # noqa: F811
    db.add(KnowledgeEpoch(id=1, revision=1))
    db.commit()
    identity = dict(run_id=str(uuid4()), model_mode="local-deepseek", task_tier="standard")
    token = run_grants.issue(db, user_id=1, purpose="one_shot", **identity)
    assert run_grants.activate(db, token, **identity)["knowledgeRevision"] == 1
    db.execute(text("UPDATE sys_knowledge_epoch SET revision = 2 WHERE id = 1"))
    db.commit()
    with pytest.raises(run_grants.GrantDenied):
        run_grants.verify(db, token, require_active=True)
    with pytest.raises(knowledge_epoch.KnowledgeChanged):
        knowledge_epoch.assert_current(db, 1)
