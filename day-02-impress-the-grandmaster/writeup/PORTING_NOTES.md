# Porting Prior Labs Autofit off Claude Code (Free Gemini & OpenAI-Compatible LLMs)

This note documents exactly **what had to change** to run **unmodified `PriorLabs/autofit` (`0.1.1`)** end-to-end on **Google Gemini 2.5 Flash (free tier)**—and any OpenAI-compatible provider (OpenAI, OpenRouter, Groq, Ollama, vLLM)—without a Claude Code subscription or `ANTHROPIC_API_KEY`.

---

## 1. Where Autofit Is Actually Coupled to Claude

Auditing `PriorLabs/autofit` showed that **~95% of Autofit is pure Python + TabPFN-4** (locked CV folds, baseline & portfolio runner, isolated `python run.py` experiment worker, `experiments.jsonl`, greedy forward ensemble, `model.pkl`, `report_facts.json`, and HTML report rendering).

Claude Code coupling lives in only **three spots**:

1. **Discovery & preflight checks (`src/autofit/prerequisites.py`):**
   - `resolve_claude_executable()` locates `claude` via `shutil.which("claude")`.
   - `program_version()` enforces `MIN_CLAUDE_CODE = (2, 1, 328)`.
   - `claude_auth()` invokes `claude auth status --json` and expects `{"loggedIn": true}`.
2. **The autonomous experiment loop (`src/autofit/core/agent.py`):**
   - `run_agent_loop()` spawns `claude -p --input-format stream-json --output-format stream-json` with 6 coding tools (`Bash`, `Read`, `Edit`, `Write`, `Grep`, `Glob`), passing `PreToolUse` (`bash_hook.py`) and `PostToolUse` (`steer_hook.py`) hooks via `--settings`.
   - Reads newline-delimited JSON events (`assistant`, `user`, `result`) and sends `control_request` interrupts on stop/turn-limit.
3. **The HTML report narrative writer (`src/autofit/core/report_text.py`):**
   - `claude_complete()` runs a single-shot `claude -p --output-format json --tools "" --system-prompt ...` call with `report_facts.json` on stdin, then verifies every cited number against the facts.

---

## 2. What Had to Change (Zero-Fork Architecture)

Because `autofit` resolves `claude` via `PATH`, we implemented a **zero-fork drop-in CLI shim** ([`src/llm_agent.py`](../src/llm_agent.py)) installed dynamically into `bot_data/_shim_bin/claude` and prepended to `PATH` only for the Autofit subprocess tree:

| Component | What We Built | Why It Mattered |
| :--- | :--- | :--- |
| **CLI Contract** | Handled `--version` (`2.1.330`), `auth status --json`, `--output-format json` (single-shot), and `stream-json` (multi-turn loop). | Unmodified `autofit doctor`, `autofit start`, `autofit.session.control`, and `report_text.py` all pass without patching the installed package. |
| **6 Local Tools** | Implemented `Bash`, `Read`, `Write`, `Edit`, `Grep`, and `Glob` strictly sandboxed inside the session working directory, with 14 KB output truncation. | Keeps non-Claude context windows compact and prevents stray reads outside the session folder. |
| **Autofit Hook Parity** | Parsed `--settings` to execute Autofit's own `PreToolUse` (`bash_hook.py`: `exec </dev/null` + command timeouts) and `PostToolUse` (`steer_hook.py`: drains live steering inbox). | Preserves **100% live Discord `steer:` parity** and Review Mode without re-implementing Autofit's steering state machine. |
| **Free-Tier Rate-Limit Hardening** | Added interrupt-aware exponential backoff on HTTP `429`/`503` (respecting `Retry-After`) in `chat_completion()`. | Free-tier Gemini endpoints enforce strict RPM limits; backoff prevents mid-session crashes while still honoring immediate `Stop` interrupts. |
| **Malformed Tool-Call Guardrails** | Invalid JSON arguments return an `is_error: true` `tool_result` instead of raising an exception. | Allows Gemini (or smaller open-weight models) to self-correct on the next step rather than aborting the fit. |

---

## 3. End-to-End Verification (Real Session `021758` on Free Gemini 2.5 Flash)

We ran a full live session (`021758`) triggered from Discord (`/autofit`) on `examples/sample_telco_train.csv` (450 rows, 6 features, `target=churn`, `metric=roc_auc`, 8-fold CV) using **Google Gemini 2.5 Flash (free tier)** + **Prior Labs TabPFN-4 API**:

- **Runtime:** ~2 minutes | **LLM cost:** \$0.00 (free Gemini API) | **Failed experiments:** **0 / 4**
- **Report artifact:** [`examples/autofit-report-021758-gemini.html`](../examples/autofit-report-021758-gemini.html)

| # | Experiment | 8-Fold CV ROC AUC | vs. Baseline | Ensemble Share | What Gemini Wrote |
| :---: | :--- | :---: | :---: | :---: | :--- |
| 1 | `001_baseline` | `0.7392` | baseline | **50%** | Plain TabPFN-4 |
| 2 | `002_categorical_contract_type` | `0.7388` | `-0.0004` | — | Explicit `categorical_features=["contract_type"]` |
| 3 | `003_telco_domain_features` | `0.7338` | `-0.0054` | — | Custom sklearn `TelcoFeatures` transformer (`charge_per_month`, `support_per_tenure`, `is_new_customer`) |
| 4 | `004_softmax_temp_0.8` | `0.7392` | `-0.00002` | **50%** | `softmax_temperature=0.8`, `average_before_softmax=False` |
| — | **Final Ensemble** | **`0.7395`** | **`+0.0003`** | **100%** | 50/50 blend of `001_baseline` + `004_softmax_temp_0.8` |

Notably, Gemini 2.5 Flash also wrote the **HTML report narrative** via `report_text.py` and **passed all 11 strict fact checks** (`11 numbers in the text, all found in the facts. No words that judge a difference. Every experiment in exactly one group.`).

---

## 4. Honest Notes: What Didn't Work & Practical Limitations

1. **Local Ollama on 16 GB RAM wasn't good enough for reliable coding loops:**
   We initially evaluated running Autofit locally via Ollama on a 16 GB M1 Pro, but quantized 7B–14B models struggled to reliably follow Autofit's strict `train.py` contract and multi-step tool calls. Switching to **free cloud Gemini 2.5 Flash** via the exact same OpenAI-compatible shim immediately gave **0/4 errors** with zero local RAM pressure.
2. **Toy synthetic data left almost no headroom over plain TabPFN-4:**
   On the 450-row synthetic `sample_telco_train.csv`, the underlying target was generated from a clean 5-term logistic formula. Plain TabPFN-4 (`0.7392`) already approached the Bayes ceiling, so Gemini's reasonable domain features (`TelcoFeatures`) actually *hurt* CV (`-0.0054`), and the final ensemble gained only `+0.0003`. Real, messier datasets with nonlinear interactions or timestamps are needed to show meaningful feature-engineering and steering lifts.
3. **Report model misattribution & phantom Claude cost estimates:**
   Because `autofit` validates model names against hardcoded Claude allowlists (`agent.py`, `report_text.py`), our Gemini-written HTML report still displays the pill `"written by claude-sonnet-5-5"`, and Autofit's live cost estimator applies Claude Opus list prices to Gemini tokens unless `total_cost_usd=0.0` is reported at turn end.
4. **Early stop at 4 of 5 experiments:**
   With a budget of 5 experiments, session `021758` wrapped up cleanly after 4 experiments rather than burning the 5th slot—non-Claude models occasionally emit a closing recap slightly earlier inside Autofit's nudge loop.
5. **Discord cannot render `.html` files inline:**
   Attaching `autofit-report-<session>.html` alone forced users to download the file to view it in a browser. We solved this by adding an inline 3-panel dark-mode PNG Report Card (`src/charts.py`) plus an interactive 5-tab `/report` viewer right inside Discord (`src/views.py`).
