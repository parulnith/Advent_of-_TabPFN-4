# Autofit Discord Bot

Run **Prior Labs Autofit** directly inside Discord. Upload a CSV file (or pull one straight from Kaggle), watch experiments run in a thread, steer them, view reports, and get predictions—without opening a terminal.

---

## Why Discord?

The native **Claude Code plugin** is more detailed and lets you chat freely in natural language. This Discord bot is **not** meant to replace it—instead, it is a quick, lightweight way to:
- **Test a file right away** in chat without setting up a notebook or terminal.
- **Collaborate with teammates** (even non-technical ones) in a single thread per model.
- **Pull Kaggle datasets and competitions directly**, which also avoids Discord's 10 MB file upload limit.

---

## Features & Slash Commands

- **`/autofit`** — Upload a CSV file. The bot checks the columns, drops ID/constant columns, opens a new thread, and starts Autofit.
- **`/kaggle`** — Pull any **Kaggle dataset** (`owner/dataset-name`) or **Kaggle competition** (`competition-name`) directly into Discord. Datasets are automatically split 80/20 so you can score on unseen data right away.
- **Live Scoreboard & Steering** — One pinned message updates as experiments finish. Reply `steer: <your idea>` in the thread to guide the next experiment.
- **Review Mode** — Optional **Approve / Edit / Skip** buttons before each experiment runs.
- **Reports** — Click **Live Report** or **Open Full HTML Report**, browse **`/report`** directly inside Discord, or use **`/summary`** to download a clean HTML/Markdown report anyone can read.
- **Predictions & Compare** — Reply `predict` to get a predictions CSV + Top-5 highest-risk rows, reply `score` to test on held-out data, or run **`/compare`** to compare two sessions side by side.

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

# Or test the Discord buttons locally without any API keys
uv run python -m src.main --mock
```

---

## Interface Used & Sample Report

- **Autofit interface:** Python session controller (`autofit.session.control`) driving `PriorLabs/autofit`.
- **Example Autofit session report:** [`examples/autofit-report-021758-gemini.html`](examples/autofit-report-021758-gemini.html)

---

## Limitations to Know

- **Not as conversational as the Claude plugin:** In Discord, you use slash commands (`/autofit`, `/kaggle`, `/report`, `/compare`) and simple replies (`steer:`, `predict`, `score`) instead of open-ended chat.
- **Discord character limit:** Discord limits embed messages to 4,096 characters, so long code diffs are shortened in chat (the full diff is always available in the HTML report).
- **No inline HTML preview:** Discord doesn't display `.html` files directly, so the bot adds an inline chart, a clickable report link, and a tabbed `/report` view.
