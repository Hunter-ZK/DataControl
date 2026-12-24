from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.core import scoped_permissions as policy
from backend.app.db.models import Base, User
from backend.app.db.organization_models import Tenant, Department, Membership, RoleBinding


def test_role_scope_is_not_combined_across_departments_or_tenants():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([Tenant(id="a", name="A"), Tenant(id="b", name="B")])
        db.flush()
        db.add_all([Department(id="a1", tenant_id="a", name="A1"),
                    Department(id="a2", tenant_id="a", name="A2"),
                    Department(id="b1", tenant_id="b", name="B1")])
        user = User(username="test-scope", display_name="Test", role="SCOPED", status="ENABLED")
        db.add(user)
        db.flush()
        db.add(Membership(user_id=user.id, tenant_id="a"))
        policy.initialize_roles(db, "a")
        policy.initialize_roles(db, "b")
        db.add_all([RoleBinding(id=str(uuid4()), user_id=user.id, tenant_id="a", role_code="BASIC", department_id="a1"),
                    RoleBinding(id=str(uuid4()), user_id=user.id, tenant_id="a", role_code="AGENT", department_id="a2")])
        db.commit()
        assert policy.allowed_in(db, user.id, "a", "asset:read", "a1")
        assert not policy.allowed_in(db, user.id, "a", "asset:read", "a2")
        assert policy.allowed_in(db, user.id, "a", "agent:use", "a2")
        assert not policy.allowed_in(db, user.id, "a", "agent:use", "a1")
        assert not policy.allowed_in(db, user.id, "a", "sql:test", "a2")
        assert not policy.allowed_in(db, user.id, "b", "asset:read", "b1")
        assert not policy.admin_access(db, user.id)
        db.get(Tenant, "a").status = "DISABLED"
        db.commit()
        assert not policy.allowed_in(db, user.id, "a", "asset:read", "a1")
    engine.dispose()
