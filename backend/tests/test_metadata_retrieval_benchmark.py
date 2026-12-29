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


def test_challenge_preserves_baseline_and_counts_close_negatives():
    report = evaluate(challenge=True)
    assert report["assetCount"] == 76 and report["suite"] == "challenge"
    assert len({r["id"] for r in report["cases"]}) == len(report["cases"]) == 32
    assert report["summary"]["all"]["positiveCases"] == 28
    assert report["byKind"]["near_negative"]["negativeCases"] == 4
    assert report["byKind"]["near_negative"]["smart"]["recall@5"] is None
    assert report["byKind"]["qualified"]["smart"]["hit@1"] == 1
    assert report["byKind"]["multiple"]["positiveCases"] == 4
    baseline = evaluate()
    assert report["fixtureSha256"] != baseline["fixtureSha256"]
    assert "dictionaryExperiment" not in baseline
    experiment = report["dictionaryExperiment"]
    assert experiment["summary"]["positiveCases"] == 6
    assert experiment["summary"]["negativeCases"] == 2
    cases = {r["question"]: r for r in experiment["cases"]}
    assert cases["CNY999"]["mappedQuestion"] == "CNY999"
    assert cases["CNY"]["withSyntheticDictionary"]["top5"][0] == "K02"


def test_multi_target_recall_and_hit_are_distinct():
    from scripts.evaluate_metadata_retrieval import measure

    result = measure([{"asset_id": "a"}, {"asset_id": "b"}], ["b", "c"])
    assert result["recall@5"] == .5 and result["mrr@5"] == .5
    assert result["hit@1"] == 0
