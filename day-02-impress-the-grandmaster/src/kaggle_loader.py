"""Direct Kaggle Competition & Dataset downloader for the Autofit Discord Bot.

Uses `httpx` + stdlib `zipfile` (no extra heavy dependencies). Supports:
  - `KAGGLE_API_TOKEN` (Bearer token)
  - `KAGGLE_USERNAME` + `KAGGLE_KEY` (Basic Auth)
  - `~/.kaggle/kaggle.json`
"""

from __future__ import annotations

import json
import os
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import httpx
import pandas as pd

KAGGLE_API_BASE = "https://www.kaggle.com/api/v1"
_SLUG_RE = re.compile(r"^[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)?$")


class KaggleError(RuntimeError):
    """User-facing error when authenticating or fetching from Kaggle."""


@dataclass
class KaggleBundle:
    """Prepared local files downloaded from a Kaggle dataset or competition."""

    source: str
    kind: str  # "dataset" | "competition"
    train_csv: Path
    holdout_csv: Path | None = None
    test_csv: Path | None = None
    n_rows_original: int = 0
    n_rows_used: int = 0
    all_csvs: list[str] | None = None


def resolve_kaggle_auth() -> tuple[dict[str, str], tuple[str, str] | None]:
    """Resolve Kaggle API headers/auth from env vars or ~/.kaggle/kaggle.json."""
    bearer = os.environ.get("KAGGLE_API_TOKEN", "").strip()
    if bearer:
        return {"Authorization": f"Bearer {bearer}"}, None

    user = os.environ.get("KAGGLE_USERNAME", "").strip()
    key = os.environ.get("KAGGLE_KEY", "").strip()
    if user and key:
        return {}, (user, key)

    cfg_path = Path.home() / ".kaggle" / "kaggle.json"
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            u = str(data.get("username") or "").strip()
            k = str(data.get("key") or "").strip()
            if u and k:
                return {}, (u, k)
        except (OSError, json.JSONDecodeError) as exc:
            raise KaggleError(f"Could not read {cfg_path}: {exc}") from exc

    raise KaggleError(
        "Kaggle credentials not found. Set `KAGGLE_USERNAME` + `KAGGLE_KEY` "
        "(or `KAGGLE_API_TOKEN`) in `.env`, or place `~/.kaggle/kaggle.json`."
    )


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> list[Path]:
    extracted: list[Path] = []
    root = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            target = (dest_dir / Path(member.filename).name).resolve()
            if root not in target.parents:
                continue
            with zf.open(member, "r") as src, open(target, "wb") as dst:
                dst.write(src.read())
            extracted.append(target)
    return extracted


def _pick_csv(csvs: list[Path], preferred: str | None = None) -> Path:
    if not csvs:
        raise KaggleError("No `.csv` files found in the downloaded Kaggle archive.")
    if preferred:
        for p in csvs:
            if p.name.lower() == preferred.lower():
                return p
        avail = ", ".join(p.name for p in csvs)
        raise KaggleError(f"File `{preferred}` not found. Available CSVs: {avail}")
    for p in csvs:
        if p.name.lower() == "train.csv":
            return p
    # Otherwise pick largest CSV
    return max(csvs, key=lambda p: p.stat().st_size)


def download_and_prepare(
    source: str,
    dest_dir: str | Path,
    *,
    target: str | None = None,
    file_name: str | None = None,
    max_rows: int | None = None,
    holdout_frac: float = 0.2,
    client: httpx.Client | None = None,
) -> KaggleBundle:
    """Download a Kaggle dataset (`owner/slug`) or competition (`slug`) and prep CSVs."""
    cleaned = source.strip().strip("/")
    # Accept full Kaggle URLs gracefully
    cleaned = re.sub(r"^https?://(?:www\.)?kaggle\.com/(?:datasets|competitions|c)/", "", cleaned)
    if not _SLUG_RE.match(cleaned):
        raise KaggleError(
            f"Invalid Kaggle source `{source}`. Use `owner/dataset-slug` (dataset) "
            "or `competition-slug` (competition)."
        )

    is_dataset = "/" in cleaned
    kind = "dataset" if is_dataset else "competition"
    url = (
        f"{KAGGLE_API_BASE}/datasets/download/{cleaned}"
        if is_dataset
        else f"{KAGGLE_API_BASE}/competitions/data/download-all/{cleaned}"
    )

    headers, auth = resolve_kaggle_auth()
    out_dir = Path(dest_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    archive_path = out_dir / "kaggle_archive.zip"

    own_client = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=180.0)
    try:
        with http.stream("GET", url, headers=headers, auth=auth) as resp:
            if resp.status_code == 401:
                raise KaggleError("Kaggle authentication failed (HTTP 401). Check your API token/key.")
            if resp.status_code == 403:
                hint = (
                    f"Accept the competition rules at https://www.kaggle.com/c/{cleaned}/rules first."
                    if not is_dataset
                    else "Dataset may be private or restricted."
                )
                raise KaggleError(f"Kaggle denied access (HTTP 403). {hint}")
            if resp.status_code == 404:
                raise KaggleError(f"Kaggle {kind} `{cleaned}` was not found (HTTP 404).")
            if resp.status_code != 200:
                raise KaggleError(f"Kaggle download failed (HTTP {resp.status_code}).")

            with open(archive_path, "wb") as f:
                for chunk in resp.iter_bytes(chunk_size=1 << 16):
                    f.write(chunk)
    except httpx.HTTPError as exc:
        raise KaggleError(f"Network error downloading from Kaggle: {exc}") from exc
    finally:
        if own_client:
            http.close()

    # Kaggle usually returns a zip archive, though single CSV datasets can arrive uncompressed
    if zipfile.is_zipfile(archive_path):
        files = _safe_extract_zip(archive_path, out_dir)
        csvs = sorted(p for p in files if p.suffix.lower() == ".csv")
    else:
        raw_csv = out_dir / f"{cleaned.split('/')[-1]}.csv"
        archive_path.rename(raw_csv)
        csvs = [raw_csv]

    main_csv = _pick_csv(csvs, preferred=file_name)
    df = pd.read_csv(main_csv)
    n_orig = len(df)

    # Optional subsampling (stratified when binary/multiclass target exists)
    if max_rows is not None and max_rows > 0 and len(df) > max_rows:
        if target and target in df.columns and df[target].nunique(dropna=True) <= 20:
            frac = max_rows / len(df)
            parts = [
                g.sample(max(1, int(round(len(g) * frac))), random_state=42)
                for _, g in df.groupby(target, sort=False)
            ]
            df = pd.concat(parts, ignore_index=True)
            if len(df) > max_rows:
                df = df.sample(max_rows, random_state=42).reset_index(drop=True)
        else:
            df = df.sample(max_rows, random_state=42).reset_index(drop=True)

    test_csv = next((p for p in csvs if p.name.lower() == "test.csv"), None)
    holdout_csv: Path | None = None

    if is_dataset and holdout_frac > 0 and len(df) >= 25:
        df_shuffled = df.sample(frac=1.0, random_state=42).reset_index(drop=True)
        n_hold = max(5, int(round(len(df_shuffled) * holdout_frac)))
        train_df = df_shuffled.iloc[:-n_hold].reset_index(drop=True)
        hold_df = df_shuffled.iloc[-n_hold:].reset_index(drop=True)

        train_path = out_dir / "prepared_train.csv"
        holdout_csv = out_dir / "holdout_test.csv"
        train_df.to_csv(train_path, index=False)
        hold_df.to_csv(holdout_csv, index=False)

        if target and target in hold_df.columns:
            unlabeled_path = out_dir / "unlabeled_batch.csv"
            hold_df.drop(columns=[target]).head(50).to_csv(unlabeled_path, index=False)
            test_csv = unlabeled_path
        n_used = len(train_df)
    else:
        train_path = out_dir / "prepared_train.csv"
        df.to_csv(train_path, index=False)
        n_used = len(df)

    return KaggleBundle(
        source=cleaned,
        kind=kind,
        train_csv=train_path,
        holdout_csv=holdout_csv,
        test_csv=test_csv,
        n_rows_original=n_orig,
        n_rows_used=n_used,
        all_csvs=[p.name for p in csvs],
    )
