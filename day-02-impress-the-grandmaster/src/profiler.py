"""Fast CSV profiling and leakage/ID heuristics before launching Autofit."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

_ID_NAME_RE = re.compile(
    r"(^|_)(id|uuid|guid|row_?id|index|customer_?id|user_?id|account_?id|record_?id)$",
    re.IGNORECASE,
)


@dataclass
class DatasetProfile:
    """Compact summary of an uploaded CSV for Discord framing cards."""

    path: str
    filename: str
    n_rows: int
    n_cols: int
    columns: list[str]
    target: str
    inferred_task: str  # "binary" | "multiclass" | "regression"
    suggested_metric: str  # "roc_auc" | "log_loss" | "rmse"
    target_summary: str
    missing_cols: list[tuple[str, float]] = field(default_factory=list)
    suspected_id_cols: list[str] = field(default_factory=list)
    constant_cols: list[str] = field(default_factory=list)
    suspected_leak_cols: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def suggested_drops(self) -> list[str]:
        """Columns recommended to drop before baseline."""
        ordered: list[str] = []
        for col in [*self.suspected_id_cols, *self.constant_cols, *self.suspected_leak_cols]:
            if col not in ordered and col != self.target:
                ordered.append(col)
        return ordered


def _infer_task_and_metric(series: pd.Series) -> tuple[str, str, str]:
    """Infer task type, default metric, and human-readable target summary."""
    non_null = series.dropna()
    n_unique = int(non_null.nunique())
    if n_unique < 2:
        raise ValueError(
            f"Target column {series.name!r} has fewer than 2 unique values ({n_unique})."
        )

    is_numeric = pd.api.types.is_numeric_dtype(non_null) and not pd.api.types.is_bool_dtype(
        non_null
    )
    if n_unique == 2:
        counts = non_null.value_counts(normalize=True)
        parts = [f"`{val}`: {pct:.1%}" for val, pct in counts.items()]
        return "binary", "roc_auc", " · ".join(parts)

    if not is_numeric or (n_unique <= 20 and pd.api.types.is_integer_dtype(non_null)):
        top = non_null.value_counts(normalize=True).head(4)
        parts = [f"`{val}`: {pct:.1%}" for val, pct in top.items()]
        extra = f" (+{n_unique - 4} more)" if n_unique > 4 else ""
        return "multiclass", "log_loss", f"{n_unique} classes (" + ", ".join(parts) + f"{extra})"

    mean_v = float(non_null.mean())
    std_v = float(non_null.std())
    min_v = float(non_null.min())
    max_v = float(non_null.max())
    return (
        "regression",
        "rmse",
        f"mean={mean_v:,.3g}, std={std_v:,.3g}, range=[{min_v:,.3g}, {max_v:,.3g}]",
    )


def profile_csv(csv_path: str | Path, target: str) -> DatasetProfile:
    """Load and profile a CSV for Autofit framing, validating the target column."""
    path = Path(csv_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"CSV file not found: {path}")

    df = pd.read_csv(path)
    if df.empty:
        raise ValueError(f"CSV {path.name!r} has 0 rows.")

    columns = [str(c) for c in df.columns]
    df.columns = columns

    if target not in columns:
        close = difflib.get_close_matches(target, columns, n=3, cutoff=0.4)
        hint = f" Did you mean: {', '.join(f'`{c}`' for c in close)}?" if close else ""
        preview = ", ".join(f"`{c}`" for c in columns[:12])
        more = f" (+{len(columns) - 12} more)" if len(columns) > 12 else ""
        raise ValueError(
            f"Target column `{target}` not found in `{path.name}`.{hint}\n"
            f"Available columns: {preview}{more}"
        )

    n_rows, n_cols = int(df.shape[0]), int(df.shape[1])
    y = df[target]
    inferred_task, suggested_metric, target_summary = _infer_task_and_metric(y)

    warnings: list[str] = []
    if y.isna().any():
        miss_y = int(y.isna().sum())
        warnings.append(f"Target `{target}` has {miss_y:,} missing values.")
    if n_rows < 50:
        warnings.append(f"Very small dataset ({n_rows} rows) — CV scores may be noisy.")

    missing_cols: list[tuple[str, float]] = []
    suspected_id_cols: list[str] = []
    constant_cols: list[str] = []
    suspected_leak_cols: list[str] = []

    target_lower = target.lower()
    y_numeric = pd.to_numeric(y, errors="coerce") if pd.api.types.is_numeric_dtype(y) else None

    for col in columns:
        if col == target:
            continue
        s = df[col]
        miss_pct = float(s.isna().mean())
        if miss_pct > 0:
            missing_cols.append((col, miss_pct))

        nunique = int(s.nunique(dropna=True))
        nunique_with_na = int(s.nunique(dropna=False))
        if nunique_with_na <= 1:
            constant_cols.append(col)
            continue

        # ID heuristic: explicit ID-style name with high uniqueness, or 100% unique string/int
        is_int_or_str = pd.api.types.is_integer_dtype(s) or pd.api.types.is_string_dtype(s) or s.dtype == object
        if (_ID_NAME_RE.search(col) and nunique / max(n_rows, 1) >= 0.9) or (
            is_int_or_str and n_rows >= 20 and nunique == n_rows and not pd.api.types.is_float_dtype(s)
        ):
            suspected_id_cols.append(col)
            continue

        # Potential leakage heuristic: name contains target, near-perfect linear correlation,
        # or missingness indicator nearly 1:1 with target
        col_lower = col.lower()
        if len(target_lower) >= 4 and target_lower in col_lower:
            suspected_leak_cols.append(col)
        elif y_numeric is not None:
            if pd.api.types.is_numeric_dtype(s):
                corr = s.corr(y_numeric)
                if pd.notna(corr) and abs(float(corr)) >= 0.98:
                    suspected_leak_cols.append(col)
            elif miss_pct > 0:
                miss_corr = s.notna().astype(int).corr(y_numeric)
                if pd.notna(miss_corr) and abs(float(miss_corr)) >= 0.95:
                    suspected_leak_cols.append(col)

    missing_cols.sort(key=lambda item: item[1], reverse=True)
    if suspected_leak_cols:
        warnings.append(
            "Possible leakage column(s) detected: "
            + ", ".join(f"`{c}`" for c in suspected_leak_cols)
        )

    return DatasetProfile(
        path=str(path),
        filename=path.name,
        n_rows=n_rows,
        n_cols=n_cols,
        columns=columns,
        target=target,
        inferred_task=inferred_task,
        suggested_metric=suggested_metric,
        target_summary=target_summary,
        missing_cols=missing_cols[:5],
        suspected_id_cols=suspected_id_cols,
        constant_cols=constant_cols,
        suspected_leak_cols=suspected_leak_cols,
        warnings=warnings,
    )
