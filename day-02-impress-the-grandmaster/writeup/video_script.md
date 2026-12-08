# Demo Video Script (~3 Minutes) — Autofit Discord Bot (Free Gemini + TabPFN-4)

**Goal:** Crisp, practical walkthrough for Prior Labs' *Impress the Grandmaster* (Track B — In the Wild).  
**Tip before recording:** Have your Discord server open with 1 completed autonomous thread, 1 Review/Steered thread, and 1 `/kaggle` thread ready—or record live with `uv run python -m src.main --provider gemini --model gemini-2.5-flash` and edit out wait times.

---

## 0:00 – 0:25 | Intro: Why Discord + Free Gemini?
- **On screen:** Your Discord `#ml-models` channel (and a quick glance at the GitHub repo).
- **Say:**  
  *"Hi everyone! For the Impress the Grandmaster challenge, I built **Autofit Discord Bot**—a team workflow around unmodified Prior Labs Autofit (`autofit.session.control`) that runs **without Claude Code or an Anthropic key**, using a zero-fork shim backed by **free Google Gemini 2.5 Flash** and **TabPFN-4**. It's not meant to replace the native Claude Code plugin for deep solo IDE work—it's built for teams who want to quickly test CSVs, steer models in chat, and share clean reports without touching a terminal."*

---

## 0:25 – 0:55 | Part 1: Upload a CSV (`/autofit` — Autonomous Mode)
- **On screen:** Run `/autofit`, attach `sample_telco_train.csv` (target: `churn`). Show the bot opening a new thread and posting the **Framing Card** (auto-dropped `customer_id`, target balance, budget). Click **`🚀 Start Autofit`**.
- **Say:**  
  *"Let's start with the simplest company workflow: uploading a CSV. Before spending a single TabPFN token, the bot profiles the table, auto-drops ID and constant columns, checks for target leakage, and opens a dedicated thread. One click on **Start Autofit** launches a real background Autofit session with a single pinned Live Scoreboard—so the channel never gets spammed—and a clickable **Live Report** link."*

---

## 0:55 – 1:25 | Part 2: Review Mode (`Approve / Edit / Skip`)
- **On screen:** Switch to a thread started with **`🛡️ Start with Review Mode`** (or toggle `Review: ON` on the scoreboard). Show a proposed experiment card with its Python code diff and the **`[✅ Approve]` `[✏️ Edit]` `[⏭️ Skip]`** buttons. Click **`[✏️ Edit]`** briefly to show the modal, then **`[✅ Approve]`**.
- **Say:**  
  *"If a team wants tighter control, turning on **Review Mode** brings Autofit's approval gate straight into Discord. Before each experiment runs, the bot posts the proposed change and its code diff—you can Approve, Skip, or click Edit to type revision instructions right in a Discord popup."*

---

## 1:25 – 1:50 | Part 3: Live Steering in Thread (`steer: ...`)
- **On screen:** Inside the running thread, type `steer: Tenure is in months — try monthly_charges / tenure_months and support_tickets per month`. Show the `📨` reaction, Autofit's reply arriving in the thread, and the resulting `user_*` experiment on the scoreboard.
- **Say:**  
  *"Even better, domain experts can steer Autofit live without leaving chat. Reply `steer:` with domain knowledge—our Gemini shim runs Autofit's own `steer_hook`, so Autofit reads it after its current step, replies in the thread, and tests your idea next."*

---

## 1:50 – 2:25 | Part 4: Reports, Predictions & `/compare`
- **On screen:**
  1. Show the finished thread's inline **3-panel Visual Report Card PNG** and click through the **5 tabs** (`Overview`, `Experiments`, `Ensemble`, `Winning Diff`, `What Failed`).
  2. Click **`🌐 Open Full HTML Report`** (point out it's credited cleanly to `gemini-2.5-flash`, not Claude).
  3. Click **`📄 Download Shareable Report`** (`/summary`) and open `session-summary-*.html` briefly (show *What Helped vs. What Didn't*, *Copy Markdown*, and *Print / Save as PDF*).
  4. Show `predict` returning `predictions.csv` + **Top-5 High-Risk Alerts**, and run **`/compare <id1> <id2>`** in the main channel.
- **Say:**  
  *"Because Discord doesn't render HTML inline, finished runs post a 3-panel visual chart, a 5-tab interactive `/report` viewer, and a one-click **Open Full HTML Report** button. You can also click **Download Shareable Report** for a clean HTML and Markdown summary anyone can read or save as PDF. Drop new data with `predict` to get `predictions.csv` plus **Top-5 High-Risk Alerts**, and use `/compare` to compare two sessions side by side."*

---

## 2:25 – 2:55 | Part 5: Direct `/kaggle` (Datasets & Competitions)
- **On screen:**
  1. Show **`/kaggle`** with a **Kaggle Dataset** (`source: blastchar/telco-customer-churn`, `target: Churn`) — highlight that it bypasses Discord's 10 MB upload cap and auto-splits an **80/20 holdout** so you can type `score` or `predict` with zero file uploads.
  2. Show **`/kaggle`** with a **Kaggle Competition** (`source: playground-series-s6e12`, `target: attrition`, `max_rows: 15000`) — show the finished thread `e65765` and the 1-line `src.kaggle_submit` command generating `submission_e65765.csv`.
- **Say:**  
  *"Finally, we added `/kaggle`—something not in the original plugin. For **Kaggle Datasets**, pass `owner/dataset-slug` and the bot downloads it directly, bypassing Discord's 10 MB limit, and auto-splits an 80/20 holdout for instant `score` and `predict`. For **Kaggle Competitions** like this month's Playground Series S6E12, pass the competition slug—and once finished, one command formats a ready-to-upload `submission.csv`."*

---

## 2:55 – 3:10 | Wrap-Up
- **On screen:** GitHub repo (`day-02-impress-the-grandmaster`).
- **Say:**  
  *"Everything—including the Discord bot, the zero-fork Gemini port, sample reports, and full write-up—is reproducible in three commands from the GitHub repo. Thanks for watching!"*
