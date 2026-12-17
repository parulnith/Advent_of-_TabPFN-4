"""Simple routing step: decides if a question is a lookup, prediction, or ambiguous."""

from __future__ import annotations

import os
import time
from typing import Literal

from google import genai
from pydantic import BaseModel, Field


class ClarificationOption(BaseModel):
    label: str
    route: Literal["lookup", "prediction"]
    rewritten_question: str


class RouteSchema(BaseModel):
    route: Literal["lookup", "prediction", "ambiguous", "cannot_predict"]
    lookup_prob: float = Field(ge=0.0, le=1.0)
    prediction_prob: float = Field(ge=0.0, le=1.0)
    is_ambiguous: bool
    is_what_if: bool
    reason: str
    missing_data_needed: list[str] = Field(default_factory=list)
    clarification_options: list[ClarificationOption] = Field(default_factory=list)


def _rule_fallback(question: str, target_column: str | None = None) -> dict:
    """Transparent fallback router when GEMINI_API_KEY is not set yet."""
    q = question.lower()
    out_of_scope_map = {
        "resale": ["historical resale prices", "vehicle age & odometer", "used EV sale dates"],
        "depreciat": ["historical resale prices", "vehicle age & odometer", "used EV sale dates"],
        "fire": ["battery thermal incidents", "cell temperature logs", "safety inspection outcomes"],
        "insurance": ["annual insurance premiums", "claim history", "driver age & city"],
        "charging time": ["charger kW rating", "10-80% charging duration logs", "ambient charging temp"],
        "maintenance": ["annual service bills", "repair history", "odometer km"],
        "stock price": ["company ticker", "daily stock prices", "financial filings"],
        "tyre life": ["tyre wear depth", "odometer km", "road surface logs"],
        "tire life": ["tire wear depth", "odometer km", "road surface logs"],
        "warranty": ["warranty claims", "years owned", "component failures"],
    }
    if not target_column or target_column == "real_world_range_km":
        for kw, needed in out_of_scope_map.items():
            if kw in q:
                return {
                    "route": "cannot_predict",
                    "lookup_prob": 0.0,
                    "prediction_prob": 0.95,
                    "is_ambiguous": False,
                    "is_what_if": False,
                    "reason": (
                        f"This asks to predict '{kw}', which is not in this dataset "
                        f"(only supports predicting '{target_column or 'real_world_range_km'}')."
                    ),
                    "missing_data_needed": needed,
                    "clarification_options": [],
                    "router_backend": "fallback_rules",
                }

    what_if_words = ["what if", "if i ", "switch to", "lower speed", "turn off ac", "eco mode", "instead of"]
    pred_words = [
        "will ", "would ", "predict", "forecast", "estimate", "likely",
        "chance", "can i make", "safely", "expected", "fair price", "risk",
        "make it", "should we promise", "one-charge",
    ]
    lookup_words = [
        "how many", "which ", "list ", "show ", "average ", "median ",
        "count ", "top ", "cheapest", "highest", "under ", "above ", "most ",
        "past trips", "recorded", "lost the most", "has been", "worst performer", "brochure",
    ]

    is_what_if = any(w in q for w in what_if_words)
    p_hits = sum(1 for w in pred_words if w in q) + (2 if is_what_if else 0)
    l_hits = sum(1 for w in lookup_words if w in q)

    if any(p in q for p in ("past trip", "recorded", "lost the most", "has been", "worst performer")):
        l_hits += 3

    if p_hits == 0 and l_hits == 0:
        return {
            "route": "ambiguous",
            "lookup_prob": 0.50,
            "prediction_prob": 0.50,
            "is_ambiguous": True,
            "is_what_if": False,
            "reason": "This question could mean past numbers in the table or a prediction for a new case.",
            "clarification_options": [
                {
                    "label": "Check past table averages (Lookup)",
                    "route": "lookup",
                    "rewritten_question": f"Show historical averages from the dataset for: {question}",
                },
                {
                    "label": "Predict for a specific trip/row (TabPFN)",
                    "route": "prediction",
                    "rewritten_question": f"Predict the outcome using TabPFN for: {question}",
                },
            ],
            "router_backend": "fallback_rules",
        }

    if p_hits > l_hits:
        return {
            "route": "prediction",
            "lookup_prob": 0.12,
            "prediction_prob": 0.88,
            "is_ambiguous": False,
            "is_what_if": is_what_if,
            "reason": "Asks to predict an unknown outcome or what-if scenario, so TabPFN should compute it.",
            "clarification_options": [],
            "router_backend": "fallback_rules",
        }

    return {
        "route": "lookup",
        "lookup_prob": 0.88,
        "prediction_prob": 0.12,
        "is_ambiguous": False,
        "is_what_if": False,
        "reason": "Answer already lives in the existing table, so a direct pandas lookup handles it.",
        "clarification_options": [],
        "router_backend": "fallback_rules",
    }


def apply_ambiguity_gate(decision: dict, force_route: str | None = None) -> dict:
    """Enforce a clean confidence gate and optional user override."""
    if force_route in ("lookup", "prediction"):
        decision["route"] = force_route
        decision["is_ambiguous"] = False
        return decision

    if decision.get("route") == "cannot_predict":
        decision["is_ambiguous"] = False
        return decision

    top_prob = max(decision.get("lookup_prob", 0.0), decision.get("prediction_prob", 0.0))
    if decision.get("is_ambiguous") or top_prob < 0.72:
        decision["route"] = "ambiguous"
        decision["is_ambiguous"] = True
        if not decision.get("clarification_options"):
            decision["clarification_options"] = [
                {
                    "label": "Look up historical averages (SQL)",
                    "route": "lookup",
                    "rewritten_question": "Look up the historical numbers in the dataset.",
                },
                {
                    "label": "Predict for a specific scenario (TabPFN)",
                    "route": "prediction",
                    "rewritten_question": "Run a TabPFN prediction for this scenario.",
                },
            ]
    return decision


def route_question(
    question: str,
    columns: list[str],
    dataset_name: str,
    target_column: str | None = None,
    force_route: str | None = None,
) -> dict:
    """Classify a user question into lookup, prediction, ambiguous, or cannot_predict."""
    start = time.perf_counter()
    if force_route in ("lookup", "prediction"):
        base = {
            "route": force_route,
            "lookup_prob": 1.0 if force_route == "lookup" else 0.0,
            "prediction_prob": 1.0 if force_route == "prediction" else 0.0,
            "is_ambiguous": False,
            "is_what_if": "what if" in question.lower() or "switch" in question.lower(),
            "reason": f"User chose {force_route} directly.",
            "missing_data_needed": [],
            "clarification_options": [],
            "router_backend": "user_choice",
        }
        base["latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
        return base

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        res = apply_ambiguity_gate(_rule_fallback(question, target_column=target_column))
        res["latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
        return res

    model_name = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    client = genai.Client(api_key=api_key)
    target_desc = target_column or "the target column"
    prompt = f"""You are a routing step for a tabular data assistant on dataset '{dataset_name}'.
Available columns: {', '.join(columns)}.
Predictable target column in this table: {target_desc}.

Decide whether the user's question is:
- "lookup": asks what HAS happened or HAS been observed in the existing dataset (filtering, counting, ranking, or comparing past recorded performance, e.g. "Which EV under 20 lakh has been the worst performer in heavy traffic compared to its brochure range?" or "What was the average range drop in Bangalore?"). Even if it sounds like an evaluation or mentions range/traffic, asking about what has already been observed is ALWAYS "lookup"!
- "prediction": asks a forward-looking or decision question about a specific new/unseen customer scenario or "what if" change using this table's features (e.g. "A customer is buying a 3-year-old Nexon EV for a 220 km Mumbai-Pune trip in 42C heat — should we promise them one-charge arrival?", "What if I switch to Eco mode?"). Even without saying "predict", asking whether a new customer trip will succeed is ALWAYS "prediction"!
- "cannot_predict": looks like a prediction question (e.g. resale value after 3 years, battery fire risk, insurance cost, charging time, maintenance cost, stock price), BUT the target or required data is NOT in this dataset's columns or '{target_desc}'. Set `missing_data_needed` to 2-3 plain-English data columns the user would need to add to their CSV.
- "ambiguous": broad general question about a factor's effect that could reasonably mean EITHER past table averages OR a controlled TabPFN prediction for '{target_desc}' (e.g. "How much range does AC actually cost an EV in Indian summers?").

Always set lookup_prob and prediction_prob so they sum to ~1.0 (for cannot_predict set prediction_prob ~0.95).
Write `reason` in one short, plain-English sentence.

Question: {question}"""

    try:
        resp = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config={
                "response_mime_type": "application/json",
                "response_schema": RouteSchema,
                "temperature": 0.1,
            },
        )
        parsed: RouteSchema = resp.parsed
        res = parsed.model_dump()
        res["router_backend"] = f"gemini ({model_name})"
        res = apply_ambiguity_gate(res)
    except Exception as exc:  # noqa: BLE001
        res = apply_ambiguity_gate(_rule_fallback(question, target_column=target_column))
        res["router_backend"] = f"fallback_rules ({type(exc).__name__})"

    res["latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
    return res
