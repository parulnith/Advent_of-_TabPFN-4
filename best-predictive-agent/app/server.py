"""FastAPI server powering the VoltYatra Showroom UI and generic CSV mode."""

from __future__ import annotations

import io
import json
import os
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv, set_key
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from app.agent import answer_question
from app.tabpfn_mcp import (
    check_readiness,
    clear_caches,
    list_official_mcp_tools,
    predict_with_tabpfn,
    run_benchmark,
)

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
DATA_DIR = ROOT / "data" / "india_ev"

load_dotenv(ENV_PATH)

app = FastAPI(title="VoltYatra Predictive Agent API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _load_india_ev_state() -> dict[str, Any]:
    hist = pd.read_csv(DATA_DIR / "historical.csv")
    test = pd.read_csv(DATA_DIR / "test.csv")
    current = pd.read_csv(DATA_DIR / "current.csv")
    catalog = pd.read_csv(DATA_DIR / "showroom_catalog.csv")
    return {
        "dataset_name": "India EV Real-World Range (VoltYatra)",
        "is_ev_dataset": True,
        "target_column": "real_world_range_km",
        "historical_df": hist,
        "test_df": test,
        "current_df": current,
        "showroom_df": catalog,
        "chat_history": [],
        "last_benchmark": None,
    }


STATE: dict[str, Any] = _load_india_ev_state()


class ConfigRequest(BaseModel):
    gemini_api_key: str | None = None
    tabpfn_token: str | None = None


class ChatRequest(BaseModel):
    question: str
    force_route: str | None = None
    trip_context: dict[str, Any] | None = None


class SimulateRequest(BaseModel):
    row: dict[str, Any]
    trip_distance_km: float | None = None
    what_if_changes: dict[str, Any] | None = None


@app.get("/api/status")
def get_status() -> dict[str, Any]:
    readiness = check_readiness(STATE["historical_df"], STATE["target_column"])
    return {
        "dataset_name": STATE["dataset_name"],
        "is_ev_dataset": STATE["is_ev_dataset"],
        "target_column": STATE["target_column"],
        "gemini_configured": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
        "tabpfn_configured": bool(os.environ.get("TABPFN_TOKEN", "").strip()),
        "mcp_url": os.environ.get("TABPFN_MCP_URL", "https://api.priorlabs.ai/mcp/server"),
        "readiness": readiness,
        "columns": list(STATE["historical_df"].columns),
    }


@app.post("/api/config")
def save_config(req: ConfigRequest) -> dict[str, Any]:
    if not ENV_PATH.exists():
        ENV_PATH.write_text("")
    if req.gemini_api_key is not None and req.gemini_api_key.strip():
        os.environ["GEMINI_API_KEY"] = req.gemini_api_key.strip()
        set_key(str(ENV_PATH), "GEMINI_API_KEY", req.gemini_api_key.strip())
    if req.tabpfn_token is not None and req.tabpfn_token.strip():
        os.environ["TABPFN_TOKEN"] = req.tabpfn_token.strip()
        set_key(str(ENV_PATH), "TABPFN_TOKEN", req.tabpfn_token.strip())
        clear_caches()
    mcp_status = list_official_mcp_tools(force=True)
    return {"ok": True, "status": get_status(), "mcp": mcp_status}


@app.get("/api/showroom")
def get_showroom() -> dict[str, Any]:
    hist = STATE["historical_df"]
    if STATE["is_ev_dataset"]:
        catalog = STATE["showroom_df"].to_dict(orient="records")
        default_trip = (
            STATE["current_df"].iloc[0].to_dict()
            if not STATE["current_df"].empty
            else hist.drop(columns=[STATE["target_column"]]).iloc[0].to_dict()
        )
        road_types = sorted(hist["city_road_type"].dropna().unique().tolist())
        return {
            "is_ev_dataset": True,
            "catalog": catalog,
            "default_trip": default_trip,
            "road_types": road_types,
            "preview_rows": hist.head(15).to_dict(orient="records"),
        }

    # Generic uploaded CSV mode
    preview = hist.head(20).fillna("").to_dict(orient="records")
    sample_row = hist.drop(columns=[STATE["target_column"]]).iloc[0].fillna("").to_dict()
    return {
        "is_ev_dataset": False,
        "dataset_name": STATE["dataset_name"],
        "target_column": STATE["target_column"],
        "columns": list(hist.columns),
        "sample_row": sample_row,
        "preview_rows": preview,
    }


@app.post("/api/chat")
def post_chat(req: ChatRequest) -> dict[str, Any]:
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    result = answer_question(
        question=req.question.strip(),
        state=STATE,
        force_route=req.force_route,
        trip_context=req.trip_context,
    )
    STATE["chat_history"].append(
        {
            "question": req.question.strip(),
            "route": result["routing"]["route"],
            "answer": result.get("answer", ""),
        }
    )
    return result


@app.post("/api/simulate")
def post_simulate(req: SimulateRequest) -> dict[str, Any]:
    hist = STATE["historical_df"]
    target = STATE["target_column"]
    query_df = pd.DataFrame([req.row])
    pred = predict_with_tabpfn(hist, query_df, target, include_drivers=True)

    counterfactual = None
    if req.what_if_changes and not pred.get("needs_token") and not pred.get("error"):
        mod_df = query_df.copy()
        for k, v in req.what_if_changes.items():
            if k in mod_df.columns:
                mod_df[k] = v
        mod_pred = predict_with_tabpfn(hist, mod_df, target, include_drivers=False)
        if not mod_pred.get("needs_token") and not mod_pred.get("error"):
            counterfactual = {
                "changes": req.what_if_changes,
                "before": pred["predictions"][0],
                "after": mod_pred["predictions"][0],
            }

    return {"prediction": pred, "counterfactual": counterfactual, "trip_distance_km": req.trip_distance_km}


@app.post("/api/upload")
async def upload_csv(file: UploadFile = File(...), target_column: str | None = Form(None)) -> dict[str, Any]:
    raw = await file.read()
    try:
        df = pd.read_csv(io.BytesIO(raw))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Could not read CSV: {exc}") from exc

    if len(df) < 12 or len(df.columns) < 2:
        raise HTTPException(status_code=400, detail="Please upload a CSV with at least 12 rows and 2 columns.")

    chosen_target = target_column if (target_column and target_column in df.columns) else df.columns[-1]
    clean = df.dropna(subset=[chosen_target]).reset_index(drop=True)
    split_idx = max(10, int(len(clean) * 0.8))
    train_df = clean.iloc[:split_idx].reset_index(drop=True)
    test_df = clean.iloc[split_idx:].reset_index(drop=True) if split_idx < len(clean) else clean.tail(20).reset_index(drop=True)

    clear_caches()
    STATE.update(
        {
            "dataset_name": file.filename or "Uploaded CSV",
            "is_ev_dataset": False,
            "target_column": chosen_target,
            "historical_df": train_df,
            "test_df": test_df,
            "current_df": test_df.drop(columns=[chosen_target]),
            "showroom_df": pd.DataFrame(),
            "chat_history": [],
            "last_benchmark": None,
        }
    )
    return {"ok": True, "status": get_status(), "showroom": get_showroom()}


@app.post("/api/target")
def set_target_column(body: dict[str, str]) -> dict[str, Any]:
    col = body.get("target_column", "")
    if col not in STATE["historical_df"].columns:
        raise HTTPException(status_code=400, detail="Column not found.")
    STATE["target_column"] = col
    clear_caches()
    return {"ok": True, "status": get_status()}


@app.post("/api/reset-dataset")
def reset_dataset() -> dict[str, Any]:
    clear_caches()
    STATE.update(_load_india_ev_state())
    return {"ok": True, "status": get_status(), "showroom": get_showroom()}


@app.post("/api/benchmark")
def post_benchmark() -> dict[str, Any]:
    res = run_benchmark(STATE["historical_df"], STATE["test_df"], STATE["target_column"])
    if not res.get("needs_token") and not res.get("error"):
        STATE["last_benchmark"] = res
    return res


@app.get("/api/report")
def download_report() -> PlainTextResponse:
    bench = STATE.get("last_benchmark")
    lines = [
        f"# {STATE['dataset_name']} — Predictive Agent Report",
        f"_Generated {date.today().isoformat()} · Target: `{STATE['target_column']}`_",
        "",
        "## Session Questions",
    ]
    if STATE["chat_history"]:
        for idx, item in enumerate(STATE["chat_history"], 1):
            lines.append(f"{idx}. **[{item['route'].upper()}]** {item['question']}")
            lines.append(f"   - {item['answer']}")
    else:
        lines.append("- No chat questions asked yet in this session.")

    lines.append("")
    lines.append("## Benchmark Results (Held-out Test Split)")
    if bench:
        lines.append(f"Evaluated on {bench['n_test']} held-out rows (`{bench['task_type']}`):")
        lines.append("")
        lines.append("| Model | Score | Fit + Predict Time |")
        lines.append("|---|---|---|")
        b_score = f"R²={bench['baseline']['r2']} / MAE={bench['baseline']['mae']}" if bench["task_type"] == "regression" else f"ROC-AUC={bench['baseline']['roc_auc']}"
        p_score = f"R²={bench['tabpfn']['r2']} / MAE={bench['tabpfn']['mae']}" if bench["task_type"] == "regression" else f"ROC-AUC={bench['tabpfn']['roc_auc']}"
        lines.append(f"| {bench['baseline']['name']} | {b_score} | {bench['baseline']['seconds']}s |")
        lines.append(f"| {bench['tabpfn']['name']} | {p_score} | {bench['tabpfn']['seconds']}s |")
    else:
        lines.append("- Benchmark not run yet. Click 'Run Benchmark' in the Benchmark tab.")

    return PlainTextResponse("\n".join(lines), media_type="text/markdown")


@app.get("/api/mcp-info")
def get_mcp_info() -> dict[str, Any]:
    mcp_json = json.loads((ROOT / ".mcp.json").read_text()) if (ROOT / ".mcp.json").exists() else {}
    skill_path = ROOT / ".claude" / "skills" / "tabpfn-handoff" / "SKILL.md"
    skill_md = skill_path.read_text() if skill_path.exists() else ""
    live = list_official_mcp_tools()
    return {
        "mcp_json": mcp_json,
        "live_mcp": live,
        "skill_path": ".claude/skills/tabpfn-handoff/SKILL.md",
        "skill_preview": skill_md[:3500],
    }
