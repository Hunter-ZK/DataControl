"""Synthetic reporting drills for the isolated desktop demo. No warehouse or model calls.

The regular write services commit independently. Build in a fresh, private SQLite
file and expose that file only after the entire seed and integrity checks succeed.
"""
from collections import Counter
from contextlib import contextmanager
from datetime import date
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app.api import scoped_reports as reports, scoped_work as work
from backend.app.core import access_policy, auth_sessions, guidance, report_service, work_queue
from backend.app.db.application_models import AuthSession
from backend.app.db.models import User
from backend.app.db.report_models import ReportIssue, ReportItem, ReportVersion
from backend.app.db.work_models import WorkItem

NOV = date(2026, 11, 30)
SEP = date(2026, 9, 30)


@contextmanager
def _actors(db):
    people = {}
    try:
        for name in ("reader", "author", "reviewer", "publisher"):
            actor = db.scalars(select(User).filter_by(username=name, role="SCOPED")).one()
            audience = "portal" if name == "reader" else "admin"
            token = auth_sessions.issue(db, actor, audience=audience)
            actor._auth_session_digest = auth_sessions.token_digest(token)
            people[name] = actor
        yield people
    finally:
        db.rollback()
        for actor in people.values():
            auth_sessions.revoke(db, actor._auth_session_digest, actor.id)
            del actor._auth_session_digest


def _definitions(db, people):
    def stage(draft, target="publish", previous=None):
        """Exercise normal authorization, validation, segregation and dual audits."""
        if previous:
            draft = {**draft, "baseVersionId": previous["versionId"]}
        row = reports.create(reports.Draft(**draft), people["author"], db)["data"]
        if target == "draft":
            return row
        steps = [("submit", "author", "")]
        if target == "reject":
            steps.append(("reject", "reviewer", "请补充抵押物估值日与贷款统计日不一致时的处理办法。"))
        else:
            steps += [("approve", "reviewer", "已核对合成制度条款、字段和适用日期。"),
                      ("publish", "publisher", ""),
                      ("withdraw", "publisher", "旧表样将原币和折人民币混用，停止引用。")]
        for action, role, note in steps:
            change = reports.Transition(action=action, revision=row["revision"], note=note)
            row = reports.transition(row["versionId"], change, people[role], db)["data"]
            if target == action:
                return row
        raise ValueError("Unknown demo workflow stage")

    def issue(row, reason):
        body = reports.Feedback(versionId=row["versionId"], period=NOV, reason=reason)
        return reports.feedback(body, people["reader"], db)["data"]

    def item(domain, code, title, key, cell, name, field, definition, filters, check, **extra):
        return {
            "departmentId": "a1", "reportCode": code, "reportName": title, "itemCode": key,
            "datasetId": "demo-" + domain, "columnName": field, "name": name, "position": cell,
            "formVersion": "2026.1", "validFrom": "2026-01-01", "topic": title.removesuffix("月报"),
            "definition": definition, "filters": filters, "unit": "元", "geography": "机构所在地",
            "grain": "机构×月末", "aggregation": "同一月末按机构汇总折人民币金额，禁止跨期累加",
            "nullPolicy": "缺失值单列复核，不得按零填报", "joinContract": "仅限本表，禁止跨表关联",
            "reconciliation": check, "sourceTitle": f"合成演练手册 · {title}",
            "sourceClause": f"{code}/{key} {cell} · {definition}。{filters}。",
        } | extra

    # Retain the original ambiguity drill. At September month-end both use
    # org_region. From November only the monthly report changes attribution.
    def regional(code, title, version):
        geography = "机构所在地" if version == 1 else "客户所在地"
        return item("loan", code, title, "LOAN", "B12" if version == 1 else "C13", "地区贷款余额",
                    "org_region" if version == 1 else "client_region",
                    "按期末贷款余额汇总，地区归属依据当期制度。", "期末有效贷款", "各地区之和与同口径合计核对",
                    datasetId="visible-000", topic="金融统计", formVersion=f"2026.{version}",
                    validFrom="2026-01-01" if version == 1 else "2026-11-01",
                    geography=geography, unit="万元", grain="地区×期末",
                    aggregation="先按地区汇总，时点余额不可跨期相加", nullPolicy="地区缺失单列待核",
                    sourceTitle="合成报送指引（演练）", sourceClause=f"第{version}条 按{geography}归属。")

    prior = stage(regional("M01", "地区贷款月报", 1))
    monthly = stage(regional("M01", "地区贷款月报", 2), previous=prior)
    stage(regional("Q01", "地区贷款季报", 1))

    stage(item("deposit", "M02", "存款结构月报", "END", "B03", "期末存款余额", "deposit_balance",
               "期末存款按存款类型列示", "取月末在账存款并剔除冻结保证金", "同一机构各存款类型之和与本机构合计核对",
               grain="机构×存款类型×月末"))
    stage(item("deposit", "M02", "存款结构月报", "AVG", "B04", "月日均存款余额", "daily_avg",
               "自然月每日终了存款余额之和除以当月日历天数", "包含节假日", "日均值乘以日历天数应等于月内逐日余额之和",
               grain="机构×自然月", aggregation="同月同天数按机构汇总，跨月按天数加权",
               nullPolicy="缺少任何自然日则暂停计算，不得缩小分母"))

    green = item("green", "G01", "绿色金融月报", "GREEN", "C06", "绿色贷款余额", "green_balance",
                 "月末符合演练目录的绿色贷款本金", "仅计入已核准绿色分类", "绿色贷款不得超过同范围贷款总额",
                 grain="机构×绿色分类×月末")
    published = stage(green)
    issue(published, "同一项目命中多个绿色分类时如何避免重复统计？")
    stage({**green, "filters": "多个分类仅按核准主分类计入一次", "validFrom": "2026-11-01",
           "formVersion": "2026.2", "sourceClause": "G01 修订第二条 · 多分类项目按核准主分类去重。"},
          target="submit", previous=published)

    stage(item("micro", "I01", "普惠小微月报", "MICRO", "D10", "普惠小微贷款余额", "micro_balance",
               "演练授信上限以内的小微贷款本金", "同一客户合并授信不超过一千万元，含等号",
               "核对门槛两侧样本，核准后再按客户所在地汇总", geography="客户所在地",
               aggregation="先合并同一客户授信再筛选，最后按地区汇总余额", grain="客户地区×月末"))

    def overdue(condition):
        return item("overdue", "R01", "信贷风险月报", "PAST_DUE", "B08", "逾期贷款余额", "overdue_balance",
                    "按期末连续逾期天数归入相应档次", condition, "分档余额之和与相同统计范围逾期合计核对",
                    nullPolicy="逾期天数为空时退回核实，禁止归入正常类")

    # Same effective date, newer approval. The original remains in the audit history.
    old = stage(overdue("连续逾期超过90天"))
    case = issue(old, "连续逾期恰好90天的余额是否进入本档？")
    corrected = stage(overdue("连续逾期达到90天，包含第90天"), previous=old)
    closure = reports.Resolve(versionId=corrected["versionId"], revision=case["revision"],
                              resolution="已发布同起日更正版本，补充第90天的边界处理。")
    reports.close_case(case["id"], closure, people["publisher"], db)
    stage(item("risk", "R01", "信贷风险月报", "NPL", "B09", "不良贷款余额", "npl_balance",
               "按月末核定风险等级归集不良贷款", "次级、可疑和损失三类", "三类余额合计与不良贷款总额勾稽",
               grain="机构×风险等级×月末"))
    stage(item("cross", "X01", "跨境结算月报", "FLOW", "C02", "跨境结算发生额", "settled_amount",
               "月内完成清算的跨境结算金额", "按收付方向分别核算已清算项，冲正按原方向冲减", "各国别合计与同期跨境结算总额核对",
               grain="国别×自然月", geography="交易对手国别", aggregation="按清算月汇总，不重叠月份可累加"))
    loan = stage(item("loan", "L01", "信贷结构月报", "TOTAL", "B01", "各项贷款余额", "loan_balance",
                      "当月末各类贷款本金折人民币合计", "贷款类型有效，排除已核销项", "按贷款类型加总与合计行核对"))
    stage(item("bill", "B01", "票据融资月报", "DISCOUNT", "B05", "票据贴现发生额", "discount_amount",
               "当月首次贴现票面金额折人民币", "剔除转贴现", "按票据类型汇总核对贴现总额",
               grain="票据类型×自然月", aggregation="同一票据仅计一次，不重叠月份可累加"))
    stage(item("card", "C01", "银行卡月报", "ACTIVE", "C11", "活跃卡张数", "active_count",
               "月内有有效交易的卡片张数", "排除冲正和撤销交易", "活跃卡张数不超过同范围发卡量",
               unit="张", grain="发卡机构×自然月", aggregation="同一张卡在当月仅计一次，跨月重新去重"))
    stage(item("card", "C01", "银行卡月报", "USED", "C12", "信用卡已用额度", "used_amount",
               "月末占用授信的金额", "不含未生效预授权", "核对可用额度与已用额度之和"), target="approve")
    stage(item("bond", "T01", "债券估值月报", "MARKET", "B15", "债券市值", "market_value",
               "按月末核准估值折人民币计量", "仅计持有中证券", "按券种汇总与持仓估值合计核对",
               nullPolicy="估值缺失须人工确认，不得以面值替代", joinContract=""))
    stage(item("liquidity", "F01", "流动性月报", "LIQUID", "A08", "流动性资产余额", "liquid_assets",
               "经核准可及时变现的资产折算额", "剔除已质押部分", "按机构核对折算前后差额"))
    stage(item("liquidity", "F01", "流动性月报", "OUT", "A09", "未来净现金流出", "net_outflows",
               "未来三十日预计流出与核准流入之差", "只计统计日后的三十个自然日", "与流出和核准流入分项勾稽",
               aggregation="同一预测起点合计，重叠窗口严禁累加"), target="draft")
    mortgage = stage(item("mortgage", "H01", "住房信贷月报", "HOME", "D15", "住房贷款余额", "mortgage_balance",
                          "个人住房贷款月末未偿本金", "住宅用途且未结清", "按客户地区核对余额合计",
                          geography="客户所在地", grain="客户地区×月末"))
    stage(item("mortgage", "H01", "住房信贷月报", "LTV", "D16", "住房贷款抵押率", "ltv_ratio",
               "贷款余额与抵押物估值之比", "排除估值为零项", "核对分子与分母的统计范围",
               unit="%", aggregation="汇总本金除以汇总估值后乘以100，禁止平均单笔比例"), target="reject")

    # These exercise expiry and withdrawal separately. Neither is a current answer.
    stage(item("deposit", "Z01", "存款过渡月报", "OLD", "B01", "过渡期存款余额", "balance_cny",
               "并表过渡期保留的存款合计", "仅含并表范围机构", "与并表清单核对", validTo="2026-10-01"))
    stage(item("cross", "Z02", "旧版结算月报", "OLD", "A03", "旧版结算余额", "balance",
               "已停止使用的演练表样", "仅供撤回演练", "禁止引用和汇总"), target="withdraw")
    return monthly, published, loan, mortgage


def _tasks(db, reader, monthly, green, loan, mortgage):
    factory = sessionmaker(db.get_bind(), expire_on_commit=False)

    def submit(row, question, *, target="review", **values):
        kind = "sql_diff" if "sqlBefore" in values else "extraction"
        body = work.NewWork(requestKey=uuid4(), question=question, datasetId=row["datasetId"],
                            itemId=row["itemId"], period=NOV, kind=kind, **values)
        task = work.create(body, reader, db)["data"]
        if target in {"approve", "review"}:
            if work_queue.run_once(factory) != "awaiting_review":
                raise RuntimeError("Synthetic analysis did not reach review")
            task = work_queue.get(db, reader, task["id"])
        if target in {"approve", "cancel"}:
            action = work.Decision(requestKey=uuid4(), action=target, version=task["version"])
            work.decide(task["id"], action, reader, db)

    submit(monthly, "核对十一月地区贷款月报的地区归属字段", fields=["client_region"], target="approve")
    submit(loan, "取消演练 · 本次无需汇总各项贷款", target="cancel")
    submit(green, "按绿色分类准备月末取数方案", fields=["stat_date", "org_id", "green_class", "green_balance"])
    sql = f"SELECT org_region, SUM(loan_balance) FROM {loan['tableName']} "
    submit(loan, "逐行筛选和汇总后筛选能否互换？以门槛10为例",
           sqlBefore=sql + "WHERE loan_balance >= 10 GROUP BY org_region",
           sqlAfter=sql + "GROUP BY org_region HAVING SUM(loan_balance) >= 10")
    submit(mortgage, "按客户所在地核对住房贷款余额，请补充统计日、地区及余额字段", target="input")


def seed_scenarios(db) -> dict:
    """Call only after demo_directory.seed_directory, before starting any workers."""
    if access_policy.ENV not in {"test", "development"} or db.get_bind().dialect.name != "sqlite":
        raise RuntimeError("Demo scenarios require a private desktop SQLite profile")
    work_queue.require_enabled()
    db.flush()
    if any(db.scalar(select(model).limit(1)) is not None for model in (ReportItem, WorkItem, AuthSession)):
        raise RuntimeError("Never append demo scenarios to an existing profile")
    with _actors(db) as people:
        reader = people["reader"]
        monthly, green, loan, mortgage = _definitions(db, people)
        _tasks(db, reader, monthly, green, loan, mortgage)
        prompts = [
            {"question": "请问地区贷款余额的口径是什么？"},
            {"question": "绿色贷款余额的取数字段是什么？"},
            {"itemId": monthly["itemId"], "rightPeriod": SEP},
        ]
        for prompt in prompts:
            guidance.ask(db, reader, guidance.Ask(period=NOV, requestKey=uuid4(), **prompt))
        active = report_service.search(db, reader, NOV)["total"]
        tasks = Counter(row["status"] for row in work_queue.list_tasks(db, reader))

    versions = Counter(db.scalars(select(ReportVersion.status)))
    cases = Counter(db.scalars(select(ReportIssue.status)))
    return {"reportItems": len(db.scalars(select(ReportItem.id)).all()),
            "reportVersions": sum(versions.values()), "activeReports": active,
            "reportStates": dict(versions), "reportIssues": dict(cases),
            "workItems": sum(tasks.values()), "workStates": dict(tasks), "guidanceRuns": len(prompts),
            "reportQueries": ["地区贷款余额", "绿色贷款余额", "逾期贷款余额", "住房贷款余额", "债券市值"]}
