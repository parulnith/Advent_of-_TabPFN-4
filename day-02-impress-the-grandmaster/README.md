# Autofit Discord Bot

This is my *Track B* submission for Prior Labs' **Impress the Grandmaster** challenge.

I built an **Autofit Discord Bot** on top of Autofit (`autofit.session.control`) so anyone can run **Autofit** right inside Discord. You upload a CSV (or pull one straight from Kaggle), watch experiments run live in a thread, steer or approve ideas in chat, check the report, and run predictions—without leaving Discord.

---

## What's New Beyond the Original Autofit Plugin

- **Pull Kaggle datasets & competitions directly (`/kaggle`):**
  You don't have to download huge CSVs and hit Discord's 10 MB upload limit. Just give `/kaggle` a Kaggle dataset (`owner/dataset-name` or its URL) or competition name:
  - **For Kaggle datasets** (like `/kaggle source: blastchar/telco-customer-churn target: Churn`), the bot downloads the file and automatically splits it 80/20 so you can reply `score` or `predict` in the thread right away.
  - **For Kaggle competitions** (like `/kaggle source: playground-series-s6e12 target: attrition max_rows: 15000`), it pulls `train.csv` and `test.csv`, lets you cap rows with `max_rows` for quicker runs, and pairs with `src.kaggle_submit` to export a ready-to-upload `submission.csv`.
- **Compare two sessions side by side (`/compare`):** Put two runs (for example, before and after steering) next to each other in one Discord card.
- **View and share reports inside Discord (`/report`, `/summary`):** Shows a chart and 5-tab summary right in Discord, gives you a clickable link to the full interactive HTML report, and lets you download a clean HTML/Markdown summary to share with others.
- **Run with Claude, Gemini, or mock mode:** Supports `--provider claude`, `--provider gemini`, or `--mock` (lets you test the whole Discord flow without any API keys).

---

## Why Use Discord for This?

This is **not** meant to replace the Claude Code plugin—if you want open-ended natural language chat or deep terminal work, the plugin is much better.

A Discord bot is handy when you want to:
- **Test a CSV quickly** without opening a notebook or terminal.
- **Share a run with teammates** (even non-technical ones) in one clean thread where anyone can watch progress, drop domain ideas, and read a simple summary.
- **Test Kaggle datasets fast** without manually downloading and re-uploading files.

---

## Commands You Can Use

### Start a Run
- **`/autofit`** — Upload a CSV (and an optional lookup table) to open a thread and start training.
- **`/kaggle`** — Pull a Kaggle dataset or competition straight into a new thread.

### Watch, Steer & Approve Live
- **Pinned Live Scoreboard** — One message updates as experiments finish, with buttons to **Pause/Resume**, toggle **Review Mode**, view the **Latest Diff**, **Stop**, or open the **Live Report**.
- **`steer: <your idea>`** — Reply in the thread anytime to suggest what Autofit should try next.
- **Review Mode** — Pauses before each experiment to show the code diff with **Approve / Edit / Skip** buttons.

### Reports & Predictions
- **`/report`** *(or reply `report`)* — Shows a chart, 5 interactive tabs (`Overview`, `Experiments`, `Ensemble`, `Winning Diff`, `What Failed`), and an **Open Full HTML Report** button.
- **`/summary`** *(or reply `summary`)* — Gives you a clean downloadable HTML + Markdown report (with *Copy Markdown* and *Print / Save as PDF*).
- **`/diff`** — Check the code diff for any experiment.
- **`/compare`** — Compare two sessions side by side.
- **`/continue`** — Run extra experiments on a finished session.
- **`/score`** *(or reply `score`)* — Check how the model scores against plain TabPFN on a labeled test CSV.
- **`/predict`** *(or reply `predict`)* — Upload a CSV without labels to get `predictions.csv` back in chat.
- **`/sessions`** & **`/doctor`** — List recent runs and check that your keys and setup look good.

---

## How to Run It

### 1. Install
```bash
uv sync
cp .env.example .env
```

### 2. Add Your Keys to `.env`
```dotenv
DISCORD_BOT_TOKEN=...     # From Discord Developer Portal (turn on Message Content Intent)
DISCORD_GUILD_ID=...      # Optional: makes slash commands show up faster in your server
TABPFN_TOKEN=...          # From https://platform.priorlabs.ai/account/api-keys

# Pick one LLM key (Claude or Gemini):
ANTHROPIC_API_KEY=...     # For Claude (AUTOFIT_PROVIDER=claude)
# GEMINI_API_KEY=...      # Or a free Gemini key (AUTOFIT_PROVIDER=gemini)

# Optional (only needed for /kaggle):
KAGGLE_USERNAME=...
KAGGLE_KEY=...
```

### 3. Start the Bot
```bash
# Run with Claude
uv run python -m src.main --provider claude

# Or run with Gemini
uv run python -m src.main --provider gemini

# Or test locally with no API keys
uv run python -m src.main --mock
```

### 4. Use It in Discord
Open any channel your bot can see and run `/autofit` or `/kaggle`.

---

## Sample Report & Notes

- **Sample report:** [`examples/autofit-report-021758-gemini.html`](examples/autofit-report-021758-gemini.html)
- **Commands only:** Unlike the Claude plugin, you interact with slash commands and short thread replies (`steer:`, `score`, `predict`) instead of free-form chat.
- **Discord message limit:** Discord caps embed text at 4,096 characters, so long diffs are trimmed in chat—the full diff is always inside the HTML report.
