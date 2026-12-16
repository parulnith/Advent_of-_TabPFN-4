# VoltYatra — Indian EV Showroom & Predictive Agent

**VoltYatra** is a simple, real-world web app for an Indian EV showroom where one assistant handles customer questions cleanly — querying the catalog when the answer is already in the table, handing off to **TabPFN** via Prior Labs' official MCP server when a real-world range prediction is needed, and refusing honestly when the dataset lacks the data.

Built directly on top of Prior Labs' [`egargari/tabpfn-agent`](https://github.com/egargari/tabpfn-agent) structure (`.mcp.json`, `.claude/skills/tabpfn-handoff/SKILL.md`, `scripts/baseline.py`, `scripts/evaluate.py`).

## How It Routes Questions (4 Paths)
1. **Lookup (`app/agent.py`)** — *"Show me all Tata and MG EVs under 20 lakh with more than 400 km certified range"* → runs a read-only DuckDB SQL query (skips TabPFN).
2. **Prediction / What-If (`app/tabpfn_mcp.py`)** — *"A buyer wants a 3-year-old Tata Nexon EV Long Range for a 220 km Mumbai–Pune ghat trip in 42°C summer heat..."* → checks row/column limits, drops target leakage (`energy_consumption_kWh_per_km`), and calls Prior Labs' **TabPFN MCP** server (`https://api.priorlabs.ai/mcp/server`) + cached `tabpfn-client` to return a `p10–p90` range window and top driving factors.
3. **Ambiguous (`app/router.py` + `app/agent.py`)** — *"Does running the AC in Indian summers really cut down EV range?"* → automatically checks historical stats AND runs a controlled TabPFN comparison.
4. **Not in dataset (`cannot_predict`)** — *"What will the resale value of a Tata Nexon EV be after 3 years?"* → refuses to guess, explains why, and tells the user which CSV columns would be needed.

## UI Highlights
- **Calm single ask bar** with 4 clickable Indian EV dealership questions and a subtle EV showroom grid below.
- **Flow Graph** button (top-right) opens a visual node-and-arrow trace showing routing probabilities, leakage checks, TabPFN MCP steps, and factor-impact bars.
- **Tools & Keys** drawer supports **Bring Your Own CSV** (any classification or regression CSV), **TabPFN vs. Gradient Boosting Benchmark** (`report.md` export), **MCP & Skill** inspection, and local `.env` API key entry.

## Quick Start
```bash
# 1. Install Python + frontend dependencies
uv sync
cd frontend && npm install && cd ..

# 2. Download the 7,291-row Indian EV dataset into data/india_ev/
uv run python fetch_data.py

# 3. Add keys (or paste them inside the UI's Tools & Keys drawer)
cp .env.example .env

# 4. Start backend (port 8000) and UI (port 5173)
chmod +x run.sh
./run.sh
```

Open **http://localhost:5173**.
