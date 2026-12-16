"""Download the India EV real-world range dataset from Hugging Face and build clean CSV splits."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from huggingface_hub import HfApi, hf_hub_download
from sklearn.model_selection import train_test_split

DATA_DIR = Path(__file__).resolve().parent / "data" / "india_ev"
REPOS = [
    "SohamThakkar-07/india-ev-range-dataset",
    "25mca001/india-ev-range-dataset",
]


def download_raw_ev_dataframe() -> pd.DataFrame:
    api = HfApi()
    last_err: Exception | None = None
    for repo in REPOS:
        try:
            files = api.list_repo_files(repo_id=repo, repo_type="dataset")
            data_files = [f for f in files if f.endswith((".csv", ".parquet"))]
            if not data_files:
                continue
            target_file = next((f for f in data_files if f.endswith(".csv")), data_files[0])
            local_path = hf_hub_download(repo_id=repo, filename=target_file, repo_type="dataset")
            df = pd.read_csv(local_path) if local_path.endswith(".csv") else pd.read_parquet(local_path)
            print(f"Downloaded {len(df)} rows from {repo} ({target_file})")
            return df
        except Exception as exc:  # noqa: BLE001
            last_err = exc
    raise RuntimeError(f"Could not download India EV dataset from Hugging Face: {last_err}")


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    df = download_raw_ev_dataframe()

    # Clean whitespace in string columns
    for col in df.select_dtypes(include=["object", "string"]).columns:
        df[col] = df[col].astype(str).str.strip()

    target_col = "real_world_range_km"
    if target_col not in df.columns:
        raise RuntimeError(f"Expected '{target_col}' in columns: {list(df.columns)}")

    df = df.dropna(subset=[target_col]).reset_index(drop=True)
    df.insert(0, "row_id", [f"EV-{i + 1:04d}" for i in range(len(df))])

    # Split into history (fit), test (evaluation), and current (unlabeled rows for live scoring)
    history_pool, test_pool = train_test_split(df, test_size=0.20, random_state=42)
    history = history_pool.sample(n=min(2000, len(history_pool)), random_state=42).reset_index(drop=True)
    test = test_pool.sample(n=min(200, len(test_pool)), random_state=42).reset_index(drop=True)

    # Current = 24 diverse EVs from test with target and post-trip leakage stripped
    current = test.drop_duplicates(subset=["make", "model", "variant"]).head(24)
    if len(current) < 24:
        extra = test[~test["row_id"].isin(current["row_id"])].head(24 - len(current))
        current = pd.concat([current, extra], ignore_index=True)

    leak_cols = [c for c in [target_col, "energy_consumption_kWh_per_km"] if c in current.columns]
    current_unlabeled = current.drop(columns=leak_cols).reset_index(drop=True)

    # Showroom catalog = unique Indian EV models/variants with spec summary
    spec_cols = [
        c
        for c in [
            "make",
            "model",
            "variant",
            "battery_capacity_kWh_new",
            "battery_capacity_kWh",
            "motor_power_kW",
            "ARAI_certified_range_km",
            "price_lakh_INR",
        ]
        if c in df.columns
    ]
    catalog = (
        df.groupby(["make", "model", "variant"], as_index=False)
        .agg(
            **{
                col: (col, "median")
                for col in spec_cols
                if col not in ("make", "model", "variant")
            },
            typical_real_range_km=(target_col, "median"),
            sample_trips=(target_col, "count"),
        )
        .round(1)
        .sort_values(["price_lakh_INR", "make", "model"])
        .reset_index(drop=True)
    )

    history.to_csv(DATA_DIR / "historical.csv", index=False)
    test.to_csv(DATA_DIR / "test.csv", index=False)
    current_unlabeled.to_csv(DATA_DIR / "current.csv", index=False)
    catalog.to_csv(DATA_DIR / "showroom_catalog.csv", index=False)

    print("Saved splits to data/india_ev/:")
    print(f"  historical.csv       : {history.shape}")
    print(f"  test.csv             : {test.shape}")
    print(f"  current.csv          : {current_unlabeled.shape}")
    print(f"  showroom_catalog.csv : {catalog.shape}")
    print("Columns:", list(df.columns))


if __name__ == "__main__":
    main()
