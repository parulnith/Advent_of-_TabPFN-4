# Autofit Discord Bot (Free Gemini + TabPFN-4)

Run **Prior Labs Autofit** directly in Discord—**no Claude Code or Anthropic API key required**.

Drop a CSV (or pull one from Kaggle), watch live experiments in a thread, steer Autofit with plain replies, open the live HTML report in one click, and run predictions right in chat.

---

## What You Can Do in Discord

- **`/autofit`** — Upload a CSV (plus optional lookup table) → profiles columns, flags leaks, opens a thread, and starts Autofit.
- **`/kaggle`** — Pull any Kaggle dataset (`owner/slug`) or competition directly into Discord (no 10 MB upload limit), with automatic 80/20 holdout splitting.
- **Steer & review live** — Reply `steer: <idea>` in the thread, or turn on Review Mode for **`[Approve]` `[Edit]` `[Skip]`** buttons.
- **View & share reports** — Click **`🌐 Live Report`** / **`🌐 Open Full HTML Report`**, browse the inline 3-panel chart + 5-tab **`/report`** viewer, or click **`📄 Download Shareable Report`** (`/summary`) for a self-contained HTML + Markdown summary anyone can read, copy, or print to PDF.
- **Use the model right away** — Reply `predict` for `predictions.csv` + **Top-5 High-Risk Alerts**, reply `score` for unseen test evaluation, or run `/compare` on two sessions.

---

## Autofit Interface Used

- **`autofit.session.control`** (Python session controller driving unmodified `PriorLabs/autofit`).
- **`src/llm_agent.py`** — Zero-fork `claude` CLI shim running Autofit's agent loop on **Google Gemini 2.5 Flash (free tier)** or any OpenAI-compatible API, while keeping Autofit's own steering hooks.

---

## Quick Start

### 1. Install
```bash
uv sync
cp .env.example .env
```

### 2. Add Keys to `.env`
```dotenv
DISCORD_BOT_TOKEN=...     # Discord Developer Portal (enable Message Content Intent)
DISCORD_GUILD_ID=...      # Optional: instant slash-command sync
TABPFN_TOKEN=...          # https://platform.priorlabs.ai/account/api-keys
GEMINI_API_KEY=...        # Free: https://aistudio.google.com/apikey
KAGGLE_USERNAME=...       # Optional: for /kaggle (or KAGGLE_API_TOKEN)
KAGGLE_KEY=...
```

### 3. Run
```bash
# Live Discord bot on Free Gemini + TabPFN-4
uv run python -m src.main --provider gemini --model gemini-2.5-flash

# Local preview with zero API calls
uv run python -m src.main --mock --step-interval 4
```

---

## Sample Report & Notes

- **Example live Gemini + TabPFN-4 session report:** [`examples/autofit-report-021758-gemini.html`](examples/autofit-report-021758-gemini.html)
- **Discord trade-offs:** Discord caps embed diffs at 4,096 chars, won't render `.html` inline, and caps uploads at 10 MB—solved here with trimmed diffs + clickable Live Report links, inline PNG + 5-tab `/report`, and `/kaggle`.
- **Full write-up (including where Discord fits vs. the Claude Code plugin):** [`writeup/WRITEUP.md`](writeup/WRITEUP.md)
- **Porting details:** [`writeup/PORTING_NOTES.md`](writeup/PORTING_NOTES.md)
