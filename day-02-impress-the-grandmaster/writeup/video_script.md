# Explainer Video Script (2.5–3 Minutes) — Autofit Discord Bot

**Target audience:** Philipp Singer & Prior Labs judges  
**Tone:** Crisp, practical, zero fluff — show real Autofit doing real work in a team Discord thread.

---

## 0:00 – 0:25 | The Hook & Problem
- **Visual:** Split screen — left: a messy terminal/notebook; right: a clean Discord server with a `#ml-models` channel.
- **Narration:**  
  *"Autofit is an incredible tabular modeling engine, but domain experts—product managers, ops leads, analysts—don't live in Claude Code terminals. They live in chat. So I built **Autofit Discord Bot**: a native wrapper around `autofit.session.control` that puts the entire Autofit loop—framing, live steering, experiment approval, HTML reporting, and batch scoring—inside one Discord thread."*

## 0:25 – 0:55 | Drop a CSV → Smart Framing & Guardrails
- **Visual:** Run `/autofit` in Discord, attach `train.csv`, set `target: churn`, add a short domain context note.
- **Narration:**  
  *"We drop a CSV into Discord. Before spending a cent, the bot profiles the table, infers the task and metric, auto-drops ID and constant columns, warns about potential target leakage, and opens a dedicated thread. One click on **Start Autofit**—or **Start with Review Mode**—launches a real background Autofit session."*

## 0:55 – 1:45 | Live Scoreboard, Team Steering & Approval Buttons
- **Visual:** Show the pinned Live Scoreboard embed updating automatically (Baseline → Best → Ensemble + Claude spend). Then type a reply right in the thread: `steer: tenure is in months — try monthly_charges / tenure and contract interactions`. Show the `📨` reaction, Autofit's reply arriving in the thread, and the Review Mode `[Approve] [Edit] [Skip]` card (click **Approve** or show the **Edit Modal**).
- **Narration:**  
  *"Instead of spamming the channel, one pinned scoreboard updates live. While Autofit runs, anyone on the team can reply `steer:` with domain knowledge. The bot calls `control.steer()`, streams Autofit's answer back into the thread, and highlights the resulting `user_*` experiment—here you can literally see the before-and-after jump our domain hint created. Turn on Review Mode and Autofit's approval gate becomes native Discord buttons—you can even click Edit to send revision notes."*

## 1:45 – 2:25 | Results, Official HTML Report & Model Doing Real Work
- **Visual:** Session finishes → show the Final Summary Embed (honest breakdown of what beat baseline vs. what regressed/failed), dark-mode score progression chart with Discord-steered experiments marked in green, click the attached `autofit-report-<session>.html` to show it opening cleanly in the browser. Then drag-and-drop `new_customers.csv` into the thread with `predict`, and `test.csv` with `score`.
- **Narration:**  
  *"When Autofit finishes, it posts an honest breakdown of what worked and what didn't, renders a score progression chart, and attaches Autofit's official standalone HTML report right in the thread. Then the model immediately does a real job: drop an unlabeled CSV into the thread to run `autofit predict`—you get `predictions.csv` back plus a **Top-5 High-Risk Alerts** card ready for the retention team. Drop a labeled test set with `score` and you get the held-out comparison against plain TabPFN."*

## 2:25 – 2:50 | Honest Notes & Wrap-Up
- **Visual:** Quick glance at `/compare` (Unsteered vs. Steered side-by-side) and the GitHub repo (`uv run python -m src.main --mock` for instant testing).
- **Narration:**  
  *"You can also `/compare` Unsteered vs. Steered sessions side by side, or test the entire UX in `--mock` mode with zero API spend. I also documented the exact edge cases we hit—like `host.VIA` origin validation and diff truncation—in the README. Thanks for watching!"*
