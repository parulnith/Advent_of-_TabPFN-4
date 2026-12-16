"""Agent logic: safe SQL lookups, natural-language trip extraction, and plain-English answers."""

from __future__ import annotations

import os
import re
from typing import Any

import duckdb
import pandas as pd
from google import genai
from pydantic import BaseModel

from app.router import route_question
from app.tabpfn_mcp import predict_with_tabpfn

UNSAFE_SQL_RE = re.compile(
    r"\b(DROP|DELETE|INSERT|UPDATE|ALTER|CREATE|REPLACE|TRUNCATE|COPY|ATTACH|DETACH|PRAGMA|CALL|READ_CSV|READ_PARQUET)\b",
    re.IGNORECASE,
)


class LookupSQL(BaseModel):
    sql: str
    short_explanation: str


class TripExtraction(BaseModel):
    make: str | None = None
    model: str | None = None
    variant: str | None = None
    ambient_temperature_C: float | None = None
    ac_usage: int | None = None
    terrain_type: int | None = None
    traffic_condition: int | None = None
    driving_style: int | None = None
    passengers: int | None = None
    battery_age_years: float | None = None
    avg_driving_speed_kmh: float | None = None
    city_road_type: str | None = None
    trip_distance_km: float | None = None
    what_if_driving_style: int | None = None
    what_if_avg_driving_speed_kmh: float | None = None
    what_if_ac_usage: int | None = None
    what_if_terrain_type: int | None = None
    what_if_traffic_condition: int | None = None


def validate_readonly_sql(sql: str) -> str:
    cleaned = sql.strip().rstrip(";").strip()
    if ";" in cleaned:
        raise ValueError("Multiple SQL statements are not allowed.")
    upper = cleaned.upper()
    if not (upper.startswith("SELECT ") or upper.startswith("WITH ")):
        raise ValueError("Only read-only SELECT queries are allowed.")
    if UNSAFE_SQL_RE.search(cleaned):
        raise ValueError("Query contains a disallowed SQL keyword.")
    return cleaned


def run_lookup(question: str, historical_df: pd.DataFrame, showroom_df: pd.DataFrame | None = None) -> dict[str, Any]:
    """Answer a factual table question with a safe DuckDB SELECT query."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    con = duckdb.connect(":memory:")
    con.register("historical", historical_df)
    if showroom_df is not None and not showroom_df.empty:
        con.register("showroom", showroom_df)

    if not api_key:
        # Clean non-LLM fallback for basic showroom/table exploration before adding keys
        q = question.lower()
        target_df = showroom_df if showroom_df is not None and not showroom_df.empty else historical_df
        sql = "SELECT make, model, variant, price_lakh_INR, ARAI_certified_range_km, typical_real_range_km FROM showroom ORDER BY price_lakh_INR LIMIT 12"
        if "heavy traffic" in q or "lost the most" in q or "past trip" in q:
            sql = (
                "SELECT make, model, variant, ROUND(AVG(ARAI_certified_range_km - real_world_range_km), 1) AS avg_drop_km, "
                "ROUND(AVG(real_world_range_km), 1) AS avg_real_km "
                "FROM historical WHERE price_lakh_INR <= 20 AND traffic_condition = 2 "
                "GROUP BY 1, 2, 3 ORDER BY avg_drop_km DESC LIMIT 8"
            )
        elif "tata" in q or "mg" in q:
            sql = (
                "SELECT make, model, variant, price_lakh_INR, battery_capacity_kWh, ARAI_certified_range_km, typical_real_range_km "
                "FROM showroom WHERE make IN ('Tata', 'MG') AND price_lakh_INR <= 20 AND ARAI_certified_range_km >= 400 "
                "ORDER BY ARAI_certified_range_km DESC"
            )
        if target_df is historical_df:
            sql = f"SELECT * FROM historical LIMIT 10"
        res_df = con.execute(sql).fetchdf()
        return {
            "sql": sql,
            "rows": res_df.to_dict(orient="records"),
            "row_count": len(res_df),
            "answer": f"Found {len(res_df)} matching rows in the table (add GEMINI_API_KEY for free-form SQL questions).",
        }

    model_name = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    client = genai.Client(api_key=api_key)

    tables_desc = f"Table `historical` ({len(historical_df)} rows) columns: {list(historical_df.columns)}."
    if showroom_df is not None and not showroom_df.empty:
        tables_desc += (
            f"\nTable `showroom` ({len(showroom_df)} unique EV variants) columns: {list(showroom_df.columns)}. "
            "Use `showroom` when the user asks about EV models, prices in Lakh, battery sizes, or ARAI range; "
            "use `historical` when the user asks about driving trips, AC, temperature, city roads, or averages."
        )

    prompt = f"""Write one valid DuckDB SELECT query to answer the user's question.
{tables_desc}
Rules:
- Read-only SELECT only (limit output to at most 20 rows).
- Remember encodings in `historical`: ac_usage (0=Off, 1=On), terrain_type (0=Flat, 1=Mixed/Ghats, 2=Steep Hills), traffic_condition (0=Light, 1=Moderate, 2=Heavy Jam), driving_style (0=Eco, 1=Normal, 2=Sport).
- Return clean, rounded numbers where helpful.

Question: {question}"""

    resp = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config={"response_mime_type": "application/json", "response_schema": LookupSQL, "temperature": 0.0},
    )
    parsed: LookupSQL = resp.parsed
    safe_sql = validate_readonly_sql(parsed.sql)
    res_df = con.execute(safe_sql).fetchdf()
    rows = res_df.head(20).round(2).to_dict(orient="records")

    summary_prompt = (
        f"Question: {question}\nSQL run: {safe_sql}\nResults ({len(res_df)} rows): {rows[:12]}\n"
        "Answer the question in 2 short, clear plain-English sentences using only the exact numbers from Results."
    )
    text_resp = client.models.generate_content(model=model_name, contents=summary_prompt)
    return {
        "sql": safe_sql,
        "rows": rows,
        "row_count": len(res_df),
        "answer": (text_resp.text or parsed.short_explanation).strip(),
    }


def _match_ev_row(
    historical_df: pd.DataFrame,
    showroom_df: pd.DataFrame,
    base_row: dict[str, Any] | None,
    extracted: TripExtraction,
) -> dict[str, Any]:
    """Start from the closest matching EV in historical data, then overlay trip parameters."""
    df = historical_df
    subset = df
    if extracted.make:
        m = subset[subset["make"].str.lower().str.contains(extracted.make.lower(), na=False)]
        if not m.empty:
            subset = m
    if extracted.model:
        m = subset[subset["model"].str.lower().str.contains(extracted.model.lower(), na=False)]
        if not m.empty:
            subset = m
    if extracted.variant:
        m = subset[subset["variant"].str.lower().str.contains(extracted.variant.lower(), na=False)]
        if not m.empty:
            subset = m

    if base_row and not extracted.make and not extracted.model:
        row = dict(base_row)
    else:
        # Pick representative spec row (median numeric specs for that EV)
        row = subset.iloc[0].to_dict()
        for col in [
            "battery_capacity_kWh_new",
            "battery_capacity_kWh",
            "motor_power_kW",
            "vehicle_weight_kg",
            "drag_coefficient_Cd",
            "frontal_area_m2",
            "rolling_resistance_Cr",
            "motor_efficiency_pct",
            "ARAI_certified_range_km",
            "price_lakh_INR",
        ]:
            if col in subset.columns:
                row[col] = round(float(subset[col].median()), 2)

    overrides = {
        "ambient_temperature_C": extracted.ambient_temperature_C,
        "ac_usage": extracted.ac_usage,
        "terrain_type": extracted.terrain_type,
        "traffic_condition": extracted.traffic_condition,
        "driving_style": extracted.driving_style,
        "passengers": extracted.passengers,
        "battery_age_years": extracted.battery_age_years,
        "avg_driving_speed_kmh": extracted.avg_driving_speed_kmh,
        "city_road_type": extracted.city_road_type,
    }
    for k, v in overrides.items():
        if v is not None and k in df.columns:
            row[k] = v

    # Adjust usable battery capacity gently if battery_age_years was given
    if extracted.battery_age_years is not None and "battery_capacity_kWh_new" in row:
        row["battery_capacity_kWh"] = round(float(row["battery_capacity_kWh_new"]) * (1.0 - 0.025 * extracted.battery_age_years), 2)

    return row


def extract_trip_from_question(
    question: str,
    historical_df: pd.DataFrame,
    showroom_df: pd.DataFrame,
    base_row: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], float | None, dict[str, Any]]:
    """Parse an Indian EV trip description and optional What-If tweaks into structured features."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    extracted = TripExtraction()

    if api_key:
        model_name = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        client = genai.Client(api_key=api_key)
        models_list = (
            showroom_df[["make", "model", "variant"]].drop_duplicates().head(45).to_dict(orient="records")
            if not showroom_df.empty
            else []
        )
        prompt = f"""Extract EV trip parameters from the user's question (leave fields null if not mentioned).
Available EVs sample: {models_list}
Current UI car & trip (if user says "that same trip" / "switch to Eco"): {base_row}
Field encodings:
- ac_usage: 0=Off, 1=On
- terrain_type: 0=Flat/City, 1=Rolling/Ghats, 2=Steep Hills
- traffic_condition: 0=Light, 1=Moderate, 2=Heavy Jam
- driving_style: 0=Eco, 1=Normal, 2=Sport
- city_road_type: one of ['Bangalore','Chennai','Delhi','Expressway','Ghat_Road','Highway_NH','Hill_Station','Hyderabad','Kolkata','Mumbai','Pune','Rural_Road']
Put any "what if / switch to / lower speed / turn off AC" changes in the `what_if_*` fields too.

Question: {question}"""
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config={"response_mime_type": "application/json", "response_schema": TripExtraction, "temperature": 0.0},
            )
            extracted = resp.parsed
        except Exception:  # noqa: BLE001
            pass
    else:
        q = question.lower()
        if "nexon" in q:
            extracted.make, extracted.model, extracted.variant = "Tata", "Nexon EV", "Long Range"
        if "42" in q:
            extracted.ambient_temperature_C = 42.0
        if "ac" in q:
            extracted.ac_usage = 0 if "off" in q else 1
        if "hill" in q or "ghat" in q:
            extracted.terrain_type = 2
        if "eco" in q:
            extracted.what_if_driving_style = 0
        if "70" in q:
            extracted.what_if_avg_driving_speed_kmh = 70.0
        m_km = re.search(r"(\d{2,3})\s*km\b", q)
        if m_km:
            extracted.trip_distance_km = float(m_km.group(1))

    row = _match_ev_row(historical_df, showroom_df, base_row, extracted)
    what_if_changes = {
        k.replace("what_if_", ""): v
        for k, v in extracted.model_dump().items()
        if k.startswith("what_if_") and v is not None
    }
    return row, extracted.trip_distance_km, what_if_changes


def answer_question(
    question: str,
    state: dict[str, Any],
    force_route: str | None = None,
    trip_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """End-to-end turn: Route -> Lookup OR TabPFN Prediction -> Plain-English Explanation."""
    historical_df: pd.DataFrame = state["historical_df"]
    showroom_df: pd.DataFrame = state.get("showroom_df", pd.DataFrame())
    target_col: str = state["target_column"]
    dataset_name: str = state["dataset_name"]

    routing = route_question(
        question=question,
        columns=list(historical_df.columns),
        dataset_name=dataset_name,
        target_column=target_col,
        force_route=force_route,
    )

    # 0. Out-of-scope prediction -> refuse honestly instead of letting an LLM guess
    if routing["route"] == "cannot_predict":
        needed = routing.get("missing_data_needed") or []
        target_label = "real-world driving range (km)" if target_col == "real_world_range_km" else target_col
        needed_note = f" To predict this with TabPFN, upload a CSV containing: {', '.join(needed)}." if needed else ""
        return {
            "question": question,
            "routing": routing,
            "missing_data_needed": needed,
            "answer": (
                f"I can't predict that from this dataset — and I won't guess. "
                f"This table only has data to look up EV specs or predict {target_label}. "
                f"{routing.get('reason', '')}{needed_note}"
            ).strip(),
        }

    # 1. Ambiguous -> handle automatically (check historical data + controlled TabPFN check if token set)
    if routing["route"] == "ambiguous":
        lookup_res = None
        try:
            lookup_res = run_lookup(question, historical_df, showroom_df if state["is_ev_dataset"] else None)
        except Exception:  # noqa: BLE001
            lookup_res = None

        pred_res = None
        counterfactual = None
        if os.environ.get("TABPFN_TOKEN", "").strip():
            base_row = dict(trip_context) if trip_context else historical_df.drop(columns=[target_col]).iloc[0].to_dict()
            if state["is_ev_dataset"] and "ac" in question.lower():
                row_off = {**base_row, "ac_usage": 0}
                row_on = {**base_row, "ac_usage": 1}
                pred_res = predict_with_tabpfn(historical_df, pd.DataFrame([row_off]), target_col, include_drivers=True)
                mod_pred = predict_with_tabpfn(historical_df, pd.DataFrame([row_on]), target_col, include_drivers=False)
                if not pred_res.get("needs_token") and not pred_res.get("error") and not mod_pred.get("error"):
                    counterfactual = {
                        "changes": {"ac_usage": 1},
                        "before": pred_res["predictions"][0],
                        "after": mod_pred["predictions"][0],
                    }
            else:
                pred_res = predict_with_tabpfn(historical_df, pd.DataFrame([base_row]), target_col, include_drivers=True)

        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if api_key:
            model_name = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
            client = genai.Client(api_key=api_key)
            amb_prompt = f"""The user asked a broad question that sits between a past-data lookup and a prediction:
Question: {question}
Why it's mixed: {routing.get('reason')}
Past data lookup result: {lookup_res}
Controlled TabPFN estimate (if run): {pred_res['predictions'][0] if pred_res and pred_res.get('predictions') else 'Not run (no TabPFN token yet)'}
Controlled before/after comparison (if run): {counterfactual}

Write 2-3 clear, friendly plain-English sentences answering the question directly. Briefly mention what you checked in the past records (and TabPFN if run) using ONLY exact numbers above."""
            try:
                plain_answer = client.models.generate_content(model=model_name, contents=amb_prompt).text.strip()
            except Exception:  # noqa: BLE001
                plain_answer = _fallback_ambiguous_summary(lookup_res, counterfactual)
        else:
            plain_answer = _fallback_ambiguous_summary(lookup_res, counterfactual)

        return {
            "question": question,
            "routing": routing,
            "lookup": lookup_res,
            "prediction": pred_res,
            "counterfactual": counterfactual,
            "answer": plain_answer,
        }

    # 2. Lookup -> DuckDB SQL
    if routing["route"] == "lookup":
        lookup_res = run_lookup(question, historical_df, showroom_df if state["is_ev_dataset"] else None)
        highlighted_models = [
            f"{r.get('make', '')} {r.get('model', '')} {r.get('variant', '')}".strip()
            for r in lookup_res["rows"]
            if "model" in r
        ]
        return {
            "question": question,
            "routing": routing,
            "lookup": lookup_res,
            "highlighted_models": highlighted_models,
            "answer": lookup_res["answer"],
        }

    # 3. Prediction (or What-If) -> TabPFN MCP + Readiness Gate
    is_ev = state["is_ev_dataset"]
    trip_distance_km = (trip_context or {}).get("trip_distance_km")
    what_if_changes: dict[str, Any] = {}

    if is_ev:
        row_dict, parsed_dist, what_if_changes = extract_trip_from_question(
            question, historical_df, showroom_df, base_row=trip_context
        )
        if parsed_dist is not None:
            trip_distance_km = parsed_dist
        query_df = pd.DataFrame([row_dict])
    else:
        # Generic uploaded CSV: score provided row or first clean sample row
        sample = trip_context or historical_df.drop(columns=[target_col]).iloc[0].to_dict()
        query_df = pd.DataFrame([sample])

    pred_res = predict_with_tabpfn(historical_df, query_df, target_col, include_drivers=True)
    if pred_res.get("needs_token") or pred_res.get("error"):
        return {
            "question": question,
            "routing": routing,
            "prediction": pred_res,
            "answer": pred_res.get("message") or pred_res.get("error"),
        }

    counterfactual = None
    if what_if_changes:
        mod_df = query_df.copy()
        for k, v in what_if_changes.items():
            if k in mod_df.columns:
                mod_df[k] = v
        mod_pred = predict_with_tabpfn(historical_df, mod_df, target_col, include_drivers=False)
        if not mod_pred.get("needs_token") and not mod_pred.get("error"):
            counterfactual = {
                "changes": what_if_changes,
                "before": pred_res["predictions"][0],
                "after": mod_pred["predictions"][0],
            }

    first = pred_res["predictions"][0]
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key:
        model_name = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        client = genai.Client(api_key=api_key)
        explain_prompt = f"""Explain this TabPFN prediction to an Indian EV buyer or data user in 3 crisp, friendly sentences.
Use ONLY the exact numbers provided below — never invent numbers.
Question: {question}
Prediction: {first}
Trip distance requested (km): {trip_distance_km}
Top feature drivers: {pred_res.get('feature_drivers', [])[:3]}
What-if comparison (if any): {counterfactual}
If `p10` is below `trip_distance_km`, clearly warn about the worst-case shortfall risk."""
        try:
            plain_answer = client.models.generate_content(model=model_name, contents=explain_prompt).text.strip()
        except Exception:  # noqa: BLE001
            plain_answer = _fallback_plain_summary(first, trip_distance_km, counterfactual)
    else:
        plain_answer = _fallback_plain_summary(first, trip_distance_km, counterfactual)

    return {
        "question": question,
        "routing": routing,
        "prediction": pred_res,
        "counterfactual": counterfactual,
        "trip_distance_km": trip_distance_km,
        "updated_trip": query_df.iloc[0].to_dict() if is_ev else None,
        "answer": plain_answer,
    }


def _fallback_plain_summary(first: dict, trip_km: float | None, counterfactual: dict | None) -> str:
    if "p50" in first:
        msg = f"TabPFN estimates a median real-world value of {first['p50']} (safe worst-case p10: {first['p10']}, best-case p90: {first['p90']})."
        if trip_km is not None:
            if first["p10"] >= trip_km:
                msg += f" Even the worst-case ({first['p10']} km) clears your {trip_km} km trip."
            elif first["p50"] >= trip_km:
                msg += f" Median clears {trip_km} km, but worst-case drops to {first['p10']} km — plan a charging stop."
            else:
                msg += f" Too risky for a {trip_km} km single-charge trip."
        if counterfactual:
            delta = round(counterfactual["after"]["p50"] - counterfactual["before"]["p50"], 1)
            msg += f" With those changes, median range shifts by {delta:+} km (to {counterfactual['after']['p50']} km)."
        return msg
    return f"TabPFN predicts class '{first.get('predicted_class')}' with {round(first.get('top_probability', 0) * 100, 1)}% confidence."


def _fallback_ambiguous_summary(lookup_res: dict | None, counterfactual: dict | None) -> str:
    parts = ["Since this question spans past data and real-world impact, I checked the catalog records."]
    if lookup_res and lookup_res.get("answer"):
        parts.append(lookup_res["answer"])
    if counterfactual and "p50" in counterfactual.get("before", {}) and "p50" in counterfactual.get("after", {}):
        delta = round(counterfactual["after"]["p50"] - counterfactual["before"]["p50"], 1)
        parts.append(
            f"A controlled TabPFN check shifts median range from {counterfactual['before']['p50']} km to {counterfactual['after']['p50']} km ({delta:+} km)."
        )
    return " ".join(parts)
