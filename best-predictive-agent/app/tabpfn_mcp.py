"""TabPFN readiness checks, official Prior Labs MCP integration, and cached predictions."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shlex
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx
import httpx2
import numpy as np
import pandas as pd
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, r2_score, roc_auc_score
import tabpfn_client

MCP_URL = os.environ.get("TABPFN_MCP_URL", "https://api.priorlabs.ai/mcp/server")

# Simple in-memory caches so repeated single, batch, and what-if predictions stay fast.
_MODEL_CACHE: dict[tuple, Any] = {}
_MCP_FIT_CACHE: dict[tuple, dict[str, Any]] = {}
_MCP_TOOLS_CACHE: list[dict[str, str]] | None = None

LEAKAGE_PATTERNS = (
    "energy_consumption",
    "outcome_",
    "actual_",
    "post_",
    "leak",
)


def clear_caches() -> None:
    _MODEL_CACHE.clear()
    _MCP_FIT_CACHE.clear()


def _dataset_hash(df: pd.DataFrame) -> str:
    sample = f"{df.shape}|{list(df.columns)}|{df.head(5).to_json()}"
    return hashlib.sha1(sample.encode()).hexdigest()[:12]


def check_readiness(df: pd.DataFrame, target_col: str) -> dict[str, Any]:
    """Check TabPFN row/column limits, detect task type, and flag target-leakage columns."""
    if target_col not in df.columns:
        return {
            "is_ready": False,
            "error": f"Target column '{target_col}' not found in dataset.",
            "checks": [{"label": "Target column exists", "status": "fail", "detail": target_col}],
        }

    clean = df.dropna(subset=[target_col]).copy()
    n_rows, n_cols = clean.shape
    y = clean[target_col]
    n_unique = int(y.nunique(dropna=True))

    if pd.api.types.is_numeric_dtype(y) and n_unique > 15:
        task_type = "regression"
    else:
        task_type = "classification"

    # Identify ID columns and post-outcome leakage columns
    dropped_leakage: list[dict[str, str]] = []
    dropped_ids: list[str] = []
    feature_cols: list[str] = []

    for col in clean.columns:
        if col == target_col:
            continue
        low = col.lower()
        if low in ("row_id", "id", "index") or (low.endswith("_id") and clean[col].nunique() > 0.9 * len(clean)):
            dropped_ids.append(col)
            continue
        if any(pat in low for pat in LEAKAGE_PATTERNS):
            dropped_leakage.append({"column": col, "reason": "Post-trip / post-outcome column"})
            continue
        if task_type == "regression" and pd.api.types.is_numeric_dtype(clean[col]):
            corr = clean[col].corr(y)
            if pd.notna(corr) and abs(float(corr)) > 0.985:
                dropped_leakage.append({"column": col, "reason": f"Near-exact target match (|r|={abs(corr):.2f})"})
                continue
        feature_cols.append(col)

    warnings: list[str] = []
    used_rows = n_rows
    if n_rows > 2500:
        used_rows = 2500
        warnings.append(f"Subsampled from {n_rows:,} to 2,500 rows for fast interactive TabPFN calls.")

    if len(feature_cols) > 500:
        warnings.append(f"Dataset has {len(feature_cols)} features (recommended <= 500).")

    if task_type == "classification" and n_unique > 10:
        warnings.append(f"Target has {n_unique} classes; TabPFN works best up to 10 classes.")

    missing_pct = round(float(clean[feature_cols].isna().mean().mean() * 100), 1) if feature_cols else 0.0

    checks = [
        {
            "label": "Row budget",
            "status": "warn" if n_rows > 2500 else "pass",
            "detail": f"{used_rows:,} rows used (from {n_rows:,})",
        },
        {
            "label": "Feature count",
            "status": "pass" if len(feature_cols) <= 500 else "warn",
            "detail": f"{len(feature_cols)} clean features",
        },
        {
            "label": "Task type",
            "status": "pass",
            "detail": f"{task_type} ({n_unique} unique target values)",
        },
        {
            "label": "Leakage guard",
            "status": "warn" if dropped_leakage else "pass",
            "detail": (
                f"Dropped {', '.join(d['column'] for d in dropped_leakage)}"
                if dropped_leakage
                else "No leaky columns found"
            ),
        },
    ]

    return {
        "is_ready": len(feature_cols) > 0 and n_rows >= 10,
        "n_rows": n_rows,
        "used_rows": used_rows,
        "n_cols": len(feature_cols),
        "task_type": task_type,
        "target_column": target_col,
        "feature_columns": feature_cols,
        "dropped_ids": dropped_ids,
        "dropped_leakage": dropped_leakage,
        "missing_pct": missing_pct,
        "warnings": warnings,
        "checks": checks,
    }


def _mcp_headers(token: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token else {}


async def _async_list_mcp_tools(token: str | None = None) -> list[dict[str, str]]:
    url = os.environ.get("TABPFN_MCP_URL", MCP_URL)
    async with httpx2.AsyncClient(headers=_mcp_headers(token), timeout=15.0) as client:
        async with streamable_http_client(url, http_client=client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools_resp = await session.list_tools()
                return [
                    {"name": t.name, "description": (t.description or "").strip()[:180]}
                    for t in tools_resp.tools
                ]


def list_official_mcp_tools(token: str | None = None, force: bool = False) -> dict[str, Any]:
    """Connect to Prior Labs' official TabPFN MCP server and list its tools."""
    global _MCP_TOOLS_CACHE
    tok = token or os.environ.get("TABPFN_TOKEN", "").strip()
    if _MCP_TOOLS_CACHE is not None and not force:
        return {"connected": True, "url": MCP_URL, "tools": _MCP_TOOLS_CACHE}
    try:
        tools = asyncio.run(_async_list_mcp_tools(tok or None))
        _MCP_TOOLS_CACHE = tools
        return {"connected": True, "url": MCP_URL, "tools": tools}
    except Exception as exc:  # noqa: BLE001
        return {
            "connected": False,
            "url": MCP_URL,
            "tools": _MCP_TOOLS_CACHE or [],
            "note": f"MCP server needs login/OAuth or valid token ({type(exc).__name__}).",
        }


def _extract_mcp_json(result: Any) -> dict[str, Any]:
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text:
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return {"raw": text}
    return {}


def _parse_upload_command(cmd: str) -> tuple[str, dict[str, str]]:
    """Extract signed URL and signed headers (excluding Host) from Prior Labs' curl upload_command."""
    tokens = shlex.split(cmd)
    headers: dict[str, str] = {}
    upload_url = ""
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "-H" and i + 1 < len(tokens):
            k, _, v = tokens[i + 1].partition(":")
            if k.strip().lower() != "host":
                headers[k.strip()] = v.strip()
            i += 2
            continue
        if tok.startswith("https://") or tok.startswith("http://"):
            upload_url = tok
        i += 1
    if not upload_url:
        raise ValueError(f"Could not find signed URL in upload_command: {cmd[:120]}")
    return upload_url, headers


async def _upload_via_signed_items(uploads: list[dict[str, Any]], files_by_name: dict[str, bytes]) -> None:
    async with httpx.AsyncClient(timeout=45.0) as put_client:
        for item in uploads:
            fname = item.get("file", "")
            if fname not in files_by_name:
                continue
            u_url, u_headers = _parse_upload_command(item["upload_command"])
            resp = await put_client.put(u_url, headers=u_headers, content=files_by_name[fname])
            resp.raise_for_status()


async def _async_mcp_fit_predict(
    token: str,
    cache_key: tuple,
    X_train: pd.DataFrame,
    y_train: pd.Series,
    X_query: pd.DataFrame,
    task: str,
) -> dict[str, Any]:
    """Run Prior Labs official MCP chain: upload -> fit -> status -> predict."""
    url = os.environ.get("TABPFN_MCP_URL", MCP_URL)
    t0 = time.perf_counter()
    tools_called: list[str] = []

    async with httpx2.AsyncClient(headers=_mcp_headers(token), timeout=60.0) as mcp_http:
        async with streamable_http_client(url, http_client=mcp_http) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                with tempfile.TemporaryDirectory() as tmp:
                    tmp_dir = Path(tmp)
                    x_tr_p = tmp_dir / "x_train.csv"
                    y_tr_p = tmp_dir / "y_train.csv"
                    x_te_p = tmp_dir / "x_test.csv"
                    X_train.to_csv(x_tr_p, index=False)
                    y_train.to_frame().to_csv(y_tr_p, index=False)
                    X_query.to_csv(x_te_p, index=False)

                    cached = _MCP_FIT_CACHE.get(cache_key)
                    if cached:
                        fitted_id = cached["fitted_train_set_id"]
                        fit_cached = True
                    else:
                        fit_cached = False
                        tools_called.append("prepare_train_set_upload")
                        prep_tr = _extract_mcp_json(
                            await session.call_tool("prepare_train_set_upload", {"description": "VoltYatra fit"})
                        )
                        train_upload_id = prep_tr.get("train_set_upload_id")
                        await _upload_via_signed_items(
                            prep_tr.get("uploads") or [],
                            {"x_train.csv": x_tr_p.read_bytes(), "y_train.csv": y_tr_p.read_bytes()},
                        )

                        tools_called.append("fit")
                        fit_res = _extract_mcp_json(
                            await session.call_tool(
                                "fit",
                                {"train_set_upload_id": train_upload_id, "task": task},
                            )
                        )
                        fitted_id = fit_res.get("fitted_train_set_id")

                        for _ in range(25):
                            tools_called.append("get_fit_status")
                            st = _extract_mcp_json(
                                await session.call_tool("get_fit_status", {"fitted_train_set_id": fitted_id})
                            )
                            status_val = str(st.get("status", "")).lower()
                            if status_val in ("completed", "succeeded", "ready", "done"):
                                break
                            if status_val in ("failed", "error"):
                                raise RuntimeError(f"TabPFN MCP fit failed: {st}")
                            await asyncio.sleep(float(st.get("retry_in_secs", 1.0)))

                        _MCP_FIT_CACHE[cache_key] = {"fitted_train_set_id": fitted_id}

                    tools_called.append("prepare_test_set_upload")
                    prep_te = _extract_mcp_json(
                        await session.call_tool("prepare_test_set_upload", {"fitted_train_set_id": fitted_id})
                    )
                    test_upload_id = prep_te.get("test_set_upload_id")
                    te_uploads = prep_te.get("uploads") or (
                        [{"file": "x_test.csv", "upload_command": prep_te["upload_command"]}]
                        if prep_te.get("upload_command")
                        else []
                    )
                    await _upload_via_signed_items(te_uploads, {"x_test.csv": x_te_p.read_bytes()})

                    tools_called.append("predict")
                    pred_res = _extract_mcp_json(
                        await session.call_tool(
                            "predict",
                            {
                                "test_set_upload_id": test_upload_id,
                                "fitted_train_set_id": fitted_id,
                                "task": task,
                            },
                        )
                    )
                    if not pred_res.get("prediction_uri") and pred_res.get("fitted_test_set_id"):
                        ft_id = pred_res["fitted_test_set_id"]
                        for _ in range(25):
                            tools_called.append("get_predict_result")
                            pr = _extract_mcp_json(
                                await session.call_tool("get_predict_result", {"fitted_test_set_id": ft_id})
                            )
                            if pr.get("prediction_uri") or str(pr.get("status", "")).lower() in ("completed", "succeeded", "ready"):
                                pred_res = pr
                                break
                            if str(pr.get("status", "")).lower() in ("failed", "error"):
                                raise RuntimeError(f"TabPFN MCP predict failed: {pr}")
                            await asyncio.sleep(float(pr.get("retry_in_secs", 1.0)))

                    preds = None
                    if pred_res.get("prediction_uri"):
                        async with httpx.AsyncClient(timeout=45.0) as dl_client:
                            r = await dl_client.get(pred_res["prediction_uri"])
                            r.raise_for_status()
                            preds = r.json()

                    return {
                        "used_official_mcp": True,
                        "server": url,
                        "tools_called": list(dict.fromkeys(tools_called)),
                        "fit_cached": fit_cached,
                        "fitted_train_set_id": fitted_id,
                        "mcp_predictions": preds,
                        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                    }


def _prepare_train_xy(df: pd.DataFrame, readiness: dict[str, Any]) -> tuple[pd.DataFrame, pd.Series]:
    cols = readiness["feature_columns"]
    target = readiness["target_column"]
    clean = df.dropna(subset=[target]).copy()
    if len(clean) > 2500:
        clean = clean.sample(n=2500, random_state=42)
    return clean[cols].copy(), clean[target].copy()


def _get_or_fit_tabpfn(train_df: pd.DataFrame, readiness: dict[str, Any], token: str) -> tuple[Any, bool, tuple]:
    tabpfn_client.set_access_token(token)
    key = (
        _dataset_hash(train_df),
        readiness["target_column"],
        readiness["task_type"],
        tuple(readiness["feature_columns"]),
    )
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key], True, key

    X_train, y_train = _prepare_train_xy(train_df, readiness)
    if readiness["task_type"] == "regression":
        model = tabpfn_client.TabPFNRegressor()
    else:
        model = tabpfn_client.TabPFNClassifier()
    model.fit(X_train, y_train)
    _MODEL_CACHE[key] = model
    return model, False, key


def _compute_feature_drivers(
    model: Any,
    X_train: pd.DataFrame,
    query_row: pd.DataFrame,
    task_type: str,
    baseline_val: float,
    top_n: int = 5,
) -> list[dict[str, Any]]:
    """Fast local driver attribution: swap each candidate feature with training median/mode."""
    candidates = [
        c
        for c in [
            "ambient_temperature_C",
            "ac_usage",
            "terrain_type",
            "traffic_condition",
            "driving_style",
            "battery_age_years",
            "avg_driving_speed_kmh",
            "passengers",
            "battery_capacity_kWh",
            "ARAI_certified_range_km",
        ]
        if c in query_row.columns
    ]
    if not candidates:
        candidates = list(query_row.columns[:8])

    perturbed_rows = []
    tested_cols = []
    for col in candidates:
        series = X_train[col].dropna()
        if series.empty:
            continue
        neutral = float(series.median()) if pd.api.types.is_numeric_dtype(series) else series.mode().iloc[0]
        cur_val = query_row[col].iloc[0]
        if pd.notna(cur_val) and str(cur_val) == str(neutral):
            continue
        row = query_row.iloc[0].copy()
        row[col] = neutral
        perturbed_rows.append(row)
        tested_cols.append((col, cur_val, neutral))

    if not perturbed_rows:
        return []

    batch = pd.DataFrame(perturbed_rows, columns=query_row.columns)
    if task_type == "regression":
        alt_vals = np.asarray(model.predict(batch, output_type="mean"), dtype=float)
    else:
        probs = np.asarray(model.predict_proba(batch), dtype=float)
        alt_vals = probs[:, -1] if probs.ndim == 2 else probs

    drivers = []
    for (col, cur_val, neutral), alt_val in zip(tested_cols, alt_vals):
        # Impact = predicted(current) - predicted(neutral baseline)
        impact = float(baseline_val - float(alt_val))
        drivers.append(
            {
                "feature": col,
                "current_value": cur_val.item() if hasattr(cur_val, "item") else cur_val,
                "baseline_value": round(neutral, 2) if isinstance(neutral, float) else neutral,
                "impact": round(impact, 2 if task_type == "regression" else 4),
            }
        )

    drivers.sort(key=lambda d: abs(d["impact"]), reverse=True)
    return drivers[:top_n]


def predict_with_tabpfn(
    train_df: pd.DataFrame,
    query_df: pd.DataFrame,
    target_col: str,
    include_drivers: bool = True,
) -> dict[str, Any]:
    """Run Readiness Gate + official TabPFN MCP trace + cached TabPFN prediction."""
    readiness = check_readiness(train_df, target_col)
    if not readiness["is_ready"]:
        return {"error": readiness.get("error", "Dataset is not ready for TabPFN."), "readiness": readiness}

    token = os.environ.get("TABPFN_TOKEN", "").strip()
    if not token:
        return {
            "needs_token": True,
            "readiness": readiness,
            "message": "Add your Prior Labs TABPFN_TOKEN in Keys to run live TabPFN predictions.",
        }

    t0 = time.perf_counter()
    feature_cols = readiness["feature_columns"]
    X_query = query_df.reindex(columns=feature_cols).copy()
    X_train, y_train = _prepare_train_xy(train_df, readiness)
    cache_key = (_dataset_hash(train_df), target_col, readiness["task_type"], tuple(feature_cols))

    # 1) Try calling Prior Labs' official TabPFN MCP server directly
    mcp_trace: dict[str, Any] = {
        "used_official_mcp": False,
        "server": os.environ.get("TABPFN_MCP_URL", MCP_URL),
        "tools_called": [],
        "fit_cached": False,
    }
    try:
        mcp_trace = asyncio.run(
            _async_mcp_fit_predict(token, cache_key, X_train, y_train, X_query, readiness["task_type"])
        )
    except Exception as exc:  # noqa: BLE001
        mcp_trace["note"] = f"Official MCP endpoint fallback ({type(exc).__name__}); ran cached tabpfn-client API."

    # 2) Run cached tabpfn-client for full quantiles (p10/p50/p90) + feature drivers
    model, fit_cached, _ = _get_or_fit_tabpfn(train_df, readiness, token)
    task_type = readiness["task_type"]

    if task_type == "regression":
        q_list = model.predict(X_query, output_type="quantiles", quantiles=[0.1, 0.5, 0.9])
        mean_arr = np.asarray(model.predict(X_query, output_type="mean"), dtype=float)
        p10 = np.asarray(q_list[0], dtype=float)
        p50 = np.asarray(q_list[1], dtype=float)
        p90 = np.asarray(q_list[2], dtype=float)

        rows_out = [
            {
                "p10": round(float(p10[i]), 1),
                "p50": round(float(p50[i]), 1),
                "p90": round(float(p90[i]), 1),
                "mean": round(float(mean_arr[i]), 1),
            }
            for i in range(len(X_query))
        ]
        drivers = (
            _compute_feature_drivers(model, X_train, X_query.iloc[[0]], "regression", float(mean_arr[0]))
            if include_drivers and len(X_query) == 1
            else []
        )
    else:
        proba = np.asarray(model.predict_proba(X_query), dtype=float)
        classes = [str(c) for c in getattr(model, "classes_", list(range(proba.shape[1])))]
        rows_out = []
        for i in range(len(X_query)):
            top_idx = int(np.argmax(proba[i]))
            rows_out.append(
                {
                    "predicted_class": classes[top_idx],
                    "top_probability": round(float(proba[i, top_idx]), 3),
                    "class_probabilities": {classes[j]: round(float(proba[i, j]), 3) for j in range(len(classes))},
                }
            )
        drivers = (
            _compute_feature_drivers(model, X_train, X_query.iloc[[0]], "classification", float(proba[0, -1]))
            if include_drivers and len(X_query) == 1
            else []
        )

    return {
        "needs_token": False,
        "task_type": task_type,
        "target_column": target_col,
        "readiness": readiness,
        "fit_cached": fit_cached or mcp_trace.get("fit_cached", False),
        "mcp_trace": mcp_trace,
        "predictions": rows_out,
        "feature_drivers": drivers,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def run_benchmark(train_df: pd.DataFrame, test_df: pd.DataFrame, target_col: str) -> dict[str, Any]:
    """Compare TabPFN vs a fast HistGradientBoosting baseline on held-out test rows."""
    readiness = check_readiness(train_df, target_col)
    if not readiness["is_ready"]:
        return {"error": readiness.get("error", "Dataset not ready for benchmark."), "readiness": readiness}

    token = os.environ.get("TABPFN_TOKEN", "").strip()
    if not token:
        return {"needs_token": True, "message": "Add TABPFN_TOKEN in Keys to run the live TabPFN benchmark."}

    cols = readiness["feature_columns"]
    task = readiness["task_type"]
    clean_test = test_df.dropna(subset=[target_col]).head(120).copy()
    X_train, y_train = _prepare_train_xy(train_df, readiness)
    X_test = clean_test[cols].copy()
    y_test = clean_test[target_col].copy()

    # 1. Baseline HistGradientBoosting (fast categorical encoding)
    X_tr_enc = X_train.copy()
    X_te_enc = X_test.copy()
    for c in X_tr_enc.select_dtypes(include=["object", "string", "category"]).columns:
        cats = pd.Index(X_tr_enc[c].astype(str).unique())
        X_tr_enc[c] = pd.Categorical(X_tr_enc[c].astype(str), categories=cats).codes
        X_te_enc[c] = pd.Categorical(X_te_enc[c].astype(str), categories=cats).codes

    t_b = time.perf_counter()
    if task == "regression":
        base = HistGradientBoostingRegressor(random_state=42).fit(X_tr_enc, y_train)
        base_pred = base.predict(X_te_enc)
        base_seconds = round(time.perf_counter() - t_b, 2)
        base_metrics = {
            "r2": round(float(r2_score(y_test, base_pred)), 4),
            "mae": round(float(mean_absolute_error(y_test, base_pred)), 2),
        }
    else:
        codes, uniques = pd.factorize(y_train)
        y_te_codes = pd.Categorical(y_test, categories=uniques).codes
        base = HistGradientBoostingClassifier(random_state=42).fit(X_tr_enc, codes)
        base_proba = base.predict_proba(X_te_enc)
        base_seconds = round(time.perf_counter() - t_b, 2)
        auc = (
            roc_auc_score(y_te_codes, base_proba[:, 1])
            if base_proba.shape[1] == 2
            else roc_auc_score(y_te_codes, base_proba, multi_class="ovr")
        )
        base_metrics = {"roc_auc": round(float(auc), 4)}

    # 2. TabPFN
    t_p = time.perf_counter()
    model, _, _ = _get_or_fit_tabpfn(train_df, readiness, token)
    if task == "regression":
        pfn_pred = np.asarray(model.predict(X_test, output_type="mean"), dtype=float)
        pfn_seconds = round(time.perf_counter() - t_p, 2)
        pfn_metrics = {
            "r2": round(float(r2_score(y_test, pfn_pred)), 4),
            "mae": round(float(mean_absolute_error(y_test, pfn_pred)), 2),
        }
        sample_rows = [
            {"actual": round(float(y_test.iloc[i]), 1), "tabpfn": round(float(pfn_pred[i]), 1), "baseline": round(float(base_pred[i]), 1)}
            for i in range(min(10, len(y_test)))
        ]
    else:
        pfn_proba = np.asarray(model.predict_proba(X_test), dtype=float)
        pfn_seconds = round(time.perf_counter() - t_p, 2)
        y_te_codes = pd.Categorical(y_test, categories=getattr(model, "classes_", np.unique(y_train))).codes
        auc = (
            roc_auc_score(y_te_codes, pfn_proba[:, 1])
            if pfn_proba.shape[1] == 2
            else roc_auc_score(y_te_codes, pfn_proba, multi_class="ovr")
        )
        pfn_metrics = {"roc_auc": round(float(auc), 4)}
        sample_rows = []

    return {
        "n_test": len(clean_test),
        "task_type": task,
        "target_column": target_col,
        "readiness": readiness,
        "baseline": {"name": "HistGradientBoosting (default)", "seconds": base_seconds, **base_metrics},
        "tabpfn": {"name": "TabPFN (zero-shot)", "seconds": pfn_seconds, **pfn_metrics},
        "sample_rows": sample_rows,
    }
