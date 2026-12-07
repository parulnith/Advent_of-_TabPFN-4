"""Tests for Discord Embed formatters and dark-mode chart rendering."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.charts import render_progress_chart
from src.embeds import (
    build_approval_embed,
    build_compare_embed,
    build_diff_embed,
    build_final_summary_embed,
    build_prediction_alert_embed,
    build_report_ensemble_embed,
    build_report_experiments_embed,
    build_report_failures_embed,
    build_score_embed,
    build_scoreboard_embed,
)


def _sample_status() -> dict:
    return {
        "session_id": "a1b2c3",
        "state": "finished",
        "phase": "done",
        "running": False,
        "paused": False,
        "finished": True,
        "stop_reason": "budget",
        "target": "churn",
        "metric": "roc_auc",
        "greater_is_better": True,
        "experiments_done": 4,
        "max_iterations": 4,
        "baseline_score": 0.8120,
        "best": {"number": 3, "name": "user_tenure_ratios", "score": 0.8315, "change": "+0.0195"},
        "ensemble_score": 0.8362,
        "ensemble_change": "+0.0242",
        "llm_cost_usd": 0.28,
        "last_said": {"text": "Tenure-to-charges ratio delivered a +0.0195 ROC AUC jump."},
        "control": {"paused": False, "approval": False},
        "pending": [],
        "experiments": [
            {"number": 1, "name": "baseline", "status": "success", "score": 0.8120, "new_best": True, "requested_by_user": False, "setup": True},
            {"number": 2, "name": "freq_encoding", "status": "success", "score": 0.8095, "new_best": False, "requested_by_user": False, "setup": False},
            {"number": 3, "name": "user_tenure_ratios", "status": "success", "score": 0.8315, "new_best": True, "requested_by_user": True, "setup": False},
            {"number": 4, "name": "bad_transform", "status": "error", "score": None, "new_best": False, "requested_by_user": False, "setup": False},
        ],
    }


def test_scoreboard_and_final_summary_embeds() -> None:
    st = _sample_status()
    sb = build_scoreboard_embed(st, context="Telco churn", is_mock=True)
    assert "a1b2c3" in (sb.title or "")
    assert "[MOCK]" in (sb.title or "")
    assert "user_tenure_ratios" in sb.fields[3].value

    results = {
        "session_id": "a1b2c3",
        "metric": "roc_auc",
        "baseline_score": 0.8120,
        "best": st["best"],
        "ensemble_score": 0.8362,
        "ensemble_change": "+0.0242",
        "agent_closing": "Domain ratios won; freq_encoding hurt CV.",
    }
    summary = build_final_summary_embed(results, st)
    assert "0.8362" in (summary.description or "")
    breakdown = next(f.value for f in summary.fields if f.name == "Honest Experiment Breakdown")
    assert "Beat baseline: **1**" in breakdown
    assert "Did not improve: **1**" in breakdown
    assert "Failed/errored: **1**" in breakdown
    assert "Steered from Discord: **1**" in breakdown


def test_diff_approval_score_and_compare_embeds() -> None:
    diff_embed = build_diff_embed(
        {"experiment": "003_user_tenure", "changes": {"against": "001_baseline", "diff": "+df['x'] = 1"}}
    )
    assert "```diff" in (diff_embed.description or "")

    app_embed = build_approval_embed(
        {"experiment": "004_ratios", "description": "Add charge ratios", "changes": {"diff": "+x = 2"}},
        "a1b2c3",
    )
    assert "004_ratios" in (app_embed.title or "")

    sc_embed = build_score_embed({"rows": 500, "metric": "roc_auc", "autofit": 0.8351, "tabpfn": 0.8110})
    assert "+0.0241" in sc_embed.fields[0].value

    cmp_embed = build_compare_embed(_sample_status(), _sample_status())
    assert len(cmp_embed.fields) == 2


def test_prediction_alerts_and_chart_generation(tmp_path: Path) -> None:
    pred_csv = tmp_path / "predictions.csv"
    pd.DataFrame(
        {
            "customer_id": [f"C-{i}" for i in range(10)],
            "churn_pred_proba": [0.12, 0.94, 0.45, 0.88, 0.77, 0.21, 0.91, 0.63, 0.81, 0.05],
            "churn_pred": [0, 1, 0, 1, 1, 0, 1, 1, 1, 0],
        }
    ).to_csv(pred_csv, index=False)

    alert_embed = build_prediction_alert_embed(
        {"text": "Wrote 10 predictions."}, pred_csv, target="churn"
    )
    alerts_field = next(f.value for f in alert_embed.fields if "Top-5" in f.name)
    assert "C-1" in alerts_field
    assert "0.9400" in alerts_field

    chart_path = render_progress_chart(
        _sample_status(),
        tmp_path / "progress.png",
        results={
            "final_model": {
                "kind": "ensemble",
                "weights": {"003_user_tenure_ratios": 0.65, "001_baseline": 0.35},
            }
        },
    )
    assert chart_path is not None
    assert chart_path.is_file()
    assert chart_path.stat().st_size > 1_000


def test_in_discord_report_viewer_tabs() -> None:
    st = _sample_status()
    res = {
        "session_id": "a1b2c3",
        "metric": "roc_auc",
        "baseline_score": 0.8120,
        "best": st["best"],
        "ensemble_score": 0.8362,
        "final_model": {
            "kind": "ensemble",
            "weights": {"003_user_tenure_ratios": 0.70, "001_baseline": 0.30},
        },
        "load_model": "model = cloudpickle.load(open('model.pkl', 'rb'))",
    }
    exp_embed = build_report_experiments_embed(res, st)
    assert "user_tenure_ratios" in (exp_embed.description or "")
    assert "bad_transform" in (exp_embed.description or "")

    ens_embed = build_report_ensemble_embed(res, st)
    weights_field = next(f.value for f in ens_embed.fields if "Weights" in f.name)
    assert "70.0%" in weights_field

    fail_embed = build_report_failures_embed(res, st)
    assert "Did Not Beat Baseline (1)" in fail_embed.fields[0].name
    assert "Failed / Errored (1)" in fail_embed.fields[1].name
