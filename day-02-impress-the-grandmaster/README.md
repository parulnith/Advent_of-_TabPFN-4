# Autofit Discord Bot + Free Gemini / OpenAI-Compatible Port

> Built for Prior Labs' **Impress the Grandmaster** challenge (**Track B — In the Wild**: Discord Workflow **+ LLM Provider Port**).

Drop a CSV in Discord, steer **Prior Labs Autofit** live from thread replies, approve or revise proposed experiments with Discord buttons & modals, inspect Autofit's standalone HTML report, and drop new CSVs into the thread for instant predictions and **Top-5 High-Risk Action Alerts**—all running **without Claude Code** via a drop-in **Google Gemini (free tier) / OpenAI-compatible** adapter!

---

## Which Autofit Interfaces This Uses (No Fork Required!)

1. **Native Session Controller (`autofit.session.control`):**
   - `control.start(...)` — launches Autofit in a background host process with locked CV folds, auto-detected `drop_columns`, optional secondary lookup `--table` CSVs, and cost caps (`--max-cost`).
   - `control.status(..., all_experiments=True)` — powers the single pinned, auto-updating **Live Scoreboard Embed**.
   - `control.steer(..., via="cli")` — forwards `steer: <domain insight>` thread replies directly into Autofit's live steering inbox and streams Autofit's replies back into the thread.
   - `control.approval(...)` & `control.decide(...)` — brings Autofit's Review Mode into Discord as native **`[✅ Approve] [✏️ Edit (Modal)] [⏭️ Skip]`** cards.
   - `control.diff(...)`, `control.pause(...)`, `control.resume(...)`, `control.stop(...)`, `control.continue_fit(...)`, `control.results(...)`, `control.predict(...)`, `control.score(...)`, and `control.list_sessions()`.
2. **Drop-In LLM Provider Port (`src/llm_agent.py`):**
   - Runs **unmodified `PriorLabs/autofit`** on **Google Gemini API (free tier)**, **OpenAI**, **OpenRouter**, **Groq**, **Ollama**, or **vLLM (e.g., Kaggle/Colab T4/P100)** by implementing Claude Code's `stream-json` tool-calling loop (`Bash`, `Read`, `Write`, `Edit`, `Grep`, `Glob`), Autofit's `PreToolUse`/`PostToolUse` hooks (so live `steer:` works identically!), `report_text.py` single-shot summaries, and automatic `429` exponential backoff for Gemini free-tier rate limits.

---

## Features

1. **Drop CSV (`/autofit`) OR Pull Straight from Kaggle (`/kaggle`):**
   - `/autofit`: Upload a CSV (+ optional secondary `lookup_table`) — profiles rows, columns, target balance, missingness, suspected ID/constant columns (auto-dropped before baseline), and both correlation & missingness-based leakage warnings before spending a cent.
   - `/kaggle`: Pull any Kaggle dataset (`owner/slug`) or competition (`competition-slug`) directly via Kaggle API (bypassing Discord's 10 MB upload limit!), with optional `max_rows` stratified subsampling. Auto-splits 80/20 `holdout_test.csv` for datasets or keeps `test.csv` for competitions so you can type `score` or `predict` in the thread with **zero CSV uploads**!
   - Opens a dedicated Discord Thread per model.
2. **Pinned Live Scoreboard + Controls:**
   - One auto-updating pinned embed tracks Baseline → Best Single → Ensemble score, experiment progress bar, Claude spend, and latest rationale.
   - Buttons right on the scoreboard: **`[⏸️ Pause / ▶️ Resume]`**, **`[🛡️ Review: ON/OFF]`**, **`[📜 Latest Diff]`**, **`[⏹️ Stop & Finalize]`**.
3. **Collaborative Live Steering in Thread:**
   - Any teammate replies `steer: tenure is in months — try monthly_charges / tenure`.
   - The bot confirms with `📨`, streams Autofit's reply when read, and highlights the resulting `user_*` experiment and its score jump.
4. **In-Discord Interactive Visual Report + Model Doing a Real Job After Training:**
   - Because Discord cannot render `.html` inline, every completed session (or `/report [session_id]` anytime) posts a **multi-panel dark-mode Visual Report Card PNG** (score progression curve + gain/loss delta bars + ensemble weight breakdown) alongside an interactive **5-tab In-Discord Report Viewer** (**`[📋 Overview]` `[🧪 Experiments]` `[🧩 Ensemble]` `[📜 Winning Diff]` `[⚠️ What Failed]`**) — *plus* attaches Autofit's untouched official **`autofit-report-<session>.html`**.
   - Drop an unlabeled CSV into the thread (`predict` or `/predict`) → returns **`predictions.csv`** plus a **Top-5 Highest-Priority Alerts** embed.
   - Drop a labeled test CSV (`score` or `/score`) → runs `autofit score` comparing **Autofit Ensemble vs. Plain TabPFN** on unseen rows.
5. **Cross-Session Comparison (`/compare` & `/sessions`):**
   - Compare Unsteered vs. Steered runs side by side directly in Discord.
6. **Zero-Cost `--mock` Preview Mode:**
   - Test the full Discord thread UX (framing, live scoreboard, `steer:` replies, Review Mode buttons, Edit Modal, HTML report upload, `predict` alerts, `score`) without spending TabPFN or Anthropic credits.

---

## Quick Start (5 Minutes)

### 1. Prerequisites
- Python 3.11–3.13 and [`uv`](https://docs.astral.sh/uv/) `>= 0.11`
- A Discord Bot token from the [Discord Developer Portal](https://discord.com/developers/applications):
  1. Create an Application → **Bot** → reset/copy token.
  2. Under **Privileged Gateway Intents**, enable **Message Content Intent** (required for `steer:` and drag-and-drop CSV replies in threads).
  3. Under **OAuth2 → URL Generator**, select scopes `bot` + `applications.commands` and permissions: `Send Messages`, `Create Public Threads`, `Send Messages in Threads`, `Manage Messages` (for pinning scoreboard), `Attach Files`, `Add Reactions`, `Read Message History`. Invite the bot to your test server.
- For **Live Autofit runs** (not needed for `--mock` mode):
  - `TABPFN_TOKEN` from [platform.priorlabs.ai/account/api-keys](https://platform.priorlabs.ai/account/api-keys)
  - **Free Gemini API key** from [aistudio.google.com/apikey](https://aistudio.google.com/apikey) (`GEMINI_API_KEY`, default model `gemini-2.5-flash`) — **no Claude Code or Anthropic key needed!**
  - *(Optional alternative)* Any OpenAI-compatible endpoint (`AUTOFIT_LLM_BASE_URL` + `AUTOFIT_LLM_API_KEY` + `AUTOFIT_LLM_MODEL` for OpenRouter, Groq, OpenAI, vLLM on T4/P100, or Ollama) — or native Claude Code (`--provider claude`).

### 2. Install & Configure

```bash
uv sync
cp .env.example .env
# Edit .env with DISCORD_BOT_TOKEN, TABPFN_TOKEN, and GEMINI_API_KEY
```

### 3. Run the Bot (or Standalone Autofit CLI on Gemini)

**Live Discord Bot powered by Free Gemini API + TabPFN-4:**
```bash
uv run python -m src.main --provider gemini --model gemini-2.5-flash
```

**Standalone `autofit` CLI on Free Gemini API (without Discord or Claude Code):**
```bash
uv run python -m src.autofit_cli doctor
uv run python -m src.autofit_cli start examples/sample_telco_train.csv --target churn --max-iterations 5
```

**Zero-cost interactive preview (`--mock` mode — great for testing Discord UX first):**
```bash
uv run python -m src.main --mock --step-interval 4
```

### 4. Try It in Discord
1. Run `/doctor` to verify health.
2. Run `/autofit` with `dataset: examples/sample_telco_train.csv`, `target: churn`, `context: "Telco churn, one row per customer, tenure is in months"`.
3. Click **🚀 Start Autofit** (or **🛡️ Start with Review Mode** to test Approve/Edit/Skip buttons).
4. Reply inside the thread: `steer: Try monthly_charges / tenure and contract-type interactions`.
5. Once finished, open the attached `autofit-report-<session>.html`, then drop `examples/sample_telco_new.csv` into the thread with `predict` to get `predictions.csv` + Top-5 High-Risk Churn Alerts!

---

## Running Automated Tests

```bash
uv run pytest
```

---

## Showcase Results (Live Session Reports)

| Session | Dataset | LLM Backend | Baseline (TabPFN-4) | Best Single Exp | Final Ensemble | Failed Exps | Report |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `021758` *(Smoke test)* | `sample_telco_train.csv` (450 rows, 8-fold CV) | **Free Gemini 2.5 Flash** | `0.7392` | `0.7392` | **`0.7395`** (`+0.0003`) | `0 / 4` | [`autofit-report-021758-gemini.html`](examples/autofit-report-021758-gemini.html) |
| *TBD — Real Dataset (Unsteered)* | *Real showcase CSV* | **Free Gemini 2.5 Flash** | — | — | — | — | *Add after live run* |
| *TBD — Real Dataset (Discord-Steered)* | *Real showcase CSV* | **Free Gemini 2.5 Flash** | — | — | — | — | *Add after live run* |

### Deep-Dive Engineering Notes
- **Porting Autofit off Claude Code + Honest Notes on What Didn't Work:** [`writeup/PORTING_NOTES.md`](writeup/PORTING_NOTES.md)
- **Upstream Autofit Weaknesses & Reproducible GitHub Issue Draft:** [`writeup/UPSTREAM_ISSUE.md`](writeup/UPSTREAM_ISSUE.md)
- **Explainer Video Script:** [`writeup/video_script.md`](writeup/video_script.md)

---

## Honest Notes: What Worked, What Didn't & What Had to Change for Gemini

- **What worked cleanly:** `autofit.session.control` is remarkably well-structured for external wrappers—every command returns clean JSON-ready dicts, sessions run in detached host processes that survive bot restarts, and `report_dir` cleanly places the standalone HTML report where the bot can upload it straight to Discord.
- **What had to change to port Autofit off Claude Code (`src/llm_agent.py`):**
  1. **Zero-fork shim via `PATH`:** Autofit discovers Claude via `shutil.which("claude")` and communicates over a clean `stream-json` stdin/stdout protocol (`agent.py`) plus a single-shot `--output-format json` call (`report_text.py`). Prepending a generated `claude` wrapper to `PATH` lets unmodified `autofit==0.1.1` run end-to-end on Gemini without forking the package.
  2. **Re-implementing Claude Code's 6 tools + hooks:** Autofit relies on `Bash`, `Read`, `Write`, `Edit`, `Grep`, `Glob` plus two isolated hooks passed via `--settings`: `PreToolUse` (`bash_hook.py`, prepending `exec </dev/null` and capping non-experiment command timeouts) and `PostToolUse` (`steer_hook.py`, draining the live steering inbox). Wiring both hooks into our tool runner makes live Discord `steer:` replies and Review Mode work identically on Gemini.
  3. **Gemini free-tier rate-limit hardening:** Free-tier Gemini endpoints enforce tight requests-per-minute limits; `chat_completion()` adds interrupt-aware exponential backoff on HTTP `429`/`503` (respecting `Retry-After`) plus tool-output truncation (`14 KB`) so multi-experiment loops stay inside context & rate limits.
- **Gotchas / Autofit quirks discovered:**
  1. `autofit.session.host.VIA` validates command origin against a fixed tuple (`"card", "sidebar", "command", "cli", "mcp", "rule", "claude"`), so external integrations like Discord/Slack bots must pass `via="cli"` (a nice small upstream PR would allow custom/external `via` tags like `"bot"` or `"api"`).
  2. `autofit` checks `claude --version >= 2.1.328` and `claude auth status --json` inside `prerequisites.py` even when driving non-Anthropic models—native provider plugin support upstream in `agent.py` and `report_text.py` would make third-party LLM backends first-class.
  3. Discord enforces strict message/embed character limits (4,096 chars per embed description), so unified `train.py` diffs from `control.diff()` must be cleanly truncated while keeping the full diff accessible in the attached `autofit-report-<session>.html`.
