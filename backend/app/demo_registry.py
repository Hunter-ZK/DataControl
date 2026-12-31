"""Synthetic reference versions for a new private desktop profile only."""
from sqlalchemy import select

from backend.app.api import scoped_registry as api
from backend.app.core import access_policy
from backend.app.db.registry_models import ReferenceVersion
from backend.app.demo_detail import CODES
from backend.app.demo_scenarios import _actors


def seed_demo(db):
    if (access_policy.ENV not in {"test", "development"} or db.get_bind().dialect.name != "sqlite"
            or db.scalar(select(ReferenceVersion.id).limit(1))):
        raise RuntimeError("Use a fresh private SQLite reference fixture")
    with _actors(db) as people:
        def publish(kind, code, name, definition, *, previous=None, **extra):
            spec = dict(kind=kind, code=code, name=name, definition=definition, domain="金融统计",
                        source="合成元数据管理办法（演练）", scope="仅适用于本部门合成报送资料",
                        validFrom="2026-11-01" if previous else "2026-01-01") | extra
            body = api.Draft(departmentId="a1", baseVersionId=previous, spec=spec)
            row = api.create(body, people["author"], db)["data"]
            for action, role in (("submit", "author"), ("approve", "reviewer"), ("publish", "publisher")):
                step = api.Step(action=action, revision=row["revision"],
                                note="已核对演练来源、适用范围与引用关系。" if action == "approve" else "")
                row = api.transition(row["id"], step, people[role], db)["data"]
            return row["id"]

        def values(pairs):
            return [dict(value=value, name=label) for value, label in pairs]

        old = publish("codes", "DC-AREA", "地区代码", "机构与客户地区分类的演练编码。",
                      values=values([("A01", "演练东区"), ("A02", "演练西部"), ("A00", "未分类")]))
        areas = values(CODES["DC-AREA"])
        for branch in ("A01", "A02"):
            for city in range(1, 4):
                key = f"{branch}-{city:02d}"
                areas.append(dict(value=key, name=f"演练市 {key}", parentValue=branch))
                areas.extend(dict(value=f"{key}-{n:03d}", name=f"演练区 {key}-{n:03d}", parentValue=key)
                             for n in range(1, 13))
        publish("codes", "DC-AREA", "地区代码", "待核定地区需单列，不能并入其他地区。", previous=old,
                reason="调整西区名称，以待核定地区替换未分类，补充市、区两级编码。", values=areas)
        publish("codes", "DC-CURRENCY", "币种代码", "标记原币币种，跨币种汇总前需折算。",
                values=values(CODES["DC-CURRENCY"]))
        publish("standards", "DC-ORG_REGION", "机构所在地", "报送机构经营所在地，不能直接代替客户所在地。",
                dataType="STRING", codeTable="DC-AREA")
        publish("standards", "DC-CURRENCY", "原币币种", "金额折算前使用的币种标识。",
                dataType="STRING", codeTable="DC-CURRENCY")
        old = publish("standards", "DC-GREEN_BALANCE", "绿色贷款余额", "期末未偿本金，以万元登记。",
                      dataType="DECIMAL(24,2)", unit="万元", domain="绿色金融")
        publish("standards", "DC-GREEN_BALANCE", "绿色贷款余额", "期末未偿本金，以人民币元登记。",
                previous=old, dataType="DECIMAL(24,2)", unit="元", domain="绿色金融", reason="明确存储单位为元。")
        forms = [dict(reportCode=code, itemCode="LOAN") for code in ("M01", "Q01")]
        policy = ("definitions", "FIN-REGION", "合成报送指引（演练）", "地区贷款余额的归属口径。")
        old = publish(*policy, clauses=[dict(number="第1条", text="按机构所在地归属。", items=forms)])
        publish(*policy, previous=old, reason="地区月报调整为按客户所在地填报，季报口径保持不变。",
                clauses=[dict(number="第1条", text="按机构所在地归属。", items=forms[1:]),
                         dict(number="第2条", text="按客户所在地归属。", items=forms[:1])])
    return {"referenceVersions": 9}
