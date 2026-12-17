# VoltYatra — Best Predictive Agent Submission

**VoltYatra** is my submission for Prior Labs' **Best Predictive Agent** challenge: an LLM agent that takes a natural-language question over a tabular dataset, decides whether the answer is already in the table or requires a statistical prediction, and hands prediction tasks cleanly to **TabPFN** via Prior Labs' official MCP server.

---

## The Challenge & Why Both Models Are Needed
- **LLMs alone** are great at understanding questions and writing SQL lookups, **but** they make up plausible-sounding guesses on unseen prediction questions.
- **TabPFN alone** makes accurate zero-shot tabular predictions with uncertainty ranges, **but** it cannot read English or filter a catalog for *"Tata & MG EVs under ₹20 Lakh"*.
- **VoltYatra** pairs them behind a fast routing step inside a simple, calm **Indian EV Showroom UI** backed by a real 7,291-row Indian EV dataset ([`SohamThakkar-07/india-ev-range-dataset`](https://huggingface.co/datasets/SohamThakkar-07/india-ev-range-dataset)) — plus **Upload CSV** support so you can swap in any tabular dataset.

---

## How Questions Are Routed (4 Paths)

| Route | Example Dealership Question | What Happens |
|---|---|---|
| **Lookup** | *"Which EV under 20 lakh has been the worst performer in heavy traffic compared to its brochure range?"* | Sounds like a model evaluation, but asks about observed past performance → runs a safe pure-pandas query (`app/agent.py`). TabPFN is **not** called. |
| **Prediction / What-If** | *"A customer is buying a 3-year-old Tata Nexon EV Long Range for a 220 km Mumbai–Pune ghat trip in 42°C heat with 4 people and AC — should we promise them one-charge arrival?"* | Never uses the word "predict", yet asks about an unseen customer trip → runs TabPFN readiness & leakage checks (`energy_consumption_kWh_per_km` auto-dropped), then calls **Prior Labs TabPFN MCP** + `tabpfn-client` (`app/tabpfn_mcp.py`) for `p10–p90` range bounds and top factors. |
| **Ambiguous** | *"How much range does AC actually cost an EV in Indian summers?"* | Automatically checks historical records **and** runs a controlled TabPFN AC On vs. Off comparison. |
| **Not in dataset** | *"What will the resale value of a Tata Nexon EV be after 3 years?"* | Refuses to let an LLM guess, explains what target is missing, and tells the user which CSV columns would be needed. |

---

## Architecture & Lineage from Lesson 5 (`egargari/tabpfn-agent`)

Built directly on top of [`egargari/tabpfn-agent`](https://github.com/egargari/tabpfn-agent) (the DeepLearning.AI Lesson 5 starter):
- **Reused from `tabpfn-agent`:** [`.mcp.json`](.mcp.json) (`https://api.priorlabs.ai/mcp/server`), [`.claude/skills/tabpfn-handoff/SKILL.md`](.claude/skills/tabpfn-handoff/SKILL.md), [`scripts/baseline.py`](scripts/baseline.py), [`scripts/evaluate.py`](scripts/evaluate.py), and the `historical / current / test` split pattern ([`fetch_data.py`](fetch_data.py)).
- **Added on top (`app/` + `frontend/`):**

```mermaid
flowchart TD
    Q["User Question + Active CSV"] --> R["1. app/router.py\nGemini 2.5 Flash checks schema & target"]
    R -->|"Lookup"| L["2a. app/agent.py\nSafe pure-pandas lookup"]
    R -->|"Prediction / What-If"| G["2b. app/tabpfn_mcp.py\nReadiness Check + Leakage Guard"]
    G --> M["Prior Labs TabPFN MCP\nprepare -> fit (cached) -> predict\n+ p10/p50/p90 & feature drivers"]
    R -->|"Ambiguous"| B["Runs Lookup + TabPFN"]
    R -->|"Not in dataset"| X["Refuses honestly\nLists missing columns"]
    L --> A["3. app/agent.py\nPlain-English answer grounded in tool data"]
    M --> A
    B --> A
```

- **[`app/router.py`](app/router.py)** — classifies questions into `lookup`, `prediction`, `ambiguous`, or `cannot_predict`.
- **[`app/tabpfn_mcp.py`](app/tabpfn_mcp.py)** — checks row/column limits and target leakage, calls Prior Labs' MCP server (`prepare_train_set_upload` → `fit` → `get_fit_status` → `prepare_test_set_upload` → `predict`) with caching, computes `p10–p90` quantiles + local feature drivers, and benchmarks against `HistGradientBoosting`.
- **[`app/agent.py`](app/agent.py)** — executes safe pure-pandas lookups, extracts trip inputs from plain English, and writes grounded answers.
- **[`app/server.py`](app/server.py)** & **[`frontend/`](frontend/)** — FastAPI backend + calm React UI with an optional right-side **Flow Graph** and **Tools & Keys** drawer (Upload CSV, Benchmark & `report.md`, MCP & Skill inspector, local `.env` key setup).

---

## Quick Start

```bash
# 1. Install Python + frontend dependencies
uv sync
cd frontend && npm install && cd ..

# 2. Download the 7,291-row Indian EV dataset into data/india_ev/
uv run python fetch_data.py

# 3. Add API keys (or paste them inside the UI's Tools & Keys drawer)
cp .env.example .env

# 4. Start backend (port 8000) and UI (port 5173)
chmod +x run.sh
./run.sh
```

Open **http://localhost:5173**.

Run the test suite anytime:
```bash
uv run pytest tests/ -v
```
