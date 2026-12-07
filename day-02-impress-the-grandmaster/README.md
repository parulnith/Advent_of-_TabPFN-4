# Autofit Discord Bot (Powered by Free Gemini + TabPFN-4)

> Submission for Prior Labs' **Impress the Grandmaster** challenge (**Track B — In the Wild**: Discord Bot + LLM Provider Port).

Run **Prior Labs Autofit** directly from a Discord server—**without Claude Code or an Anthropic API key**. Drop a CSV (or pull one straight from Kaggle), watch live experiments in a dedicated thread, steer Autofit with plain replies, click through an interactive in-Discord report or open the live HTML page in one click, and score or predict new data right in the thread.

---

## What It Does

1. **Upload a CSV (`/autofit`) or Pull from Kaggle (`/kaggle`):**
   - Profiles the table automatically, auto-drops ID/constant columns, flags likely leakage, and opens a dedicated Discord thread.
   - `/kaggle` downloads Kaggle datasets (`owner/slug`) or competitions (`competition-slug`) directly—bypassing Discord's file size limit—and saves a 20% holdout split (`score`) or `test.csv` (`predict`) automatically.
2. **Live Scoreboard & One-Click Live Report:**
   - One pinned scoreboard updates automatically (`Baseline → Best → Ensemble`).
   - Built-in web server powers a clickable **`🌐 Live Report`** button on the scoreboard and **`🌐 Open Full HTML Report`** on the final summary.
3. **Steer & Review in Thread:**
   - Reply `steer: <domain insight>` anywhere in the thread to guide the next experiment and see Autofit's reply.
   - Optional **Review Mode** adds **`[✅ Approve]` `[✏️ Edit]` `[⏭️ Skip]`** buttons right in Discord.
4. **In-Discord Visual Report & Post-Training Predictions:**
   - Posts a dark-mode **3-panel Visual Report Card PNG** (progression curve, gain/loss vs. baseline, ensemble weights), a **5-tab interactive `/report` viewer** (`Overview`, `Experiments`, `Ensemble`, `Winning Diff`, `What Failed`), and attaches Autofit's official `autofit-report-<session>.html`.
   - Reply `predict` (or drop a CSV) → returns `predictions.csv` + **Top-5 High-Risk Alerts**.
   - Reply `score` (or drop labeled test data) → compares **Autofit vs. Plain TabPFN** on unseen rows.
   - Run `/compare <id1> <id2>` to compare Unsteered vs. Steered sessions side by side.

---

## Which Autofit Interfaces Are Used

- **Python Session Controller (`autofit.session.control`):** Drives unmodified `PriorLabs/autofit` (`start`, `status`, `steer`, `approval`, `decide`, `diff`, `pause`, `resume`, `stop`, `continue_fit`, `results`, `predict`, `score`).
- **Zero-Fork LLM Port (`src/llm_agent.py`):** A drop-in `claude` CLI shim that lets unmodified `autofit` run end-to-end on **Google Gemini 2.5 Flash (free tier)**—or any OpenAI-compatible API (OpenAI, OpenRouter, Groq, Ollama, vLLM)—while keeping Autofit's own `PreToolUse`/`PostToolUse` steering hooks intact.

---

## Quick Start

### 1. Create a Discord Bot (2 minutes)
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

# Or preview the Discord UX locally with zero API calls
uv run python -m src.main --mock --step-interval 4

# Or run the standalone Autofit CLI on Free Gemini (no Discord)
uv run python -m src.autofit_cli start examples/sample_telco_train.csv --target churn --max-iterations 5
```

---

## Live Run Results (Free Gemini 2.5 Flash + TabPFN-4)

| Session | Dataset | Baseline (TabPFN-4) | Best Single | Final Ensemble | Errors | Session Report |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `021758` | `sample_telco_train.csv` (450 rows, 8-fold CV) | `0.7392` | `0.7392` | **`0.7395`** (`+0.0003`) | `0 / 4` | [`autofit-report-021758-gemini.html`](examples/autofit-report-021758-gemini.html) |

*(Session `021758` ran end-to-end from Discord in ~2 minutes at \$0 LLM cost, and Gemini's HTML narrative passed all 11 of Autofit's strict fact checks.)*

---

## Honest Notes & Upstream Findings

- **What didn't work as well:**
  - Running small 7B–14B local Ollama models on a 16 GB laptop was unreliable for multi-step `train.py` tool calling; switching our OpenAI-compatible shim to free cloud **Gemini 2.5 Flash** immediately gave 0 failed experiments.
  - On our small synthetic `sample_telco_train.csv`, plain TabPFN-4 already sat near the Bayes ceiling (`0.7392`), so engineered domain ratios actually dipped slightly (`0.7338`). Larger, messier real-world Kaggle datasets are where feature engineering and steering shine.
  - The native **Claude Code plugin** still wins for solo terminal work (sidebar TUI and open-ended natural-language chat), while the **Discord bot** shines for team visibility, non-technical steering, `/kaggle` imports, and running without Claude Code.
- **Upstream Autofit findings:**
  - Non-Claude runs still print `"written by claude-sonnet-5-5"` on the HTML report due to hardcoded Claude allowlists in `core/agent.py` & `core/report_text.py`.
  - `session/host.py` restricts `VIA` to a closed tuple, rejecting `via="discord"` / `via="bot"`.

### Further Reading
- **Porting Details & What Had to Change:** [`writeup/PORTING_NOTES.md`](writeup/PORTING_NOTES.md)
- **Reproducible Upstream GitHub Issue Draft:** [`writeup/UPSTREAM_ISSUE.md`](writeup/UPSTREAM_ISSUE.md)
- **Explainer Video Script:** [`writeup/video_script.md`](writeup/video_script.md)
