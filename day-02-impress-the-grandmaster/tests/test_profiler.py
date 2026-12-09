"""Tests for CSV profiling and ID/leakage heuristics."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.profiler import profile_csv


def test_profile_binary_churn_detects_ids_constants_and_leaks(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "customer_id": [f"CUST-{i:04d}" for i in range(40)],
            "tenure_months": [i % 24 + 1 for i in range(40)],
            "monthly_charges": [50.0 + (i % 10) * 5.0 for i in range(40)],
            "const_flag": ["same"] * 40,
            "churn_reason": ["left" if i % 4 == 0 else None for i in range(40)],
            "churn": [1 if i % 4 == 0 else 0 for i in range(40)],
        }
    )
    csv_path = tmp_path / "telco.csv"
    df.to_csv(csv_path, index=False)

    prof = profile_csv(csv_path, target="churn")
    assert prof.n_rows == 40
    assert prof.n_cols == 6
    assert prof.inferred_task == "binary"
    assert prof.suggested_metric == "roc_auc"
    assert "customer_id" in prof.suspected_id_cols
    assert "const_flag" in prof.constant_cols
    assert "churn_reason" in prof.suspected_leak_cols
    assert "customer_id" in prof.suggested_drops
    assert "const_flag" in prof.suggested_drops
    assert "churn_reason" in prof.suggested_drops
    assert "churn" not in prof.suggested_drops


def test_profile_regression_and_missing_target_hint(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "sqft": [1000 + i * 25 for i in range(30)],
            "rooms": [2 + (i % 4) for i in range(30)],
            "sale_price": [150_000.0 + i * 4_500.0 for i in range(30)],
        }
    )
    csv_path = tmp_path / "housing.csv"
    df.to_csv(csv_path, index=False)

    prof = profile_csv(csv_path, target="sale_price")
    assert prof.inferred_task == "regression"
    assert prof.suggested_metric == "rmse"

    with pytest.raises(ValueError, match="Did you mean: `sale_price`"):
        profile_csv(csv_path, target="sale_pric")
