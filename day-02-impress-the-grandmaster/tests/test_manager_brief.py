"""Tests for the Shareable Session Summary Report (HTML + Markdown)."""

from __future__ import annotations

from pathlib import Path

from src.manager_brief import build_shareable_report


def test_build_shareable_report_outputs_self_contained_html_and_markdown(tmp_path: Path) -> None:
    status = {
        "session_id": "abc999",
        "data": "/tmp/telco_churn.csv",
        "target": "churn",
        "metric": "roc_auc",
        "greater_is_better": True,
        "baseline_score": 0.8120,
        "ensemble_score": 0.8365,
        "best": {"number": 2, "name": "user_tenure_ratios", "score": 0.8310, "change": "+0.0190"},
        "messages": [
            {
                "text": "Tenure is in months; try monthly_charges / tenure",
                "state": "answered",
                "reply": "Added charge_per_month ratio as user_tenure_ratios.",
            }
        ],
        "experiments": [
            {"number": 1, "name": "baseline", "status": "success", "score": 0.8120, "setup": True, "description": "Plain TabPFN"},
            {"number": 2, "name": "user_tenure_ratios", "status": "success", "score": 0.8310, "new_best": True, "requested_by_user": True, "description": "Charge per month of tenure"},
            {"number": 3, "name": "freq_enc", "status": "success", "score": 0.8080, "description": "Frequency encoding"},
        ],
    }
    results = {
        "session_id": "abc999",
        "metric": "roc_auc",
        "baseline_score": 0.8120,
        "best": status["best"],
        "ensemble_score": 0.8365,
        "ensemble_change": "+0.0245",
        "final_model": {
            "kind": "ensemble",
            "weights": {"002_user_tenure_ratios": 0.7, "001_baseline": 0.3},
        },
        "agent_closing": "Domain ratios drove the main gain; frequency encoding was excluded.",
    }

    html_path, md_path, blurb = build_shareable_report(
        status,
        results,
        output_dir=tmp_path,
        context="Customer retention analysis",
    )

    assert html_path.name == "session-summary-abc999.html"
    assert md_path.name == "session-summary-abc999.md"
    html_txt = html_path.read_text(encoding="utf-8")
    md_txt = md_path.read_text(encoding="utf-8")

    assert "data:image/png;base64," in html_txt
    assert "Copy Markdown" in html_txt
    assert "Print / Save as PDF" in html_txt
    assert "What Helped" in html_txt
    assert "What Didn't Help" in html_txt
    assert "Reuse This Model" in html_txt
    assert "Customer retention analysis" in html_txt
    assert "Manager" not in html_txt

    assert "# Autofit Session Report" in md_txt
    assert "user_tenure_ratios" in md_txt
    assert "0.8365" in blurb
