"""One-way dictionary onboarding with synthetic, schema-only input."""
from copy import deepcopy
import hashlib
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text

from backend.app.core import access_policy
from backend.app.core.scoped_permissions import initialize_roles
from backend.app.core.security import hash_password
from backend.app.db.application_models import AuditLog, KnowledgeEpoch
from backend.app.db.lineage_models import ColumnLineage
from backend.app.db.models import Catalog, Column, Dataset, TableLineage, User
from backend.app.db.organization_models import AssetScope, Department, Membership, OrganizationAudit, RoleBinding, Tenant
from backend.tests.test_scoped_reports import factory  # noqa: F401
from scripts import native_dictionary as tool

SYNTHETIC = "Synthetic-for-unit-tests-only"


def _file(path, spec):
    path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def case(factory, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("DATACONTROL_ENV", "test")
    monkeypatch.setenv("DATACONTROL_SCOPED_PILOT", "1")
    monkeypatch.setattr(tool, "_password", lambda: SYNTHETIC)
    with factory() as db:
        monkeypatch.setenv("DATACONTROL_DATABASE_URL", str(db.get_bind().engine.url))
        if db.get_bind().dialect.name == "sqlite":
            db.add(KnowledgeEpoch(id=1, revision=1))
            db.execute(text("CREATE TRIGGER test_epoch AFTER INSERT ON sys_asset_scope BEGIN "
                            "UPDATE sys_knowledge_epoch SET revision = revision + 1 WHERE id=1; END"))
        tenant_id, department_id, adjacent = [str(uuid4()) for _ in range(3)]
        db.add(Tenant(id=tenant_id, name="合成单位"))
        db.flush()
        initialize_roles(db, tenant_id)
        db.add_all([Department(id=department_id, tenant_id=tenant_id, name="合成部门"),
                    Department(id=adjacent, tenant_id=tenant_id, name="相邻部门")])
        user = User(username="dictionary_operator", role="SCOPED", display_name="合成维护员",
                    status="ENABLED", password_hash=hash_password(SYNTHETIC))
        db.add(user)
        db.flush()
        actor = user.id
        db.add(Membership(user_id=actor, tenant_id=tenant_id))
        db.flush()
        db.add(RoleBinding(id="dict-binding", user_id=actor, tenant_id=tenant_id, role_code="MAINTAINER",
                           department_id=department_id))
        db.commit()
    spec = {"schemaVersion": 1, "tenantId": tenant_id, "departmentId": department_id, "actorId": actor,
            "tables": [{"workspaceCode": "finance", "schemaName": schema, "tableName": "loan_balance",
                        "bizName": "地区贷款余额", "layerCode": "DWS", "columns": [
                            {"columnName": "org_region", "cnName": "机构所在地", "dataType": "VARCHAR(12)"},
                            {"columnName": "balance", "cnName": "余额", "dataType": "DECIMAL(18,2)"}]}
                       for schema in ("monthly", "quarterly")]}
    path = tmp_path / "metadata.json"
    return SimpleNamespace(factory=factory, spec=spec, path=path, digest=_file(path, spec), adjacent=adjacent,
                           args=dict(tenant_id=tenant_id, department_id=department_id, actor_id=actor))


def _counts(case):
    with case.factory() as db:
        return [db.scalar(select(func.count()).select_from(model))
                for model in (Catalog, Dataset, Column, AssetScope, OrganizationAudit, AuditLog)] + [
                    db.get(KnowledgeEpoch, 1).revision]


def _apply(case):
    return tool.execute(case.factory, case.path, apply=True, approved_sha256=case.digest, **case.args)


def test_preflight_atomic_apply_replay_and_collision(case):
    before = _counts(case)
    result = tool.execute(case.factory, case.path, **case.args)
    assert result == {"status": "ready", "sha256": case.digest, "tables": 2, "columns": 4, "created": 0}
    assert _counts(case) == before
    assert _apply(case)["created"] == 2
    after = _counts(case)
    assert [x-y for x, y in zip(after[:-1], before[:-1])] == [1, 2, 4, 2, 3, 3]
    assert after[-1] > before[-1]
    with case.factory() as db:
        data = db.execute(select(Dataset, AssetScope).join(AssetScope).order_by(Dataset.table_name)).all()
        assert [row.table_name for row, _ in data] == ["monthly.loan_balance", "quarterly.loan_balance"]
        assert all(s.department_id == case.spec["departmentId"] and s.tenant_id == d.owner_tenant_id
                   for d, s in data)
        assert all(d.row_count is None and d.biz_definition is None for d, _ in data)
        assert set(db.scalars(select(AuditLog.detail).where(AuditLog.action == tool.CREATE))) == {case.digest}
    assert _apply(case)["status"] == "unchanged"
    assert _counts(case) == after
    new = deepcopy(case.spec)
    new["tables"][1]["schemaName"] = "yearly"
    case.digest = _file(case.path, new)
    with pytest.raises(tool.Refused, match="namespace_or_audit_conflict"):
        _apply(case)
    assert _counts(case) == after
    case.digest = _file(case.path, case.spec)
    with case.factory() as db:
        db.scalar(select(Column)).cn_name = "已修改标签"
        db.commit()
    with pytest.raises(tool.Refused, match="existing_metadata_changed"):
        _apply(case)


def test_no_cross_department_no_spoofing_and_authorized_manager(case, monkeypatch):
    with pytest.raises(tool.Refused, match="approved_digest_required"):
        tool.execute(case.factory, case.path, apply=True, **case.args)
    with pytest.raises(tool.Refused, match="target_mismatch"):
        tool.execute(case.factory, case.path, **{**case.args, "actor_id": 1234567})
    case.path.write_bytes(case.path.read_bytes() + b" ")
    with pytest.raises(tool.Refused, match="digest_mismatch"):
        _apply(case)
    case.digest = _file(case.path, case.spec)
    monkeypatch.setattr(tool, "_password", lambda: "wrong")
    with pytest.raises(tool.Refused, match="operator_not_authorized"):
        _apply(case)
    monkeypatch.setattr(tool, "_password", lambda: SYNTHETIC)
    case.args["department_id"] = case.spec["departmentId"] = case.adjacent
    case.digest = _file(case.path, case.spec)
    with pytest.raises(tool.Refused, match="operator_not_authorized"):
        _apply(case)
    with case.factory() as db:
        binding = db.get(RoleBinding, "dict-binding")
        binding.department_id, binding.role_code = None, "UNIT_ADMIN"
        db.get(Membership, case.args["actor_id"]).must_change_password = True
        db.commit()
    with pytest.raises(tool.Refused, match="operator_not_authorized"):
        _apply(case)
    with case.factory() as db:
        db.get(Membership, case.args["actor_id"]).must_change_password = False
        db.commit()
    assert _apply(case)["created"] == 2
    with case.factory() as db:
        db.get(User, case.args["actor_id"]).status = "DISABLED"
        db.commit()
    with pytest.raises(tool.Refused, match="operator_not_authorized"):
        _apply(case)


def test_rollback_covers_catalog_fields_grants_audit_and_epoch(case, monkeypatch):
    _linked(case)
    before = _counts(case)
    create = tool._create

    def fail(*args):
        create(*args)
        assert args[0].scalar(select(ColumnLineage.id)) is not None
        raise RuntimeError("simulated rollback")

    monkeypatch.setattr(tool, "_create", fail)
    with pytest.raises(RuntimeError, match="simulated rollback"):
        _apply(case)
    assert _counts(case) == before
    with case.factory() as db:
        assert db.scalar(select(ColumnLineage.id)) is None


def test_replay_refuses_missing_audit(case):
    assert _apply(case)["status"] == "created"
    with case.factory() as db:
        db.delete(db.scalar(select(AuditLog).where(AuditLog.action == tool.IMPORT)))
        db.commit()
    with pytest.raises(tool.Refused, match="namespace_or_audit_conflict"):
        _apply(case)


def test_reject_values_credentials_sql_ambiguity_and_invalid_files(case, tmp_path):
    for bad in ({"rows": []}, {"sql": "select"}, {"sample": "value"}, {"credentials": "not-real"},
                {"password": "test"}, {"columnName": "api_key"}, {"columnName": "access_token"},
                {"columnName": "sql_text"}, {"columnName": "customer123456789"},
                {"cnName": "真实值"}, {"cnName": "余额 12345"}, {"dataType": "DECIMAL(1,3)"},
                {"dataType": "INTEGER; SELECT"}, {"cnName": "密码"}):
        spec = deepcopy(case.spec)
        spec["tables"][0]["columns"][0].update(bad)
        _file(case.path, spec)
        with pytest.raises(tool.Refused, match="invalid_dictionary"):
            tool.execute(case.factory, case.path, **case.args)
    case.spec["tables"].append(case.spec["tables"][0])
    _file(case.path, case.spec)
    with pytest.raises(tool.Refused, match="duplicate_or_excess_metadata"):
        tool.execute(case.factory, case.path, **case.args)
    case.path.write_text('{"x":1,"x":2}')
    with pytest.raises(tool.Refused, match="invalid_dictionary"):
        tool.execute(case.factory, case.path, **case.args)
    link = tmp_path / "link"
    link.symlink_to(case.path)
    with pytest.raises(tool.Refused, match="regular_file_required"):
        tool.execute(case.factory, link, **case.args)
    case.path.write_bytes(b" " * (tool.MAX_BYTES + 1))
    with pytest.raises(tool.Refused, match="invalid_file"):
        tool.execute(case.factory, case.path, **case.args)


def test_cli_fails_closed_without_explicit_scoped_profile(monkeypatch, capsys):
    args = ["apply", "sensitive-input-file", "--tenant-id", "X", "--department-id", "Y", "--actor-id", "42"]
    for env, enabled, url in (("production", "1", "sqlite:///test"), ("test", "0", "sqlite:///test"),
                              ("test", "1", "")):
        monkeypatch.setenv("DATACONTROL_ENV", env)
        monkeypatch.setattr(access_policy, "ENV", env)
        monkeypatch.setenv("DATACONTROL_SCOPED_PILOT", enabled)
        monkeypatch.setenv("DATACONTROL_DATABASE_URL", url)
        assert tool.main(args) == 2
        assert json.loads(capsys.readouterr().out) == {"status": "refused", "reason": "explicit_scoped_profile_required"}


def test_explicit_key_membership_is_strict_and_part_of_replay(case):
    first = case.spec["tables"][0]
    first["columns"][1]["isPrimaryKey"] = "true"
    case.digest = _file(case.path, case.spec)
    with pytest.raises(tool.Refused, match="invalid_dictionary"):
        _apply(case)
    first["columns"][0]["isPrimaryKey"] = False
    first["columns"][1]["isPrimaryKey"] = True
    case.digest = _file(case.path, case.spec)
    assert _apply(case)["created"] == 2
    assert _apply(case)["status"] == "unchanged"
    with case.factory() as db:
        columns = db.scalars(select(Column).join(Dataset)
                             .order_by(Dataset.table_name, Column.ordinal_no)).all()
        assert [c.is_primary_key for c in columns] == [False, True, None, None]
        columns[1].is_primary_key = False
        db.commit()
    with pytest.raises(tool.Refused, match="existing_metadata_changed"):
        _apply(case)


def _linked(case):
    case.spec["tables"][1]["columns"][1]["columnName"] = "closing_balance"
    item = {"workspaceCode": "finance", "tableName": "loan_balance"}
    edge = {"source": item | {"schemaName": "monthly", "columnName": "balance"},
            "target": item | {"schemaName": "quarterly", "columnName": "closing_balance"},
            "relationType": "DERIVED"}
    case.spec["fieldLinks"] = [edge]
    case.digest = _file(case.path, case.spec)
    return edge


def test_only_approved_exact_column_pairs_enter_the_scoped_graph(case):
    from backend.app.api.scoped_assets import direct_lineage

    _linked(case)
    before = _counts(case)
    preview = tool.execute(case.factory, case.path, **case.args)
    assert preview["status"] == "ready" and preview["fieldLinks"] == 1 and _counts(case) == before
    assert _apply(case)["fieldLinks"] == 1
    applied = _counts(case)
    assert _apply(case)["status"] == "unchanged" and _counts(case) == applied
    with case.factory() as db:
        link, = db.scalars(select(ColumnLineage)).all()
        assert link.task_name == "native.dictionary." + case.digest
        assert link.transformation is None and link.relation_type == "DERIVED"
        assert db.scalar(select(TableLineage)) is None
        actor = db.get(User, case.spec["actorId"])
        graph = direct_lineage(link.src_dataset_id, 100, 0, actor, db, True)
        assert graph["data"][0]["fieldOnly"] and case.digest not in str(graph)
        # Both tables have org_region. It must not become a second link.
        mapping, = graph["fieldLinks"]
        assert mapping["source"]["column"] == "balance"
        assert mapping["target"]["column"] == "closing_balance"
        assert mapping["target"]["table"] == "quarterly.loan_balance"
        assert mapping["evidence"] == "CONFIRMED" and mapping["relationType"] == "DERIVED"
        link.relation_type = "DIRECT"
        db.commit()
    with pytest.raises(tool.Refused, match="existing_lineage_changed"):
        _apply(case)
    with case.factory.begin() as db:
        db.delete(db.scalar(select(ColumnLineage)))
    with pytest.raises(tool.Refused, match="existing_lineage_changed"):
        tool.execute(case.factory, case.path, **case.args)


def test_field_links_reject_unknown_ambiguous_and_executable_input(case):
    original_digest = case.digest
    edge = _linked(case)
    before = _counts(case)
    with pytest.raises(tool.Refused, match="digest_mismatch"):
        tool.execute(case.factory, case.path, apply=True, approved_sha256=original_digest, **case.args)
    src = edge["source"]
    for entries in (
        [edge, edge | {"relationType": "DIRECT"}],
        [edge | {"source": src | {"workspaceCode": "foreign"}}],
        [edge | {"source": src | {"schemaName": "yearly"}}],
        [edge | {"source": src | {"tableName": "other_table"}}],
        [edge | {"source": src | {"columnName": "closing_balance"}}],
        [edge | {"target": src | {"columnName": "org_region"}}],
    ):
        _file(case.path, case.spec | {"fieldLinks": entries})
        with pytest.raises(tool.Refused, match="invalid_field_link"):
            tool.execute(case.factory, case.path, **case.args)
    for invalid in ({"taskName": "arbitrary"}, {"transformation": "SELECT *"}, {"relationType": "INFERRED"},
                    {"source": src | {"columnName": "invalid field"}}, {"target": {"columnId": "other"}}):
        _file(case.path, case.spec | {"fieldLinks": [edge | invalid]})
        with pytest.raises(tool.Refused, match="invalid_dictionary"):
            tool.execute(case.factory, case.path, **case.args)
    assert before == _counts(case)


@pytest.mark.parametrize("name", ["source_key", "row_cnt", "record_dt", "cust_phone_flag", "raw_status"])
def test_dictionary_technical_identifiers(name):
    assert tool._physical(name) == name


@pytest.mark.parametrize("label", ["T+1日均余额", "不良贷款率(%)", "客户证件类型", "GDP增长率（％）"])
def test_dictionary_business_labels(label):
    assert tool._label(label) == label


@pytest.mark.parametrize("name", ["api_key", "phone", "cust_phone", "raw", "source_key_token", "phone_123456"])
def test_dictionary_still_blocks_sensitive_tokens(name):
    with pytest.raises(ValueError):
        tool._physical(name)


@pytest.mark.parametrize("label", ["客户证件号码", "本人身份证件类型", "T+12345余额", "客户姓名", "密码(%)",
                                       "TOKEN余额", "PWD余额", "APIKEY编码"])
def test_dictionary_still_blocks_sensitive_values(label):
    with pytest.raises(ValueError):
        tool._label(label)
