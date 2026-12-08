# Autofit Discord Bot

This is my Track B submission for Prior Labs' **Impress the Grandmaster** challenge.

I built the **Autofit Discord Bot** on top of Autofit's Python session controller (`autofit.session.control`) so you can run **TabPFN-4** and **Autofit** directly inside Discord.

---

## Why Discord?

While the native **Claude Code plugin** is great for deep solo work in a terminal, a Discord bot makes it super fast to:
- **Drop a CSV and test an idea right away** without opening a notebook or terminal.
- **Collaborate with teammates** (even non-technical ones) in one thread per model.
- **Pull Kaggle datasets and competitions directly** without hitting Discord's 10 MB file upload limit.

---

## Features & Slash Commands

### 1. Starting a Session
- **`/autofit`** — Upload a CSV file (and an optional second lookup CSV). The bot profiles the table, drops ID/constant columns, warns about potential leakage, opens a dedicated thread, and gives you **Start Autofit** or **Start with Review Mode** buttons.
- **`/kaggle`** — Pull any **Kaggle dataset** (`owner/dataset-name`) or **Kaggle competition** (`competition-name`) directly into Discord—no manual download and no 10 MB upload limit. For Kaggle datasets, it automatically creates an 80/20 holdout split so you can score on unseen data right away.

### 2. Watching, Steering & Reviewing Live
- **Pinned Live Scoreboard** — One message updates automatically as experiments run, with buttons to **Pause/Resume**, toggle **Review Mode**, view the **Latest Diff**, **Stop**, or click **Live Report** to open Autofit's live page in your browser.
- **Live Steering (`steer: ...`)** — Reply `steer: <your idea>` right inside the thread to guide the next experiment.
- **Review Mode** — Pauses before each experiment with the code diff and **Approve / Edit / Skip** buttons right in Discord.

### 3. Inspecting, Comparing & Sharing Results
- **`/report`** *(or reply `report`)* — Shows an inline 3-panel chart, a clickable **Open Full HTML Report** button, and 5 interactive tabs right inside Discord (`Overview`, `Experiments`, `Ensemble`, `Winning Diff`, `What Failed`).
- **`/summary`** *(or reply `summary`)* — Downloads a clean, shareable HTML + Markdown report (with *Copy Markdown* and *Print / Save as PDF*) that anyone can read.
- **`/diff`** — Shows the code diff for any experiment.
- **`/compare`** — Compares two sessions side by side (great for unsteered vs. steered runs).
- **`/continue`** — Extends a finished session with more experiments and optional notes.

### 4. Using the Trained Model & Utilities
- **`/predict`** *(or reply `predict` with a CSV)* — Generates `predictions.csv` plus a **Top-5 High-Risk Alerts** card right in the thread.
- **`/score`** *(or reply `score` with a labeled test CSV)* — Compares the final Autofit model against plain TabPFN on unseen rows.
- **`/sessions`** & **`/doctor`** — Lists recent sessions and checks that your TabPFN and bot setup are healthy.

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

# Or test the Discord UX locally without any API keys
uv run python -m src.main --mock
```

---

## Sample Report & Honest Limitations

- **Example Autofit session report:** [`examples/autofit-report-021758-gemini.html`](examples/autofit-report-021758-gemini.html)
- **Not a full replacement for the Claude plugin:** In Discord, you use slash commands and short replies (`steer:`, `predict`, `score`) instead of open-ended natural-language chat.
- **Discord character limit:** Discord limits embed messages to 4,096 characters, so long code diffs are shortened in chat (the full diff is always available in the HTML report).
- **No inline HTML preview:** Discord doesn't display `.html` files directly, so the bot adds an inline chart, a clickable report link, and the tabbed `/report` view.
