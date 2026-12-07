# Autofit Discord Bot (Free Gemini + TabPFN-4)

> Submission for Prior Labs' **Impress the Grandmaster** challenge (**Track B — In the Wild**: Discord Bot + LLM Provider Port).

Run **Prior Labs Autofit** directly from a Discord server—**without opening Claude Code or needing an Anthropic API key**. Drop a CSV (or pull a dataset straight from Kaggle), watch live experiments in a dedicated thread, steer Autofit with plain replies, browse an interactive report or open the live HTML page in one click, and score or predict new data right in the thread.

---

## What It Does

1. **Upload a CSV (`/autofit`) or Pull from Kaggle (`/kaggle`):**
   - Profiles the table automatically, auto-drops ID/constant columns, flags likely leakage, and opens a dedicated Discord thread.
   - `/kaggle` pulls Kaggle datasets (`owner/slug`) or competitions (`competition-slug`) directly—bypassing Discord's 10 MB upload limit—and saves a 20% holdout split (`score`) or `test.csv` (`predict`) automatically.
2. **Live Scoreboard & One-Click Live Report:**
   - One pinned scoreboard updates automatically while Autofit runs.
   - A built-in web server powers clickable **`🌐 Live Report`** and **`🌐 Open Full HTML Report`** buttons directly inside Discord.
3. **Steer & Review in Thread:**
   - Reply `steer: <domain insight>` anywhere in the thread to guide the next experiment and see Autofit's response.
   - Optional **Review Mode** adds **`[✅ Approve]` `[✏️ Edit]` `[⏭️ Skip]`** buttons right in Discord.
4. **In-Discord Visual Report & Predictions:**
   - Posts a dark-mode **3-panel Visual Report Card PNG**, an interactive **5-tab `/report` viewer** (`Overview`, `Experiments`, `Ensemble`, `Winning Diff`, `What Failed`), and attaches Autofit's official `autofit-report-<session>.html` (see an example run in [`examples/autofit-report-021758-gemini.html`](examples/autofit-report-021758-gemini.html)).
   - Reply `predict` (or drop a CSV) → returns `predictions.csv` + **Top-5 High-Risk Alerts**.
   - Reply `score` (or drop labeled test data) → runs `autofit score` on unseen rows.
   - Run `/compare <id1> <id2>` to compare two sessions side by side.

---

## Which Autofit Interfaces Are Used

- **Python Session Controller (`autofit.session.control`):** Drives unmodified `PriorLabs/autofit` (`start`, `status`, `steer`, `approval`, `decide`, `diff`, `pause`, `resume`, `stop`, `continue_fit`, `results`, `predict`, `score`).
- **Zero-Fork LLM Port (`src/llm_agent.py`):** A drop-in `claude` CLI shim that lets unmodified `autofit` run end-to-end on **Google Gemini 2.5 Flash (free tier)**—or any OpenAI-compatible API (OpenAI, OpenRouter, Groq, Ollama, vLLM)—while keeping Autofit's own `PreToolUse`/`PostToolUse` steering hooks intact.

---

## Quick Start

### 1. Create a Discord Bot
1. Open the [Discord Developer Portal](https://discord.com/developers/applications) → **New Application** → **Bot** → copy the token and enable **Message Content Intent**.
2. Under **OAuth2 → URL Generator**, select `bot` + `applications.commands` with permissions to send messages, create/send in threads, manage messages, attach files, and add reactions, then invite it to your server.

### 2. Install & Configure
```bash
uv sync
cp .env.example .env
```

Fill in `.env`:
- `DISCORD_BOT_TOKEN` — from step 1 (`DISCORD_GUILD_ID` optional for instant slash-command sync)
- `TABPFN_TOKEN` — from [platform.priorlabs.ai/account/api-keys](https://platform.priorlabs.ai/account/api-keys)
- `GEMINI_API_KEY` — free from [aistudio.google.com/apikey](https://aistudio.google.com/apikey)
- *(Optional for `/kaggle`)* `KAGGLE_USERNAME` + `KAGGLE_KEY` (or `KAGGLE_API_TOKEN`)

### 3. Run
```bash
# Live Discord Bot on Free Gemini 2.5 Flash + TabPFN-4
uv run python -m src.main --provider gemini --model gemini-2.5-flash

# Preview the Discord UX locally with zero API calls
uv run python -m src.main --mock --step-interval 4

# Standalone Autofit CLI on Free Gemini (without Discord)
uv run python -m src.autofit_cli start examples/sample_telco_train.csv --target churn --max-iterations 5
```

---

## Discord Bot Trade-offs & Porting Notes

- **Discord platform limits (and how we worked around them):**
  - *4,096-character embed limit:* Long `train.py` code diffs are truncated cleanly inside Discord embeds while the full diff stays one click away via **`🌐 Open Full HTML Report`** and the attached HTML report.
  - *No inline HTML preview:* Discord forces `.html` attachments to download, so we added the inline 3-panel PNG report card, the 5-tab `/report` viewer, and the built-in Live Report web server.
  - *10 MB file upload cap:* Solved by adding `/kaggle` to pull datasets and competitions directly.
- **Claude Code plugin vs. Discord bot:**
  - The native Claude Code plugin is richer for solo terminal sessions (live TUI sidebar and free-form natural-language chat), while the Discord bot focuses on team collaboration, non-technical steering, `/kaggle` imports, and running without Claude Code.
- **Porting to Gemini without forking Autofit:**
  - Because Autofit is built as a Claude Code plugin, running it on Gemini required adapting its CLI contract (`--version`, `auth status`, `stream-json`, and `PreToolUse`/`PostToolUse` hooks) in [`src/llm_agent.py`](src/llm_agent.py), passing `via="cli"` for control commands, and adding `429` exponential backoff for Gemini free-tier rate limits.
  - We initially tested running small local Ollama models on 16 GB RAM, but quantized 7B–14B models struggled with multi-step `train.py` tool calling; switching the same OpenAI-compatible shim to free cloud **Gemini 2.5 Flash** ran cleanly end-to-end.

For full porting details, see [`writeup/PORTING_NOTES.md`](writeup/PORTING_NOTES.md) and [`writeup/video_script.md`](writeup/video_script.md).
