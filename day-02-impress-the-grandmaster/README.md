# Autofit Discord Bot

This is my *Track B* submission for Prior Labs' **Impress the Grandmaster** challenge.

I built an **Autofit Discord Bot** using Autofit's Python session controller (`autofit.session.control`) so you can run **Autofit** directly inside Discord. You drop a CSV (or pull one from Kaggle), watch experiments run in a thread, steer or approve them in chat, view reports without leaving Discord, and run predictions right away.

---

## What's New Beyond the Original Autofit Plugin

- **Direct Kaggle Datasets & Competitions inside Discord (`/kaggle`) — the highlight feature:**
  Instead of downloading large CSVs locally and hitting Discord's 10 MB upload limit, you can point `/kaggle` straight at any Kaggle dataset (`owner/dataset-name` or full URL) or Kaggle competition (`competition-name`):
  - **Kaggle datasets** (e.g., `/kaggle source: blastchar/telco-customer-churn target: Churn`) are downloaded directly and automatically split 80/20 so you can reply `score` or `predict` in the thread with zero file uploads.
  - **Kaggle competitions** (e.g., `/kaggle source: playground-series-s6e12 target: attrition max_rows: 15000`) pull `train.csv` and `test.csv` directly, support optional `max_rows` sampling for fast runs, and pair with `src.kaggle_submit` to format a ready-to-upload `submission.csv`.
- **Compare two sessions side by side (`/compare`):** Easily compare two runs (like before and after steering) in one Discord card.
- **Top-5 highest-risk alerts (`/predict`):** Along with the `predictions.csv` file, the bot highlights the top 5 highest-scoring rows right in the thread.
- **In-Discord report viewer & shareable summary (`/report`, `/summary`):** Adds a 5-tab report view inside Discord, a clickable link to open the live/full HTML report, and a clean downloadable HTML/Markdown summary you can share with others.
- **Run with Claude, Gemini, or mock mode:** Works with Claude (`--provider claude`), Gemini (`--provider gemini`), or `--mock` to test the Discord flow without any API keys.

---

## Why a Discord Bot Is Useful

This is **not** meant to replace the native Claude Code plugin. The plugin is much better if you want to chat freely in natural language or do deeper work in a terminal.

A Discord bot is useful when you want to:
- **Quickly test a file** right in chat without opening a notebook or terminal.
- **Work with a team** (including non-technical teammates) in one thread per model, where anyone can watch progress, share domain ideas, and read a simple summary.
- **Grab Kaggle datasets** directly for fast testing without downloading and uploading files.

---

## Slash Commands & Features

### Starting a Run
- **`/autofit`** — Upload a CSV (and an optional second lookup CSV) to open a thread and start Autofit (autonomous or with Review Mode).
- **`/kaggle`** — Pull a Kaggle dataset or competition directly into a new thread.

### Watching, Steering & Reviewing Live
- **Pinned Live Scoreboard** — One message updates as experiments finish, with buttons to **Pause/Resume**, toggle **Review Mode**, view the **Latest Diff**, **Stop**, or open the **Live Report** link.
- **`steer: <your idea>`** — Reply in the thread anytime to guide the next experiment.
- **Review Mode** — Pauses before each experiment with the code diff and **Approve / Edit / Skip** buttons.

### Reports, Predictions & Utilities
- **`/report`** *(or reply `report`)* — Inline chart, 5-tab report view (`Overview`, `Experiments`, `Ensemble`, `Winning Diff`, `What Failed`), and clickable **Open Full HTML Report** button.
- **`/summary`** *(or reply `summary`)* — Download a clean HTML + Markdown summary (with *Copy Markdown* and *Print / Save as PDF*).
- **`/diff`** — View the code diff for any experiment.
- **`/compare`** — Compare two sessions side by side.
- **`/continue`** — Run more experiments on an existing session.
- **`/predict`** *(or reply `predict`)* — Get `predictions.csv` + Top-5 highest-risk rows.
- **`/score`** *(or reply `score`)* — Test the model against plain TabPFN on a labeled test CSV.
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
- **Discord character limit:** Discord limits embed messages to 4,096 characters, so long code diffs are shortened in chat (the full diff is always in the HTML report).
