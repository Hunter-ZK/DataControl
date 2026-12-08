"""Reproducible published-rule retrieval benchmark, with isolated synthetic metadata.

No HTTP model call, no real business records, no writes to the Portal database.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.api.agent_assets import published_business_rules
from backend.app.db.models import (
    Base, BusinessRule, BusinessRuleAsset, Catalog, CodeTable, Column,
    Dataset, DataStandard, Metric, StatisticalSystem,
)

FIXTURE = ROOT / "benchmarks/v2/business_rule_retrieval.json"


def seed(db: Session, fixture: dict) -> None:
    now = datetime(2026, 1, 1)
    db.add(Catalog(catalog_code="SYN", catalog_name="Synthetic"))
    db.add_all([
        Dataset(asset_id="DS_LOAN", table_name="demo.loan", biz_name="合成贷款",
                workspace_code="demo", layer_code="DWD", catalog_code="SYN"),
        Dataset(asset_id="DS_DEPOSIT", table_name="demo.deposit", biz_name="合成存款",
                workspace_code="demo", layer_code="DWD", catalog_code="SYN"),
        StatisticalSystem(asset_id="SS_LOAN", stat_system_code="LOAN_SYS", stat_system_name="合成贷款统计制度"),
    ])
    db.flush()
    db.add_all([
        Column(asset_id="COL_BALANCE", dataset_id="DS_DEPOSIT", column_name="balance",
               ordinal_no=1, data_type="decimal(20,2)"),
        Metric(asset_id="MT_LOAN", metric_code="loan_balance", metric_name="合成贷款余额",
               source_dataset_id="DS_LOAN", stat_system_code="LOAN_SYS", aggregation="SUM", measure_column="balance"),
        CodeTable(asset_id="CT_CURRENCY", code_table_no="CURRENCY", code_table_name="合成币种"),
        DataStandard(asset_id="STD_AMOUNT", standard_no="AMOUNT", standard_name="合成金额单位"),
    ])
    for item in fixture["rules"]:
        status = item.get("status", "PUBLISHED")
        db.add(BusinessRule(
            rule_code=item["code"], version=item.get("version", 1), rule_name=item["name"],
            rule_type="GENERAL", content=item["content"], keywords=item.get("keywords", ""),
            status=status, source_ref="synthetic_fixture",
            reviewed_at=now if status != "DRAFT" else None,
            published_at=now if status in {"PUBLISHED", "SUPERSEDED"} else None,
            asset_links=[BusinessRuleAsset(asset_type=kind, asset_id=aid) for kind, aid in item["links"]],
        ))
    # Regression for the old "first 250 by rule code" cap: all distractors
    # share one term, but the relevant rule must be ranked ahead of them.
    for i in range(300):
        db.add(BusinessRule(rule_code=f"AAA_DISTRACTOR_{i:03d}", version=1,
                            rule_name="跨期", rule_type="GENERAL", content="一般合成说明。",
                            status="PUBLISHED", reviewed_at=now, published_at=now))
    db.commit()


def measure(db: Session, spec: dict) -> dict:
    result = published_business_rules(
        q=spec["q"], asset_ref=spec.get("asset_refs", []), metric_code=spec.get("metric_codes", []),
        code_table_no=spec.get("code_table_nos", []), standard_no=spec.get("standard_nos", []),
        limit=spec.get("limit", 6), db=db,
    )["data"]
    rows = result["rules"]
    got = [(row["ruleCode"], row["version"]) for row in rows]
    gold = {tuple(row) for row in spec["expected"]}
    matches = gold.intersection(got)
    direct = {row["ruleCode"] for row in rows if row["matchBasis"] == "asset_link"}
    missing = {row["ruleCode"] for row in rows if row["missingLinkedAssets"]}
    forbidden = {"RULE_UNPUBLISHED", "RULE_REJECTED"}.union(spec.get("forbidden", []))
    leaks = [row for row in rows if row["status"] != "PUBLISHED"
             or row["ruleCode"] in forbidden
             or (row["ruleCode"] == "RULE_LOAN_REGION" and row["version"] != 2)]
    failures = []
    if matches != gold:
        failures.append("missing_expected_rule_version")
    if not set(spec.get("direct", [])).issubset(direct):
        failures.append("missing_expected_direct_scope")
    if not set(spec.get("missing", [])).issubset(missing):
        failures.append("missing_stale_asset_warning")
    if spec.get("first") and (not got or got[0][0] != spec["first"]):
        failures.append("wrong_first_rule")
    if spec.get("no_candidate") and rows:
        failures.append("unexpected_candidate")
    if bool(result["scopeTruncated"]) != spec.get("truncated", False):
        failures.append("incorrect_scope_truncation")
    if leaks:
        failures.append("unpublished_or_superseded_leak")
    return {
        "id": spec["id"], "split": spec["split"], "question": spec["q"],
        "expected": spec["expected"], "returned": got, "direct": sorted(direct),
        "recall": len(matches) / len(gold) if gold else None,
        "reciprocalRank": next((1 / rank for rank, item in enumerate(got, 1) if item in gold), 0) if gold else None,
        "forbiddenVersionCount": len(leaks), "scopeTruncated": result["scopeTruncated"],
        "passed": not failures, "failures": failures,
    }


def evaluate() -> dict:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    engine = create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            seed(db, fixture)
            cases = [measure(db, spec) for spec in fixture["cases"]]
    finally:
        engine.dispose()
    summary = {}
    for split in ("development", "validation", "all"):
        subset = [row for row in cases if split == "all" or row["split"] == split]
        positive = [row for row in subset if row["recall"] is not None]
        summary[split] = {
            "count": len(subset), "passed": sum(row["passed"] for row in subset),
            "recall": round(sum(row["recall"] for row in positive) / len(positive), 4),
            "mrr": round(sum(row["reciprocalRank"] for row in positive) / len(positive), 4),
            "forbiddenVersionCount": sum(row["forbiddenVersionCount"] for row in subset),
        }
    return {"syntheticOnly": True, "modelInvoked": False, "summary": summary, "cases": cases}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate()
    print(json.dumps(report, ensure_ascii=True, indent=2))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if any(not row["passed"] for row in report["cases"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
