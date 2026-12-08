# Autofit Discord Bot

This is my *Track B* submission for Prior Labs' **Impress the Grandmaster** challenge.

I built an **Autofit Discord Bot** on top of Autofit's Python session controller (`autofit.session.control`) so you can run **Autofit** directly inside Discord. You drop a CSV (or pull one from Kaggle), watch experiments run in a thread, steer or approve them in chat, view reports without leaving Discord, and run predictions right away.

---

## What's Added Beyond the Original Autofit Plugin

- **Direct Kaggle imports (`/kaggle`):** Pull Kaggle datasets (`owner/dataset-name`) or competitions directly into Discord without hitting Discord's 10 MB upload limit. Datasets are automatically split 80/20 so you can score on unseen rows right away.
- **Side-by-side session comparison (`/compare`):** Compare two Autofit runs (for example, unsteered vs. steered) directly in chat.
- **Pre-flight data checks:** Before starting a run, the bot profiles the CSV, drops obvious ID/constant columns, and warns about potential leakage.
- **In-Discord reports & shareable summaries (`/report`, `/summary`):** Because Discord doesn't render `.html` files inline, the bot adds an inline 3-panel chart, a 5-tab report view, a clickable link to the live/full HTML report, and a clean downloadable HTML/Markdown summary you can share with others.
- **Top-5 high-risk alerts on `/predict`:** Along with `predictions.csv`, the bot highlights the top 5 highest-scoring rows right in the thread.
- **Works with Claude or Gemini:** Supports native Claude (`--provider claude`) as well as Gemini (`--provider gemini`), plus a `--mock` mode to test the Discord flow without API keys.

---

## Why a Discord Bot Is Useful

This is **not** meant to replace the native Claude Code plugin—the plugin is much better if you want to chat freely in natural language or do deeper work in a terminal.

Instead, a Discord bot is useful when you want to:
- **Quickly test a file** right in chat without opening a notebook or terminal.
- **Collaborate with teammates** (including non-technical folks) in one thread per model, where anyone can watch progress, steer with domain ideas, and read a clean summary.
- **Pull public Kaggle datasets** directly for fast prototyping without downloading and uploading files.

---

## Slash Commands & Features

### Starting a Run
- **`/autofit`** — Upload a CSV (plus an optional second lookup CSV) to profile columns, open a thread, and start Autofit (autonomous or with Review Mode).
- **`/kaggle`** — Pull a Kaggle dataset or competition directly into a new thread.

### Watching, Steering & Reviewing Live
- **Pinned Live Scoreboard** — One message updates automatically as experiments run, with buttons to **Pause/Resume**, toggle **Review Mode**, view the **Latest Diff**, **Stop**, or open the **Live Report** link.
- **`steer: <your idea>`** — Reply in the thread anytime to guide the next experiment.
- **Review Mode** — Pauses before each experiment with the code diff and **Approve / Edit / Skip** buttons.

### Reports, Predictions & Utilities
- **`/report`** *(or reply `report`)* — Inline chart, 5-tab report view (`Overview`, `Experiments`, `Ensemble`, `Winning Diff`, `What Failed`), and clickable **Open Full HTML Report** button.
- **`/summary`** *(or reply `summary`)* — Download a clean HTML + Markdown session summary (with *Copy Markdown* and *Print / Save as PDF*).
- **`/diff`** — View the code diff for any experiment.
- **`/compare`** — Compare two sessions side by side.
- **`/continue`** — Run more experiments on an existing session.
- **`/predict`** *(or reply `predict`)* — Get `predictions.csv` + Top-5 highest-risk rows.
- **`/score`** *(or reply `score`)* — Evaluate the model against plain TabPFN on a labeled test CSV.
- **`/sessions`** & **`/doctor`** — List recent sessions and check setup health.

---

## How to Run It

### 1. Install
```bash
uv sync
cp .env.example .env
```

### 2. Add Your Keys to `.env`
```dotenv
DISCORD_BOT_TOKEN=...     # From Discord Developer Portal (enable Message Content Intent)
DISCORD_GUILD_ID=...      # Optional: makes slash commands appear right away
TABPFN_TOKEN=...          # From https://platform.priorlabs.ai/account/api-keys

# Choose your LLM key (Claude or Gemini):
ANTHROPIC_API_KEY=...     # If using Claude (set AUTOFIT_PROVIDER=claude)
# GEMINI_API_KEY=...      # Or use a free Gemini key (set AUTOFIT_PROVIDER=gemini)

# Optional (for /kaggle):
KAGGLE_USERNAME=...
KAGGLE_KEY=...
```

### 3. Start the Bot
```bash
# With Claude
uv run python -m src.main --provider claude

# Or with Gemini
uv run python -m src.main --provider gemini

# Or test locally without any API keys
uv run python -m src.main --mock
```

---

## Sample Report & Limitations

- **Sample Autofit session report:** [`examples/autofit-report-021758-gemini.html`](examples/autofit-report-021758-gemini.html)
- **Slash commands only:** Unlike the Claude plugin, you use slash commands and short replies (`steer:`, `predict`, `score`) instead of open-ended chat.
- **Discord character limit:** Discord caps embed descriptions at 4,096 characters, so long code diffs are shortened in chat (the full diff is always in the HTML report).
