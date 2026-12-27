import json
from pathlib import Path

import pytest

from agent3.evaluation.metadata_tasks import evaluate_metadata_tasks

AGENT = Path(__file__).resolve().parents[1]
BENCH = AGENT.parent / "benchmarks" / "v2"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_task_probes_remain_separate_from_manual_or_model_scoring():
    specs = load(BENCH / "agent_task_specs.json")["cases"]
    fixtures = load(AGENT / "evaluation" / "metadata_tasks.json")
    assets = load(BENCH / "metadata_retrieval.json")["assets"]
    sql = load(BENCH / "complex_sql_regression.json")
    report = evaluate_metadata_tasks(specs, fixtures, assets, sql)
    assert len(report["cases"]) == 50
    assert report["dimensions"]["syntheticAssertion"] == {"not_run":10,"passed":0,"failed":0}
    assert not report["modelInvoked"] and not report["productionExecution"]
    assert report["manual"] == {"assessed":0,"pending":50}
    assert not any(row["status"] == "failed" for row in report["cases"])
    fixtures["baseline"]["T-Q02"]["expect"] = ["C09"]
    report = evaluate_metadata_tasks(specs, fixtures, assets, sql)
    assert report["dimensions"]["staticValidation"]["failed"] == 1
    with pytest.raises(ValueError):
        evaluate_metadata_tasks(specs[:-1], fixtures, assets, sql)
