"""Tests for router ambiguity, pure-pandas lookup safety, TabPFN readiness/leakage guard, and FastAPI routes."""

from __future__ import annotations

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.agent import FilterCond, PandasLookupPlan, execute_pandas_plan
from app.router import apply_ambiguity_gate, route_question
from app.server import app
from app.tabpfn_mcp import check_readiness


def test_readiness_drops_leakage_and_detects_regression():
    df = pd.read_csv("data/india_ev/historical.csv")
    report = check_readiness(df, "real_world_range_km")
    assert report["is_ready"] is True
    assert report["task_type"] == "regression"
    dropped = {d["column"] for d in report["dropped_leakage"]}
    assert "energy_consumption_kWh_per_km" in dropped
    assert "row_id" in report["dropped_ids"]
    assert "energy_consumption_kWh_per_km" not in report["feature_columns"]


def test_readiness_detects_classification():
    df = pd.DataFrame(
        {
            "age": [20, 30, 40, 50, 25, 35, 45, 55, 28, 38, 48, 58],
            "spend": [100, 200, 300, 400, 150, 250, 350, 450, 120, 220, 320, 420],
            "churn": ["No", "No", "Yes", "Yes", "No", "No", "Yes", "Yes", "No", "No", "Yes", "Yes"],
        }
    )
    report = check_readiness(df, "churn")
    assert report["is_ready"] is True
    assert report["task_type"] == "classification"


def test_pandas_lookup_plan_and_safety():
    hist = pd.read_csv("data/india_ev/historical.csv")
    plan = PandasLookupPlan(
        table="historical",
        filters=[
            FilterCond(column="price_lakh_INR", op="<=", value=20),
            FilterCond(column="traffic_condition", op="==", value=2),
        ],
        computed_diff=["ARAI_certified_range_km", "real_world_range_km"],
        group_by=["make", "model"],
        metric_col="range_drop_km",
        agg="mean",
        limit=5,
    )
    res_df, code = execute_pandas_plan(plan, hist)
    assert len(res_df) == 5
    assert "mean_range_drop_km" in res_df.columns
    assert "groupby" in code

    bad_plan = PandasLookupPlan(
        table="historical",
        filters=[FilterCond(column="nonexistent_col", op="==", value=1)],
    )
    with pytest.raises(ValueError):
        execute_pandas_plan(bad_plan, hist)


def test_router_ambiguity_gate_and_override():
    low_conf = {"route": "lookup", "lookup_prob": 0.55, "prediction_prob": 0.45, "is_ambiguous": False}
    gated = apply_ambiguity_gate(low_conf)
    assert gated["route"] == "ambiguous"
    assert len(gated["clarification_options"]) == 2

    forced = route_question("Does AC reduce range?", ["ac_usage"], "India EV", force_route="prediction")
    assert forced["route"] == "prediction"
    assert forced["is_ambiguous"] is False


def test_api_endpoints_and_csv_upload(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("TABPFN_TOKEN", raising=False)
    client = TestClient(app)
    st = client.get("/api/status")
    assert st.status_code == 200
    assert st.json()["is_ev_dataset"] is True

    sh = client.get("/api/showroom")
    assert sh.status_code == 200
    assert len(sh.json()["catalog"]) > 10

    chat = client.post(
        "/api/chat",
        json={"question": "Which EV under 20 lakh has been the worst performer in heavy traffic compared to its brochure range?"},
    )
    assert chat.status_code == 200
    assert chat.json()["routing"]["route"] == "lookup"

    amb = client.post("/api/chat", json={"question": "How much range does AC actually cost an EV in Indian summers?"})
    assert amb.status_code == 200
    assert amb.json()["routing"]["route"] == "ambiguous"
    assert amb.json()["answer"]
    assert amb.json()["lookup"] is not None

    oos = client.post("/api/chat", json={"question": "What will a Tata Nexon EV's resale value be in 3 years?"})
    assert oos.status_code == 200
    assert oos.json()["routing"]["route"] == "cannot_predict"
    assert oos.json().get("prediction") is None
    assert len(oos.json().get("missing_data_needed", [])) > 0
    assert "can't predict" in oos.json()["answer"].lower()

    mcp_info = client.get("/api/mcp-info")
    assert mcp_info.status_code == 200
    assert "tabpfn" in mcp_info.json()["mcp_json"].get("mcpServers", {})

    csv_bytes = b"a,b,target\n" + b"\n".join(f"{i},{i*2},{'yes' if i % 2 == 0 else 'no'}".encode() for i in range(15))
    up = client.post("/api/upload", files={"file": ("demo.csv", csv_bytes, "text/csv")}, data={"target_column": "target"})
    assert up.status_code == 200
    assert up.json()["status"]["is_ev_dataset"] is False

    reset = client.post("/api/reset-dataset")
    assert reset.status_code == 200
    assert reset.json()["status"]["is_ev_dataset"] is True
