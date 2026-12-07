"""Tests for ThreadSessionStore persistence and MockAutofitBackend lifecycle."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.autofit_bridge import (
    MockAutofitBackend,
    ThreadSessionRecord,
    ThreadSessionStore,
)


def test_thread_session_store_roundtrip(tmp_path: Path) -> None:
    store_path = tmp_path / "threads.json"
    store = ThreadSessionStore(store_path)
    rec = ThreadSessionRecord(
        thread_id=123456,
        channel_id=999,
        session_id="abc123",
        data_path="/tmp/train.csv",
        target="churn",
        metric="roc_auc",
    )
    store.put(rec)

    reloaded = ThreadSessionStore(store_path)
    got = reloaded.get(123456)
    assert got is not None
    assert got.session_id == "abc123"
    assert got.target == "churn"
    assert len(reloaded.active_records()) == 1

    got.notified_finished = True
    reloaded.put(got)
    assert len(reloaded.active_records()) == 0


@pytest.mark.asyncio
async def test_mock_backend_full_lifecycle_steer_review_and_predict(tmp_path: Path) -> None:
    train_csv = tmp_path / "train.csv"
    test_csv = tmp_path / "test.csv"
    df = pd.DataFrame(
        {
            "customer_id": [f"C{i}" for i in range(30)],
            "tenure": [i + 1 for i in range(30)],
            "monthly_charges": [40.0 + i * 2.0 for i in range(30)],
            "churn": [i % 2 for i in range(30)],
        }
    )
    df.to_csv(train_csv, index=False)
    df.drop(columns=["churn"]).head(8).to_csv(test_csv, index=False)

    backend = MockAutofitBackend(tmp_path / "mock", step_interval_s=0.0)
    started = await backend.start(
        train_csv,
        target="churn",
        context="Telco churn, tenure is in months",
        approval=True,
        config={"metric": "roc_auc", "max_iterations": 3},
        report_dir=tmp_path / "reports",
    )
    sid = started["session_id"]

    # Send a live steer from Discord
    steer_res = await backend.steer(sid, "Try monthly_charges / tenure")
    assert steer_res["delivered"] == "steer"

    # First poll with Review Mode ON should pause at pending approval
    st1 = await backend.status(sid, all_experiments=True)
    assert len(st1["pending"]) == 1
    pending_exp = st1["pending"][0]["experiment"]

    # Approve via Discord button
    await backend.decide(sid, "approve", experiment=pending_exp)
    st2 = await backend.status(sid, all_experiments=True)
    assert st2["experiments_done"] == 2
    assert any(e["requested_by_user"] for e in st2["experiments"])
    assert any(m.get("reply") for m in st2["messages"])

    # Turn off review mode and advance to completion
    await backend.approval(sid, False)
    st3 = await backend.status(sid, all_experiments=True)
    assert st3["finished"] is True
    assert st3["ensemble_score"] is not None
    assert st3["report"] is not None and Path(st3["report"]).is_file()

    # Predict and score on new data
    pred = await backend.predict(sid, test_csv)
    assert pred["rows"] == 8
    assert Path(pred["predictions"]).is_file()

    scored = await backend.score(sid, train_csv)
    assert scored["autofit"] > scored["tabpfn"]
