import pytest

from agent3.metadata.models import ColumnMetadata, TableMetadata
from agent3.services.development import generate_ddl, generate_etl, generate_dq_checks, check_naming


def test_ddl_requires_valid_decimal_and_declared_grain():
    result = generate_ddl("dw.proposed", [{"name": "customer_id", "type": "STRING"},
        {"name": "balance", "type": "DECIMAL(20,2)"}], partition_key="dt",
        grain_keys=["dt", "customer_id"])
    assert result["grainStatus"] == "declared_not_verified"
    assert not result["execution_allowed"]
    with pytest.raises(ValueError):
        generate_ddl("dw.proposed", [{"name": "balance", "type": "DECIMAL(5,6)"}])
    with pytest.raises(ValueError):
        generate_ddl("dw.proposed", [{"name": "balance", "type": "BIGINT"}], grain_keys=["id"])
    assert check_naming("loan_amt")["status"] == "review_required"


def test_etl_aligns_existing_target_and_keeps_period_contract():
    src = TableMetadata("dw.src", columns=(ColumnMetadata("id", "STRING"), ColumnMetadata("amt", "BIGINT"),
                                           ColumnMetadata("dt", "STRING")), partition_fields=("dt",))
    dst = TableMetadata("dw.dst", columns=(ColumnMetadata("customer_id", "STRING"),
                                           ColumnMetadata("balance", "DECIMAL(20,2)")), partition_fields=("pt",))
    mappings = [{"source": "amt", "target": "balance"}, {"source": "id", "target": "customer_id"}]
    result = generate_etl(src.full_name, dst.full_name, mappings, src.column_names, source_partition="dt",
                          target_partition="pt", source_metadata=src, target_metadata=dst)
    assert [x["target"] for x in result["mappings"]] == ["customer_id", "balance"]
    assert result["mappings"][1]["typeStatus"] == "review_required"
    assert "PARTITION (pt='${dt}')" in result["sql"]
    assert "WHERE src.dt = '${dt}'" in result["sourceProjectionSql"]
    assert not result["execution_allowed"]
    with pytest.raises(ValueError):
        generate_etl(src.full_name, dst.full_name, mappings[:1], src.column_names, source_partition="dt",
                     target_partition="pt", target_metadata=dst)
    with pytest.raises(ValueError):
        generate_etl(src.full_name, dst.full_name, mappings, src.column_names, target_partition="pt",
                     target_metadata=dst)


def test_period_scoped_dq_and_self_overwrite_rejected():
    result = generate_dq_checks("dw.src", {"id", "dt"}, required_columns=["id"],
                                unique_keys=["id"], period_field="dt")
    assert all("dt = '${dt}'" in x["sql"] for x in result["checks"])
    assert not result["execution_allowed"]
    with pytest.raises(ValueError):
        generate_etl("dw.src", "dw.src", [{"source":"id", "target":"id"}], {"id"})
