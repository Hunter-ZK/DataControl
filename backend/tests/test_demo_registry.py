"""Exercise the synthetic, scoped reference drill on a disposable copy."""
from datetime import date

import pytest
from sqlalchemy import select

from backend.app.api import scoped_references, scoped_registry as api
from backend.app.db.models import User
from backend.app.demo_registry import seed_demo
from backend.tests.test_demo_scenarios import factory, profile  # noqa: F401


def test_registry_drill(factory, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DATACONTROL_DESKTOP_FIXTURE", "1")
    with factory() as db:
        assert seed_demo(db) == {"referenceVersions": 9}
        with pytest.raises(RuntimeError):
            seed_demo(db)
        reader = db.scalar(select(User).where(User.username == "reader"))
        external = db.scalar(select(User).where(User.username == "external"))
        november = date(2026, 11, 22)
        september = date(2026, 9, 22)
        assert not api.directory("definitions", november, external, db)["data"]

        def read(kind, q, day=november):
            row, = api.directory(kind, day, reader, db, q)["data"]
            return api.detail(row["id"], kind, day, reader, db)["data"]

        assert read("codes", "DC-AREA", september)["version"] == 1
        area = read("codes", "DC-AREA")
        assert area["version"] == 2
        parents = {v["value"]: v.get("parentValue") for v in area["spec"]["values"]}
        assert parents[parents["A01-01-001"]] == "A01"
        assert read("standards", "DC-GREEN_BALANCE", september)["bindings"]["different"] > 0
        assert read("standards", "DC-GREEN_BALANCE")["bindings"]["total"] > 0
        assert {r["number"] for r in read("definitions", "FIN-REGION")["reports"]} == {"第1条", "第2条"}

        matched = scoped_references.codes(reader, db, q="CNY", registryPeriod=november)
        assert matched["data"][0]["key"] == "DC-CURRENCY"
        assert matched["data"][0]["valueMatches"] == 1
        assert matched["official"]["data"][0]["code"] == "DC-CURRENCY"
