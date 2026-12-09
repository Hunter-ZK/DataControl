"""Revision fence, not a full immutable historical snapshot."""
from backend.app.core import access_policy
from backend.app.db.application_models import KnowledgeEpoch


class KnowledgeChanged(RuntimeError):
    pass


def current(db):
    row = db.get(KnowledgeEpoch, 1, populate_existing=True)
    if row is None:
        if access_policy.ENV == "test":
            return 0
        raise KnowledgeChanged("Knowledge revision is unavailable; run application migrations")
    return row.revision


def assert_current(db, revision):
    if access_policy.ENV == "test" and revision is None:
        return
    if not isinstance(revision, int) or revision != current(db):
        raise KnowledgeChanged("Knowledge changed or revision missing; regenerate against current metadata")
