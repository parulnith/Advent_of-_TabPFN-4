"""Tests for direct Kaggle dataset & competition download and preparation."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import httpx
import pandas as pd
import pytest

from src.kaggle_loader import KaggleError, download_and_prepare


def _make_zip_bytes(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def test_kaggle_dataset_downloads_and_splits_holdout(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("KAGGLE_API_TOKEN", "test-bearer")
    df = pd.DataFrame(
        {
            "id": range(50),
            "tenure": [i % 24 for i in range(50)],
            "churn": [i % 2 for i in range(50)],
        }
    )
    payload = _make_zip_bytes({"telco.csv": df.to_csv(index=False)})

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer test-bearer"
        assert request.url.path.endswith("/datasets/download/blastchar/telco-customer-churn")
        return httpx.Response(200, content=payload)

    with httpx.Client(transport=httpx.MockTransport(_handler)) as client:
        bundle = download_and_prepare(
            "https://www.kaggle.com/datasets/blastchar/telco-customer-churn",
            tmp_path / "dl",
            target="churn",
            max_rows=40,
            client=client,
        )

    assert bundle.kind == "dataset"
    assert bundle.source == "blastchar/telco-customer-churn"
    assert bundle.n_rows_original == 50
    assert bundle.n_rows_used == 32  # 80% of 40
    assert bundle.train_csv.is_file()
    assert bundle.holdout_csv is not None and bundle.holdout_csv.is_file()
    assert bundle.test_csv is not None and bundle.test_csv.is_file()
    assert len(pd.read_csv(bundle.holdout_csv)) == 8


def test_kaggle_competition_keeps_train_and_test(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("KAGGLE_API_TOKEN", raising=False)
    monkeypatch.setenv("KAGGLE_USERNAME", "u")
    monkeypatch.setenv("KAGGLE_KEY", "k")

    train_csv = pd.DataFrame({"x": range(20), "y": [i % 2 for i in range(20)]}).to_csv(index=False)
    test_csv = pd.DataFrame({"x": range(5)}).to_csv(index=False)
    payload = _make_zip_bytes({"train.csv": train_csv, "test.csv": test_csv})

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/competitions/data/download-all/bike-sharing-demand")
        return httpx.Response(200, content=payload)

    with httpx.Client(transport=httpx.MockTransport(_handler)) as client:
        bundle = download_and_prepare(
            "bike-sharing-demand", tmp_path / "comp", target="y", client=client
        )

    assert bundle.kind == "competition"
    assert bundle.n_rows_used == 20
    assert bundle.holdout_csv is None
    assert bundle.test_csv is not None and bundle.test_csv.name == "test.csv"


def test_kaggle_403_rules_error_message(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("KAGGLE_API_TOKEN", "tok")

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="Forbidden")

    with httpx.Client(transport=httpx.MockTransport(_handler)) as client:
        with pytest.raises(KaggleError, match="Accept the competition rules"):
            download_and_prepare("playground-series-s6e12", tmp_path / "c", client=client)
