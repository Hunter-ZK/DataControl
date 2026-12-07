from scripts.evaluate_metadata_retrieval import evaluate


def test_synthetic_metadata_benchmark_has_exact_and_field_recall():
    report = evaluate()
    assert report["syntheticOnly"] and not report["vectorModelConfigured"]
    assert len(report["cases"]) == 20
    rows = {row["id"]: row for row in report["cases"]}
    assert rows["R01"]["smart"]["top5"][0] == "T01"
    assert rows["R04"]["literal"]["recall@5"] == 0
    assert rows["R04"]["smart"]["recall@5"] == 1
    assert report["summary"]["all"]["smart"]["recall@5"] >= report["summary"]["all"]["literal"]["recall@5"]
