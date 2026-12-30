"""Synthetic native review metadata. Only the isolated desktop seed calls this module.

No sample transactions, account numbers, personal data, SQL execution or external source.
Legacy IDs and the 100-hit 地区代码 pagination scenario stay stable across demo refreshes.
"""
from typing import NamedTuple

from sqlalchemy import select

from backend.app.api.organization import audit
from backend.app.core import access_policy, auth_sessions, scoped_permissions as policy
from backend.app.db.models import Catalog, Column, Dataset, TableLineage, User
from backend.app.db.organization_models import (
    AssetScope, Department, Membership, RoleBinding, ScopedKnowledgeRule, Tenant,
)


class Field(NamedTuple):
    name: str
    title: str
    meaning: str
    dtype: str = "STRING"
    unit: str | None = None


LOAN_MEASURES = (
    Field("customer_id", "客户统一编号", "同一客户多笔贷款共用同一个编号。"),
    Field("loan_rate", "贷款年利率", "统计日合同执行年利率，按折人民币余额加权。", "DECIMAL(9,4)", "%"),
)


def amount(name, title, meaning):
    return Field(name, title, meaning + "。金额以人民币元计。", "DECIMAL(24,2)", "元")


class Topic(NamedTuple):
    code: str
    title: str
    rule: str
    detail: str
    fields: tuple[Field, ...]


# The monthly report sources, units and field identifiers are shared with the scenario seed.
TOPICS = (
    Topic("deposit", "各项存款", "月末余额取月末时点。月日均存款按自然日平均，不能用期初期末均值代替。",
          "存款类别", (
        Field("deposit_type", "存款类别", "按活期、定期等合同属性归类。"),
        amount("daily_avg", "存款日均余额", "统计期每日终值之和除以自然日数"),
        amount("deposit_balance", "存款余额", "期末未支取本金，不含应付利息"),
    )),
    Topic("green", "绿色贷款", "核对项目目录版本。多重绿色标签按主用途归类，同一项目余额仅计一次。",
          "绿色项目类别 × 目录版本", (
        Field("green_class", "绿色项目类别", "项目主用途在演示目录中的归属。"),
        amount("green_balance", "绿色贷款余额", "纳入当期演示目录的未偿本金"),
        Field("taxonomy_version", "项目目录版本", "认定时使用的目录版本，跨期时需核对。"),
    )),
    Topic("micro", "普惠小微贷款", "先按客户合并授信额度，再按当期门槛确定范围。不对每笔合同单独应用门槛。",
          "企业规模 × 合并授信额度", (
        amount("credit_limit", "授信额度", "同一客户有效授信合计，含未使用部分"),
        amount("micro_balance", "普惠小微贷款余额", "符合演示授信范围的期末本金"),
        Field("size_class", "企业规模", "区分小型、微型及个体经营主体。"),
    )),
    Topic("overdue", "逾期贷款", "按统计日仍未清偿的最早到期本金计算逾期天数，区分超过 90 天与满 90 天。",
          "逾期天数 × 到期日", (
        Field("overdue_days", "逾期天数", "统计日与最早未清偿本金到期日的自然日差。", "INTEGER", "天"),
        amount("overdue_balance", "逾期贷款余额", "应还未还的到期本金，不计罚息"),
        Field("due_date", "合同到期日", "合同约定到期日，可能晚于分期付款日。", "DATE"),
    )),
    Topic("risk", "贷款风险分类", "按统计日生效分类确定不良范围。分类变更日期与逾期起算日分开维护。",
          "生效风险等级", (
        Field("risk_level", "风险等级", "以最新生效的分类结果为准。"),
        amount("npl_balance", "不良贷款余额", "纳入次级、可疑、损失分类的本金合计"),
        Field("classified_on", "分类生效日", "用于确认统计日适用哪一版分类。", "DATE"),
    )),
    Topic("cross", "跨境结算", "按结算日汇总当期流量。冲正按原方向冲减，不能累加各月期末余额替代。",
          "对手方国别 × 收付方向", (
        Field("country", "对手方国家或地区", "对手方常驻地，与开户行所在地区分。"),
        amount("settled_amount", "跨境结算金额", "统计期内已完成结算的发生额，扣除冲正"),
        Field("direction", "收付方向", "区分收款、付款方向，分别汇总。"),
    )),
    Topic("loan", "各项贷款", "取期末尚未清偿的本金，排除已核销金额。跨期对比先确认地区归属和币种。",
          "贷款种类", (
        Field("loan_type", "贷款种类", "按产品用途归类，不按担保类型分类。"),
        amount("loan_balance", "贷款余额", "期末表内未偿本金"),
        amount("write_off", "本期核销额", "统计期内核销的本金，属于流量"),
    )),
    Topic("bill", "票据融资", "贴现发生额按受理日累计，余额按统计日持有状态判断。转出不重复计入持有余额。",
          "票据类别 × 到期日", (
        Field("bill_type", "票据类别", "按承兑方类别区分票据。"),
        amount("discount_amount", "票据贴现发生额", "本期首次办理贴现的票面金额"),
        Field("maturity_date", "票据到期日", "票据载明的到期日。", "DATE"),
    )),
    Topic("card", "信用卡业务", "按卡片去重统计活跃卡数。主附卡共享额度只计一份，动用额按已入账金额统计。",
          "主附卡共享额度组", (
        Field("active_count", "活跃卡数", "统计期有合格交易的卡片数。", "BIGINT", "张"),
        amount("used_amount", "已用额度", "统计日已入账且未偿还的额度占用"),
        amount("shared_limit", "共享额度", "主附卡共用的额度上限"),
    )),
    Topic("bond", "债券投资", "区分面值与市值。估值以统计日有效价格计算，估值缺失时标记待核验。",
          "债券品种", (
        Field("bond_type", "债券品种", "按发行主体和债券属性归类。"),
        amount("market_value", "债券市值", "统计日持仓数量乘单位估值"),
        amount("face_value", "债券面值", "存续债券的票面本金合计"),
    )),
    Topic("liquidity", "流动性管理", "流动性覆盖水平以汇总后分子除以分母。净流出为零时单独标记，避免直接求商。",
          "观察窗口", (
        amount("liquid_assets", "流动性资产", "统计日按演示折扣率调整后的可用资产"),
        amount("net_outflows", "现金净流出", "未来三十天预计流出减去允许抵扣的流入"),
        Field("horizon_days", "观察窗口", "用于压力情景的未来自然日数。", "INTEGER", "天"),
    )),
    Topic("mortgage", "住房按揭贷款", "按揭成数基于贷款额与抵押物估值计算。汇总时不得直接对各笔成数求和。",
          "按揭成数", (
        Field("ltv_ratio", "贷款价值比", "贷款额除以同一时点评估价值，以百分数记录。", "DECIMAL(9,4)", "%"),
        amount("mortgage_balance", "住房按揭余额", "统计日仍存续的住房按揭本金"),
        amount("collateral_value", "抵押物估值", "统计日已生效的押品估值"),
    )),
)

COMMON = (
    Field("stat_date", "统计日期", "本次统计所属日期，区别于写入时间。", "DATE"),
    Field("org_id", "报送机构代码", "演示机构标识，用于区分同地区多个机构。"),
    Field("org_region", "机构所在地", "报送机构经营所在地，不能默认代替客户所在地。"),
    Field("client_region", "客户所在地", "按本期适用条款认定的客户归属地。"),
    Field("currency", "币种", "原币标识。汇总不同币种前需进行折算。"),
    Field("balance", "原币余额", "统计日原币余额，不能直接跨币种相加。", "DECIMAL(24,2)", "原币元"),
    amount("balance_cny", "折人民币余额", "按统计日演示汇率折算的期末余额"),
)

# variant, layer, title, grain, extra fields
VARIANTS = (
    ("raw", "ODS", "源报文", "接收批次 × 报文序号", (
        Field("batch_no", "报送批次", "同一统计日可能有多个更正批次。"),
        Field("line_no", "报文序号", "批次内部序号。", "BIGINT"),
    )),
    ("clean", "DWD", "标准明细", "统计日 × 机构 × 来源记录", (
        Field("revision", "更正版本", "保留已接受更正的最后版本。", "INTEGER"),
        Field("valid_flag", "有效标志", "标记记录是否通过格式及范围检查。", "BOOLEAN"),
    )),
    ("daily", "DWS", "日终快照", "日 × 机构 × 客户归属地 × 币种", (
        Field("close_time", "日终时间", "当日汇总批次完成时间。", "TIMESTAMP"),
    )),
    ("monthly", "DWS", "月度汇总", "月 × 机构 × 客户归属地 × 币种", (
        Field("as_of", "口径生效日", "按统计日选取适用口径，不能默认用最新版本。", "DATE"),
    )),
    ("report", "ADS", "报送底表", "统计月 × 报表行 × 报表列 × 机构", (
        Field("item_code", "报送表项代码", "与报表编号联合定位表项。"),
        Field("form_code", "报表编号", "不同频度的报表可以使用同名表项。"),
    )),
    ("quarterly", "ADS", "季度对照", "季度 × 机构 × 客户归属地 × 币种", (
        amount("previous_cny", "上季末余额", "同一统计范围上一季末余额"),
        amount("last_year_cny", "上年同期余额", "上年同期季末余额，非上一季末余额"),
    )),
    ("check", "OLVER", "复核清单", "统计月 × 机构 × 校验项", (
        Field("check_code", "校验项编号", "定位本轮核验使用的勾稽项。"),
        Field("check_state", "核验状态", "区分待核验、已确认与待更正。"),
        amount("delta_cny", "核验差额", "报送值与同口径重算值之差"),
    )),
)

# Stable IDs, display labels, home departments, initial roles. No default password.
ACCOUNTS = (
    ("reader", "统计查询与智能指引", "a1", ("BASIC", "AGENT")),
    ("author", "口径编制员", "a1", ("BASIC", "AUTHOR")),
    ("reviewer", "口径审核员", "a1", ("BASIC", "REVIEWER")),
    ("publisher", "口径发布员", "a1", ("BASIC", "PUBLISHER")),
    ("basic", "只读查询员", "a1", ("BASIC",)),
    ("analyst", "技术部查询员", "a2", ("BASIC",)),
    ("external", "乙单位查询员", "b1", ("BASIC",)),
    ("manager", "甲单位管理员", "a", ("UNIT_ADMIN",)),
    ("successor", "接替编制员", "a1", ("BASIC", "AUTHOR")),
    ("supervisor", "口径核定人", "a1", ("BASIC", "PUBLISHER")),
)


def upgrade_accounts(db, password_hash):
    """Add only the two synthetic successors to the independent upgrade copy."""
    for name, label, department, roles in ACCOUNTS[8:]:
        if db.scalar(select(User.id).where(User.username == name)):
            raise RuntimeError("演练账号重名，已停止升级，旧样本保持原状。")
        person = User(username=name, role="SCOPED", display_name=label, status="ENABLED", password_hash=password_hash)
        db.add(person)
        db.flush()
        db.add(Membership(user_id=person.id, tenant_id=department[0]))
        db.flush()
        for role in roles:
            db.add(RoleBinding(id=f"{name}-{role}", user_id=person.id, tenant_id=department[0],
                               role_code=role, department_id=department))
        db.flush()


def _accounts(db, password_hash):
    db.add_all([Tenant(id="a", name="演示单位甲"), Tenant(id="b", name="演示单位乙")])
    people = {}
    for i, (name, label, _, _) in enumerate(ACCOUNTS, 1):
        people[i] = User(id=i, username=name, role="SCOPED", display_name=label,
                         status="ENABLED", password_hash=password_hash)
    db.add_all(people.values())
    db.flush()
    for dept, name in (("a1", "统计部"), ("a2", "技术部"), ("b1", "统计部")):
        db.add(Department(id=dept, tenant_id=dept[0], name=name))
    for tenant in ("a", "b"):
        policy.initialize_roles(db, tenant)
    for i, (_, _, dept, _) in enumerate(ACCOUNTS, 1):
        db.add(Membership(user_id=i, tenant_id=dept[0]))
    db.flush()
    for i, (name, _, dept, codes) in enumerate(ACCOUNTS, 1):
        for code in codes:
            db.add(RoleBinding(id=f"{name}-{code}", user_id=i, tenant_id=dept[0],
                               role_code=code, department_id=None if code == "UNIT_ADMIN" else dept))
    # These two grants alone must never confer read or write access to a2.
    for code in ("AUTHOR", "AGENT"):
        db.add(RoleBinding(id=f"reader-a2-{code}", user_id=1, tenant_id="a",
                           role_code=code, department_id="a2"))
    return people


def _data(key, table, title, fields, layer, grain, description, catalog, dept="a1"):
    row = Dataset(asset_id=key, table_name=table, biz_name=title, owner_tenant_id=dept[0],
                  workspace_code="s", layer_code=layer, catalog_code=catalog, grain=grain,
                  biz_definition=f"【合成元数据】{description} 粒度为{grain}。")
    row.columns = [
        Column(asset_id=f"{key}-{i}", ordinal_no=i, column_name=f.name, cn_name=f.title,
               data_type=f.dtype, biz_definition=f.meaning, unit=f.unit)
        for i, f in enumerate(fields)
    ]
    return row, AssetScope(dataset_id=key, tenant_id=dept[0], department_id=dept)


def add_org_dimension(db):
    """Additional isolated reference dataset, outside the original lineage fixtures."""
    from datetime import datetime
    from backend.app.db.models import ChangeLog
    fields = (
        Field("org_id", "报送机构代码", "统计报送体系分配的机构标识。"),
        Field("org_name", "机构名称", "统计日有效的机构全称。"),
        Field("parent_org_id", "上级机构代码", "汇总归属的上一级机构。"),
        Field("stat_date", "统计日期", "机构关系快照所属日期。", "DATE"),
    )
    row, scope = _data("ref-org", "DIM_ORG", "报送机构维表", fields, "DIM", "统计日 × 机构",
                       "按统计日查询报送机构名称与上级机构。", "org")
    row.update_freq, row.tech_owner = "每日", "数仓维护岗"
    row.data_updated_at = datetime(2026, 12, 1, 7)
    for c in row.columns:
        c.ordinal_no += 1
    db.add(Catalog(catalog_code="org", catalog_name="机构信息"))
    db.flush()
    db.add(row)
    db.flush()
    db.add_all([scope, ChangeLog(dataset_id=row.asset_id, change_date=datetime(2026, 11, 15, 7),
                                 change_type="元数据登记", content="登记机构维表。", changed_by="合成目录维护岗")])
    db.flush()
    return len(fields)


def _regional():
    """Retain the stable lookup/escaping regression cases and add meaningful segments."""
    terms = ("全部期限", "一年以内", "一至五年", "五年以上", "浮动利率",
             "固定利率", "抵押担保", "质押担保", "保证担保", "信用方式")
    groups = ("全部借款人", "住户", "非金融企业", "小型企业", "微型企业",
              "个体工商户", "农户", "制造业企业", "服务业企业", "涉农企业")
    regions = (
        Field("org_region", "地区代码", "报送机构经营所在地。"),
        Field("client_region", "地区代码", "按当期条款确定的客户所在地。"),
        Field("old_region", "地区代码", "区划调整前的历史归属地，仅供追溯。"),
        Field("region", "地区代码", "当前版本最终使用的统计归属地。"),
    )
    common_fields = tuple(f for f in COMMON if f.name in {"stat_date", "org_id", "currency", "balance_cny"})
    loan = next(t for t in TOPICS if t.code == "loan")
    loan_balance = next(f for f in loan.fields if f.name == "loan_balance")
    for i in range(120):
        dept = "a1" if i < 100 else "a2" if i < 110 else "b1"
        key = f"visible-{i:03}" if i < 100 else f"hidden-{i:03}"
        table = "REGION" if i in (99, 111) else f"source{i}"
        title = f"地区贷款 {i + 1:03}"
        meaning = f"{groups[(i // 10) % 10]}，{terms[i % 10]}。不同划分可能重叠，不能直接合计。"
        fields = regions
        if i == 0:
            fields += (Field("rate%growth", "同比增速", "保留百分号的历史字段，测试字面量检索。", "DECIMAL(9,4)", "%"),
                       Field("orgXregion", "历史机构归属", "与 org_region 近似但含义不同。"))
        if i >= 100:
            area = "技术部专属" if dept == "a2" else "乙单位专属"
            fields += (Field("hidden-only", area, "用于检验部门与单位隔离。"),)
            title = f"{area} · {terms[i % 10]}"
        fields += common_fields + (loan_balance,)
        yield _data(key, table, title, fields, "ODS", "统计日 × 机构 × 地区 × 币种",
                    meaning, "test", dept)


def _rules(db, people, topic):
    # Synthetic historical states with the same role separation and dual audit records
    # as real edits. Follow-up changes use the normal scoped knowledge endpoints.
    pending = {
        "micro": ("DRAFT", "补充关联客户的授信归集范围。"),
        "deposit": ("PENDING_REVIEW", "节假日沿用上一个营业日终值。"),
        "bond": ("APPROVED", "估值来源变更时需登记起始日。"),
        "mortgage": ("REJECTED", "尝试使用上期末估值作为统一分母。"),
    }
    states = [("PUBLISHED", "")]
    if topic.code in pending:
        states.append(pending[topic.code])
    for version, (state, extra) in enumerate(states, 1):
        events = [(2, "CREATE")]
        if state != "DRAFT":
            events.append((2, "SUBMIT"))
        note = None
        if state in {"APPROVED", "PUBLISHED", "REJECTED"}:
            events.append((3, "REJECT" if state == "REJECTED" else "APPROVE"))
            note = ("分母时点与贷款额不一致，请重新核对。"
                    if state == "REJECTED" else f"已核验{topic.title}的字段、统计时点与适用范围。")
        if state == "PUBLISHED":
            events.append((4, "PUBLISH"))
        key = f"rule-{topic.code}-{version}"
        db.add(ScopedKnowledgeRule(
            id=key, tenant_id="a", department_id="a1", dataset_id=f"demo-{topic.code}",
            code=f"DEMO_{topic.code.upper()}", name=f"{topic.title}核验要点",
            version=version, revision=len(events), content=topic.rule + extra, status=state,
            author_id=2, reviewer_id=3 if note else None, publisher_id=4 if state == "PUBLISHED" else None,
            review_note=note, updated_at=auth_sessions.now(),
        ))
        for actor, action in events:
            audit(db, people[actor], f"SCOPED_RULE_{action}", key, "a")
    return len(states)


def seed_directory(db, password_hash: str) -> dict:
    """Populate an empty local review schema. Caller owns transaction and publication."""
    if (access_policy.ENV not in {"test", "development"} or db.get_bind().dialect.name != "sqlite"
            or not password_hash or any(db.scalar(select(model).limit(1)) is not None
                                        for model in (User, Tenant, Dataset, Catalog))):
        raise RuntimeError("Demo directory requires an empty, isolated local SQLite schema")
    people = _accounts(db, password_hash)
    db.add(Catalog(catalog_code="test", catalog_name="地区贷款兼容样例"))
    db.add_all(Catalog(catalog_code=t.code, catalog_name=t.title) for t in TOPICS)
    db.flush()

    entries = list(_regional())
    links = []
    for topic in TOPICS:
        ids = {}
        for variant, layer, label, grain, extra in VARIANTS:
            suffix = "" if variant == "monthly" else "-" + variant
            key = ids[variant] = f"demo-{topic.code}{suffix}"
            table = f"{layer}_{topic.code.upper()}_{variant.upper()}"
            title = f"{topic.title} · {label}"
            if layer == "DWS" or variant == "quarterly":
                grain += " × " + topic.detail
            if key == "demo-loan-clean":
                extra += LOAN_MEASURES
            if key == "demo-loan":
                grain += " × 合同期限档次"
                extra += (Field("loan_term_band", "合同期限档次", "按原始合同期限划分短期、中长期等类别，区别于剩余期限。"),
                          Field("pt_month", "归档月份分区", "与统计日同月，按六位年月 YYYYMM 存储。", "STRING"))
            entries.append(_data(key, table, title, COMMON + topic.fields + extra, layer, grain,
                                 title + "。" + topic.rule, topic.code))
        for src, dst in (("raw", "clean"), ("clean", "daily"), ("daily", "monthly"),
                         ("monthly", "report"), ("monthly", "quarterly"), ("monthly", "check"),
                         ("report", "check")):
            links.append(TableLineage(src_asset_id=ids[src], dst_asset_id=ids[dst],
                                      evidence="INFERRED" if dst == "quarterly" else "CONFIRMED"))

    # The a2 input is deliberately absent from the a1 reader's direct lineage.
    links.extend([TableLineage(src_asset_id="hidden-101", dst_asset_id="demo-green"),
                  TableLineage(src_asset_id="visible-000", dst_asset_id="demo-loan")])
    db.add_all(row for row, _ in entries)
    db.flush()
    db.add_all(scope for _, scope in entries)
    db.add_all(links)
    db.flush()
    from backend.app.demo_detail import enrich
    enrich(db)
    dimension_fields = add_org_dimension(db)
    rules = sum(_rules(db, people, topic) for topic in TOPICS)
    db.flush()
    return {
        "users": len(people), "domains": len(TOPICS), "datasets": 1 + len(entries),
        "readerDatasets": 1 + sum(scope.department_id == "a1" for _, scope in entries),
        "fields": dimension_fields + sum(len(row.columns) for row, _ in entries),
        "lineage": len(links), "rules": rules,
        "queries": ["绿色贷款", "DWS_GREEN_MONTHLY", "逾期天数", "地区代码", "hidden-only"],
    }


def ensure_policy_checker(db, password_hash):
    """Add a separate reviewer only to the staged synthetic copy. Never repurpose another user."""
    if access_policy.ENV not in {"test", "development"}:
        raise RuntimeError("Local synthetic account only")
    name, binding_id = "policy_checker", "policy-checker-UNIT_ADMIN"
    prior = db.scalar(select(User).where(User.username == name))
    if prior is not None:
        binding = db.get(RoleBinding, binding_id)
        if (binding and prior.role == "SCOPED" and binding.user_id == prior.id and binding.tenant_id == "a"
                and binding.department_id is None and binding.role_code == "UNIT_ADMIN"):
            return False
        raise RuntimeError("演示审批人账号重名，已停止升级，旧样本保持原状。")
    person = User(username=name, role="SCOPED", display_name="甲单位策略复核员",
                  status="ENABLED", password_hash=password_hash)
    db.add(person)
    db.flush()
    db.add(Membership(user_id=person.id, tenant_id="a"))
    db.flush()
    db.add(RoleBinding(id=binding_id, user_id=person.id, tenant_id="a", role_code="UNIT_ADMIN",
                       department_id=None))
    db.flush()
    return True


def add_demo_maintainer(db, password_hash):
    """Give the isolated synthetic copy a dedicated responder, never upgrade an existing account."""
    if access_policy.ENV not in {"test", "development"} or db.get_bind().dialect.name != "sqlite":
        raise RuntimeError("Local synthetic account only")
    if db.scalar(select(User).where(User.username == "maintainer")):
        raise RuntimeError("演示维护员账号重名，旧样本保持原状。")
    person = User(username="maintainer", role="SCOPED", display_name="甲单位数据维护员",
                  status="ENABLED", password_hash=password_hash)
    db.add(person)
    db.flush()
    db.add(Membership(user_id=person.id, tenant_id="a"))
    db.flush()
    db.add(RoleBinding(id="demo-maintainer", user_id=person.id, tenant_id="a",
                       role_code="MAINTAINER", department_id="a1"))
    db.flush()
    return person
