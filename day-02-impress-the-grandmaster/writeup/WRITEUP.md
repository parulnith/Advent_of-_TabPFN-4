# Putting Autofit to Work in Discord (Powered by Free Gemini + TabPFN-4)

*Write-up for Prior Labs' **Impress the Grandmaster** challenge (Track B — In the Wild).*

---

## 1. What This Project Is

**Autofit Discord Bot** wraps unmodified **Prior Labs Autofit** (`autofit.session.control`) inside a team Discord workflow—and ports Autofit's agent loop off Claude Code to **Google Gemini 2.5 Flash (free tier)** (or any OpenAI-compatible API) without forking Autofit.

From a Discord channel, anyone can:
- Drop a CSV with `/autofit`—or pull a dataset/competition directly from Kaggle with **`/kaggle`** (bypassing Discord's 10 MB upload cap).
- Watch a single pinned **Live Scoreboard** update automatically in a dedicated thread, and click **`🌐 Live Report`** to open Autofit's auto-refreshing HTML page in one click.
- Steer the modeling loop mid-run with plain replies (`steer: <domain insight>`), or turn on Review Mode for **`[✅ Approve]` `[✏️ Edit]` `[⏭️ Skip]`** buttons right in chat.
- Inspect the finished run without downloading anything via a **3-panel Visual Report Card PNG** and a **5-tab `/report` viewer** (`Overview`, `Experiments`, `Ensemble`, `Winning Diff`, `What Failed`), or click **`📄 Download Shareable Report`** (`/summary`) for a self-contained HTML (with *Copy Markdown* and *Print / Save as PDF*) and Markdown summary anyone can read.
- Put the finished model to work immediately in the same thread: reply `predict` for `predictions.csv` + **Top-5 High-Risk Alerts**, reply `score` to evaluate on unseen holdout rows, or run **`/compare`** on two sessions side by side.

---

## 2. An Honest Framing: Discord Bot vs. the Native Claude Code Plugin

**This Discord bot is deliberately *not* a full replacement for Autofit's native Claude Code plugin—and it shouldn't try to be.** The two interfaces serve different moments in a real data science workflow:

### Where the Claude Code Plugin Still Wins
- **Deep solo iteration & exploration:** Inside Claude Code, you have full local filesystem access, a live fullscreen terminal sidebar TUI, and open-ended natural-language conversation (*"inspect why column X is skewed, join these three local parquet files, then tweak the metric script"*).
- **Complex multi-file engineering:** Writing custom metric files, debugging unusual data cleaning scripts, or chaining Autofit into an existing local repo is far smoother inside a coding agent IDE/terminal.
- **Zero extra app setup:** For a solo developer who already has Claude Code, `/plugin install autofit@priorlabs` works out of the box.

### Where the Discord Bot Shines (Quick Testing & Team Workflows)
- **Fast, low-friction experimentation:** Anyone can quickly test a new table or Kaggle dataset in 30 seconds without opening a terminal, managing virtualenvs, or writing boilerplate—`/kaggle` handles download, profiling, ID/leak checks, and 80/20 holdout splitting automatically.
- **Bringing domain experts into the loop:** Product managers, analysts, and ops teammates don't live in Claude Code, but they *do* live in chat. Having one thread per model lets non-technical teammates watch progress, drop domain context (`steer: ...`), and immediately grab a **Shareable Report** (`/summary`) or **Top-5 Risk Alerts** (`predict`).
- **Workflows not in the original plugin:** Direct `/kaggle` imports, side-by-side `/compare` across sessions, automatic pre-flight missingness-as-leakage checks, Top-5 prioritized prediction alerts, and a **zero-Claude-Code / \$0 LLM port** via free Gemini 2.5 Flash.

In short: use the **Discord bot** to quickly test ideas, pull Kaggle tables, collaborate with a team, and share clean reports; drop into the **Claude Code plugin** when you need deep local IDE control and free-form natural-language data engineering.

---

## 3. How the Zero-Fork Gemini Port Works

Auditing `PriorLabs/autofit` revealed that ~95% of Autofit is pure Python + TabPFN-4; Claude Code is only invoked via `shutil.which("claude")` in `agent.py` (`stream-json` tool loop) and `report_text.py` (single-shot narrative summary).

Instead of forking Autofit, [`src/llm_agent.py`](../src/llm_agent.py) installs a scoped executable `claude` shim on `PATH` for the bot process that:
1. Speaks Autofit's `stream-json` protocol against Google Gemini's OpenAI-compatible `/v1/chat/completions` endpoint (`gemini-2.5-flash` by default—or OpenAI, OpenRouter, Groq, Ollama, or vLLM via env vars).
2. Re-implements the 6 local tools (`Bash`, `Read`, `Write`, `Edit`, `Grep`, `Glob`) and runs Autofit's own `PreToolUse` (`bash_hook.py`) and `PostToolUse` (`steer_hook.py`) hooks so live steering works identically.
3. Adds interrupt-aware `429` exponential backoff for Gemini free-tier rate limits and rewrites hardcoded `claude-sonnet-5-5` HTML report attribution so generated reports honestly credit `gemini-2.5-flash`.

---

## 4. Honest Trade-offs & What Didn't Work

- **Local 16 GB Ollama fell short:** Quantized 7B–14B local models on a 16 GB laptop struggled to reliably write bug-free multi-step `train.py` experiments. Pointing the exact same OpenAI-compatible shim at free cloud **Gemini 2.5 Flash** immediately completed an end-to-end session (`021758`) with zero failed experiments and passed all 11 of Autofit's automated report fact checks.
- **Discord UI constraints:** Discord caps embed descriptions at 4,096 characters (so long `train.py` diffs must be trimmed in embeds while linking to the full HTML report), doesn't render `.html` files inline (solved via our inline 3-panel PNG + 5-tab `/report` + local HTTP report server), and caps free uploads at 10 MB (solved via `/kaggle`).
- **Always-on process:** Like any Discord bot, the Python process needs to stay running locally or on a small cloud worker (since TabPFN-4 and Gemini run in the cloud, the bot itself uses minimal RAM/CPU).

---

## 5. What Could Come Next

- **Natural-language chat inside Discord threads:** Routing plain messages in a thread through Gemini to trigger `steer`, `diff`, `pause`, `continue`, or answer questions directly from `status`—closing the conversational gap with the Claude Code plugin.
- **Scheduled retrain threads:** Automatically re-running `/autofit` on a weekly schedule and posting a `/compare` diff whenever fresh data arrives.
- **One-click Kaggle `submission.csv` export:** Matching `sample_submission.csv` columns automatically after `/kaggle` competition runs.
