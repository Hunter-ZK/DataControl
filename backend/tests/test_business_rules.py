from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.app.api.auth import get_current_user
from backend.app.db.models import BusinessRule, BusinessRuleAsset, Dataset, User
from backend.app.db.session import SessionLocal
from backend.app.main import app

client = TestClient(app)


def _create_user(role: str) -> User:
    with SessionLocal() as db:
        user = User(
            username=f"p13-rule-{uuid4().hex[:12]}",
            display_name="P1.3 Rule Test",
            role=role,
            status="ENABLED",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


def test_business_rule_draft_review_publish_and_version_history():
    admin = _create_user("ADMIN")
    rule_code = "P13_RULE_" + uuid4().hex[:10].upper()
    app.dependency_overrides[get_current_user] = lambda: admin
    base = f"/api/v1/admin/business-rules/{rule_code}"
    try:
        created = client.post("/api/v1/admin/business-rules", json={
            "rule_code": rule_code,
            "rule_name": "地区统计归属规则",
            "rule_type": "DIMENSION",
            "content": "地区统计按照机构归属地映射，不使用客户开户地址。",
            "keywords": "地区,机构归属",
            "scope_desc": "贷款余额按地区统计",
            "source_ref": "制度测试条款",
            "owner_dept": "数据管理",
        })
        assert created.status_code == 201, created.text
        first = created.json()["data"]
        assert (first["version"], first["status"], first["createdBy"]) == (1, "DRAFT", admin.id)
        assert rule_code not in str(client.get("/api/v1/agent-assets/business-rules", params={"q": rule_code}).json())

        listed = client.get("/api/v1/admin/business-rules", params={"status": "DRAFT"})
        assert listed.status_code == 200
        assert any(item["ruleCode"] == rule_code for item in listed.json()["data"]["items"])

        invalid_publish = client.post(base + "/publish", json={"expected_version": 1})
        assert invalid_publish.status_code == 409

        submitted = client.post(base + "/submit-review", json={"expected_version": 1})
        assert submitted.status_code == 200
        assert submitted.json()["data"]["status"] == "PENDING_REVIEW"

        edit_while_reviewing = client.put(base + "/draft", json={
            "expected_version": 1,
            "rule_name": "地区统计归属规则",
            "rule_type": "DIMENSION",
            "content": "地区统计按照机构归属地映射，不使用客户开户地址。",
        })
        assert edit_while_reviewing.status_code == 409

        rejected = client.post(base + "/review", json={
            "expected_version": 1,
            "decision": "REJECT",
            "review_note": "适用范围还需要业务部门进一步确认。",
        })
        assert rejected.status_code == 200
        assert rejected.json()["data"]["status"] == "REJECTED"
        assert rejected.json()["data"]["reviewedBy"] == admin.id

        rejected_publish = client.post(base + "/publish", json={"expected_version": 1})
        assert rejected_publish.status_code == 409

        second_draft = client.post(base + "/draft")
        assert second_draft.status_code == 201, second_draft.text
        assert (second_draft.json()["data"]["version"], second_draft.json()["data"]["status"]) == (2, "DRAFT")

        stale_update = client.put(base + "/draft", json={
            "expected_version": 1,
            "rule_name": "地区统计归属规则",
            "rule_type": "DIMENSION",
            "content": "地区统计按照机构归属地映射，不使用客户开户地址。",
        })
        assert stale_update.status_code == 409

        updated = client.put(base + "/draft", json={
            "expected_version": 2,
            "rule_name": "地区统计归属规则",
            "rule_type": "DIMENSION",
            "content": "地区统计统一按照机构归属地映射，不使用客户开户地址。",
            "keywords": "地区,机构归属,统计",
            "scope_desc": "贷款余额按地区统计",
            "source_ref": "制度测试条款-修订",
            "owner_dept": "数据管理",
        })
        assert updated.status_code == 200, updated.text
        assert updated.json()["data"]["content"].startswith("地区统计统一")

        assert client.post(base + "/submit-review", json={"expected_version": 2}).status_code == 200
        approved = client.post(base + "/review", json={
            "expected_version": 2,
            "decision": "APPROVE",
            "review_note": "已核对制度条款、业务口径和适用范围。",
        })
        assert approved.status_code == 200
        assert approved.json()["data"]["status"] == "APPROVED"
        assert rule_code not in str(client.get("/api/v1/agent-assets/business-rules", params={"q": rule_code}).json())

        published = client.post(base + "/publish", json={"expected_version": 2})
        assert published.status_code == 200
        assert published.json()["data"]["status"] == "PUBLISHED"
        assert published.json()["data"]["publishedBy"] == admin.id

        third_draft = client.post(base + "/draft")
        assert third_draft.status_code == 201
        assert third_draft.json()["data"]["version"] == 3
        assert third_draft.json()["data"]["content"] == updated.json()["data"]["content"]

        assert client.post(base + "/submit-review", json={"expected_version": 3}).status_code == 200
        assert client.post(base + "/review", json={
            "expected_version": 3,
            "decision": "APPROVE",
            "review_note": "复核通过，来源依据及适用范围均已确认。",
        }).status_code == 200
        republished = client.post(base + "/publish", json={"expected_version": 3})
        assert republished.status_code == 200

        detail = client.get(base)
        assert detail.status_code == 200
        versions = detail.json()["data"]["versions"]
        assert [(item["version"], item["status"]) for item in versions] == [
            (3, "PUBLISHED"), (2, "SUPERSEDED"), (1, "REJECTED")
        ]
        assert versions[0]["reviewedBy"] == admin.id
        assert versions[0]["publishedBy"] == admin.id
        evidence = client.get("/api/v1/agent-assets/business-rules", params={"q": rule_code}).json()["data"]
        assert [(x["version"],x["matchBasis"]) for x in evidence["rules"] if x["ruleCode"] == rule_code] == [(3,"lexical_candidate")]
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        with SessionLocal() as db:
            db.execute(delete(BusinessRule).where(BusinessRule.rule_code == rule_code))
            db.execute(delete(User).where(User.id == admin.id))
            db.commit()


def test_business_rule_management_requires_admin_role():
    user = _create_user("USER")
    rule_code = "P13_DENIED_" + uuid4().hex[:10].upper()
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        response = client.post("/api/v1/admin/business-rules", json={
            "rule_code": rule_code,
            "rule_name": "无权限规则",
            "rule_type": "GENERAL",
            "content": "普通用户不应创建或发布业务规则。",
        })
        assert response.status_code == 403
        listed = client.get("/api/v1/admin/business-rules")
        assert listed.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        with SessionLocal() as db:
            db.execute(delete(User).where(User.id == user.id))
            db.commit()

def test_rule_links_are_validated_and_version_scoped():
    admin = _create_user("ADMIN")
    code = "P13_LINK_" + uuid4().hex[:10].upper()
    app.dependency_overrides[get_current_user] = lambda: admin
    base = "/api/v1/admin/business-rules"
    with SessionLocal() as db:
        asset = db.scalar(select(Dataset.asset_id).limit(1))
    assert asset
    body = {"rule_code": code, "rule_name": "合成关联测试", "rule_type": "GENERAL",
            "content": "仅供人工构造的元数据测试使用。", "links": [{"asset_type": "TABLE", "asset_id": "missing-test-asset"}]}
    try:
        assert client.post(base, json=body).status_code == 422
        link = {"asset_type": "TABLE", "asset_id": asset}
        body["links"] = [link, link]
        created = client.post(base, json=body)
        assert created.status_code == 201, created.text
        assert created.json()["data"]["links"] == [{"assetType": "TABLE", "assetId": asset}]
        for endpoint, payload in [("submit-review", {"expected_version": 1}),
                                  ("review", {"expected_version": 1, "decision": "APPROVE", "review_note": "合成元数据关联及规则人工核验通过。"}),
                                  ("publish", {"expected_version": 1})]:
            assert client.post(f"{base}/{code}/{endpoint}", json=payload).status_code == 200
        draft = client.post(f"{base}/{code}/draft")
        assert draft.json()["data"]["links"] == created.json()["data"]["links"]
        updated = client.put(f"{base}/{code}/draft", json={
            "expected_version": 2, "rule_name": body["rule_name"], "rule_type": body["rule_type"],
            "content": body["content"], "links": []})
        assert updated.status_code == 200
        versions = client.get(f"{base}/{code}").json()["data"]["versions"]
        assert versions[0]["links"] == []
        assert versions[1]["links"] == created.json()["data"]["links"]
        assert versions[1]["status"] == "PUBLISHED"
        evidence = client.get("/api/v1/agent-assets/business-rules", params={"asset_ref": f"TABLE:{asset}"})
        assert evidence.status_code == 200, evidence.text
        found = [x for x in evidence.json()["data"]["rules"] if x["ruleCode"] == code]
        assert len(found) == 1 and found[0]["version"] == 1
        assert found[0]["matchBasis"] == "asset_link"
        assert found[0]["status"] == "PUBLISHED"
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        with SessionLocal() as db:
            ids = select(BusinessRule.id).where(BusinessRule.rule_code == code)
            db.execute(delete(BusinessRuleAsset).where(BusinessRuleAsset.rule_id.in_(ids)))
            db.execute(delete(BusinessRule).where(BusinessRule.rule_code == code))
            db.execute(delete(User).where(User.id == admin.id))
            db.commit()
