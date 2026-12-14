"""Discord Embed builders for Autofit framing, live scoreboards, diffs, and alerts."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import discord
import pandas as pd

from src.profiler import DatasetProfile

_COLOR_BLURPLE = 0x5865F2
_COLOR_GREEN = 0x57F287
_COLOR_GOLD = 0xFEE75C
_COLOR_ORANGE = 0xE67E22
_COLOR_RED = 0xED4245
_COLOR_GRAY = 0x95A5A6

_ABS_PATH_RE = re.compile(
    r"(?:(?<=^)|(?<=[\s(\['\"`:]))((?:/(?:Users|home|tmp|var|private|opt)/|[A-Za-z]:[\\/])[^\s)\]'\"`]+)"
)


def _redact_local_paths(text: str) -> str:
    """Replace absolute local filesystem paths with just their filename."""

    def _replace(match: re.Match[str]) -> str:
        raw = match.group(1)
        trimmed = raw.rstrip(".,;:")
        suffix = raw[len(trimmed) :]
        name = Path(trimmed.replace("\\", "/")).name or "file"
        return f"`{name}`{suffix}"

    return _ABS_PATH_RE.sub(_replace, text)


def _fmt_score(val: object) -> str:
    if val is None:
        return "—"
    try:
        return f"{float(val):.4f}"
    except (TypeError, ValueError):
        return str(val)


def _progress_bar(done: int, total: int | None, width: int = 12) -> str:
    if not total or total <= 0:
        return f"`{'░' * width}` {done}/?"
    ratio = min(max(done / total, 0.0), 1.0)
    filled = round(ratio * width)
    return f"`{'█' * filled}{'░' * (width - filled)}` {done}/{total}"


def build_framing_embed(
    profile: DatasetProfile,
    *,
    metric: str,
    context: str | None,
    max_iterations: int,
    max_cost_usd: float,
    drop_columns: list[str],
    lookup_names: list[str] | None = None,
    review_mode: bool = False,
) -> discord.Embed:
    """Confirmation card shown in a new session thread before starting Autofit."""
    embed = discord.Embed(
        title=f"Ready to Run Autofit on `{profile.filename}`",
        description=(
            "Review the detected schema and guardrails below, then click **Start Autofit**."
        ),
        color=_COLOR_BLURPLE,
    )
    embed.add_field(
        name="Dataset",
        value=f"**{profile.n_rows:,}** rows × **{profile.n_cols}** columns",
        inline=True,
    )
    embed.add_field(
        name="Target & Task",
        value=f"`{profile.target}` ({profile.inferred_task})",
        inline=True,
    )
    embed.add_field(
        name="Metric & Budget",
        value=f"`{metric}` · {max_iterations} exps · cap `${max_cost_usd:.2f}`",
        inline=True,
    )
    embed.add_field(name="Target Distribution", value=profile.target_summary, inline=False)

    if context:
        embed.add_field(name="Domain Context", value=context[:500], inline=False)
    if lookup_names:
        embed.add_field(
            name="Secondary Lookup Tables",
            value=", ".join(f"`{name}`" for name in lookup_names),
            inline=False,
        )
    if drop_columns:
        embed.add_field(
            name="Auto-Dropped Columns (ID / Constant / Leakage)",
            value=", ".join(f"`{c}`" for c in drop_columns),
            inline=False,
        )
    if profile.missing_cols:
        miss_txt = ", ".join(f"`{c}` ({pct:.0%})" for c, pct in profile.missing_cols)
        embed.add_field(
            name="Missing Values (Handled Natively by TabPFN)",
            value=miss_txt,
            inline=False,
        )
    if profile.warnings:
        embed.add_field(
            name="Guardrail Warnings",
            value="\n".join(f"⚠️ {w}" for w in profile.warnings),
            inline=False,
        )

    embed.set_footer(
        text=(
            f"Review mode: {'ON (approve each experiment)' if review_mode else 'OFF (autonomous)'} "
            "· Reply `steer: <idea>` anytime once started"
        )
    )
    return embed


def build_scoreboard_embed(
    status: dict[str, Any],
    *,
    context: str | None = None,
    is_mock: bool = False,
) -> discord.Embed:
    """Single pinned embed updated live as Autofit runs experiments."""
    state = str(status.get("state") or "fitting")
    phase = str(status.get("phase") or "setup")
    paused = bool(status.get("paused"))
    pending = status.get("pending") or []
    finished = bool(status.get("finished"))

    if finished and status.get("stop_reason") == "error":
        badge, color = "❌ Ended with Error", _COLOR_RED
    elif finished:
        badge, color = "🏁 Finished", _COLOR_GREEN
    elif pending:
        badge, color = "🛡️ Waiting for Approval", _COLOR_GOLD
    elif paused:
        badge, color = "⏸️ Paused", _COLOR_ORANGE
    else:
        badge, color = f"🟢 Running ({phase})", _COLOR_BLURPLE

    sid = status.get("session_id", "?")
    metric = status.get("metric") or "score"
    target = status.get("target") or "target"
    done = int(status.get("experiments_done") or 0)
    limit = status.get("max_iterations")
    cost = float(status.get("llm_cost_usd") or 0.0)
    mock_tag = " [MOCK]" if is_mock else ""

    embed = discord.Embed(
        title=f"Autofit Session `{sid}`{mock_tag} — {badge}",
        description=f"Predicting **`{target}`** · Optimizing **`{metric}`**",
        color=color,
    )

    best = status.get("best") or {}
    baseline_val = status.get("baseline_score")
    best_val = best.get("score")
    best_delta = f" ({best['change']})" if best.get("change") else ""
    ens_val = status.get("ensemble_score")
    ens_delta = f" ({status['ensemble_change']})" if status.get("ensemble_change") else ""

    embed.add_field(
        name="Progress",
        value=_progress_bar(done, limit),
        inline=True,
    )
    embed.add_field(
        name="Scores (Base → Best → Ens)",
        value=(
            f"**{_fmt_score(baseline_val)}** → "
            f"**{_fmt_score(best_val)}**{best_delta} → "
            f"**{_fmt_score(ens_val)}**{ens_delta}"
        ),
        inline=True,
    )
    embed.add_field(
        name="Agent Spend",
        value=f"`${cost:.3f}`",
        inline=True,
    )

    # Compact experiment leaderboard (last 10)
    experiments = status.get("experiments") or status.get("recent") or []
    if experiments:
        lines = ["```text", f"  #  {'Experiment':<24} {'Score':>8}"]
        for row in experiments[-10:]:
            num = int(row.get("number") or 0)
            name = str(row.get("name") or "")[:24]
            if row.get("status") != "success":
                icon, sc = "x", "error"
            elif row.get("requested_by_user"):
                icon, sc = "u", _fmt_score(row.get("score"))
            elif row.get("new_best"):
                icon, sc = "*", _fmt_score(row.get("score"))
            else:
                icon, sc = " ", _fmt_score(row.get("score"))
            lines.append(f"{icon}{num:>2}  {name:<24} {sc:>8}")
        lines.append("```")
        lines.append("`*` new best · `u` steered from Discord · `x` failed")
        embed.add_field(name="Experiments", value="\n".join(lines), inline=False)

    last_said = (status.get("last_said") or {}).get("text")
    if last_said:
        embed.add_field(name="Latest Agent Note", value=str(last_said)[:350], inline=False)

    if status.get("last_error"):
        embed.add_field(name="Last Error", value=f"```{str(status['last_error'])[:400]}```", inline=False)

    controls = status.get("control") or {}
    review_str = "ON" if controls.get("approval") else "OFF"
    footer_extra = f" · Context: {context[:60]}" if context else ""
    embed.set_footer(
        text=f"Review: {review_str} · Reply `steer: <idea>` in this thread{footer_extra}"
    )
    return embed


def build_diff_embed(diff_payload: dict[str, Any]) -> discord.Embed:
    """Unified diff card for a single experiment."""
    exp = str(diff_payload.get("experiment") or "experiment")
    changes = diff_payload.get("changes")
    if not changes:
        return discord.Embed(
            title=f"Code Diff — `{exp}`",
            description="No `train.py` diff available (setup / baseline run).",
            color=_COLOR_GRAY,
        )
    against = changes.get("against") or "baseline"
    raw_diff = str(changes.get("diff") or "(no change to script)")
    if len(raw_diff) > 3600:
        raw_diff = raw_diff[:3600] + "\n... (truncated for Discord)"
    embed = discord.Embed(
        title=f"Code Diff — `{exp}` vs `{against}`",
        description=f"```diff\n{raw_diff}\n```",
        color=_COLOR_BLURPLE,
    )
    return embed


def build_approval_embed(pending_entry: dict[str, Any], session_id: str) -> discord.Embed:
    """Interactive review card shown when Review Mode pauses before an experiment."""
    exp = str(pending_entry.get("experiment") or "next_experiment")
    desc = str(pending_entry.get("description") or "(no description provided)")
    changes = pending_entry.get("changes") or {}
    raw_diff = str(changes.get("diff") or "")
    if len(raw_diff) > 2200:
        raw_diff = raw_diff[:2200] + "\n... (truncated)"

    body = f"**Proposal:** {desc}"
    if raw_diff:
        body += f"\n```diff\n{raw_diff}\n```"

    embed = discord.Embed(
        title=f"🛡️ Review Required (`{session_id}`) — `{exp}`",
        description=body,
        color=_COLOR_GOLD,
    )
    embed.set_footer(text="Click Approve to run, Edit to revise instructions, or Skip to discard.")
    return embed


def build_final_summary_embed(
    results: dict[str, Any], status: dict[str, Any]
) -> discord.Embed:
    """Grandmaster summary embed posted when an Autofit session finishes."""
    sid = results.get("session_id", status.get("session_id", "?"))
    metric = results.get("metric") or status.get("metric") or "score"
    baseline = results.get("baseline_score")
    best = results.get("best") or {}
    ensemble = results.get("ensemble_score")
    ens_change = results.get("ensemble_change") or ""
    greater_is_better = bool(status.get("greater_is_better", True))

    experiments = status.get("experiments") or []
    steered_exps = [e for e in experiments if e.get("requested_by_user")]
    failed_exps = [e for e in experiments if e.get("status") != "success"]
    improved_exps = []
    regressed_exps = []
    if baseline is not None:
        base_f = float(baseline)
        for e in experiments:
            if e.get("setup") or e.get("status") != "success" or e.get("score") is None:
                continue
            sc = float(e["score"])
            better = sc > base_f if greater_is_better else sc < base_f
            if better:
                improved_exps.append(e)
            else:
                regressed_exps.append(e)

    embed = discord.Embed(
        title=f"🏆 Autofit Complete — Session `{sid}`",
        description=(
            f"**{metric}:** Baseline `{_fmt_score(baseline)}` → "
            f"Best Single `{_fmt_score(best.get('score'))}` (`{best.get('name', '-')}`) → "
            f"**Ensemble `{_fmt_score(ensemble)}`** {f'({ens_change})' if ens_change else ''}"
        ),
        color=_COLOR_GREEN,
    )
    embed.add_field(
        name="Honest Experiment Breakdown",
        value=(
            f"• Total run: **{len(experiments)}**\n"
            f"• Beat baseline: **{len(improved_exps)}**\n"
            f"• Did not improve: **{len(regressed_exps)}**\n"
            f"• Failed/errored: **{len(failed_exps)}**\n"
            f"• Steered from Discord: **{len(steered_exps)}**"
        ),
        inline=True,
    )
    embed.add_field(
        name="Cost & Artifacts",
        value=(
            f"• Agent spend: **`${float(status.get('llm_cost_usd') or 0.0):.3f}`**\n"
            f"• HTML report: **attached below**\n"
            f"• Saved model: `model.pkl`"
        ),
        inline=True,
    )

    if steered_exps:
        steer_lines = [
            f"• `{e['name']}` → **{_fmt_score(e.get('score'))}**"
            for e in steered_exps[:4]
        ]
        embed.add_field(
            name="Impact of Discord Steering",
            value="\n".join(steer_lines),
            inline=False,
        )

    closing = results.get("agent_closing")
    if closing:
        embed.add_field(
            name="Agent Closing Notes",
            value=str(closing)[:800],
            inline=False,
        )

    embed.add_field(
        name="Put This Model to Work",
        value=(
            "• Drop an unlabeled CSV here with **`predict`** → get `predictions.csv` + Top-5 Risk Alerts\n"
            "• Drop a labeled test CSV here with **`score`** → compare **Autofit vs. Plain TabPFN**\n"
            "• Run `/continue` to add more experiments"
        ),
        inline=False,
    )
    return embed


def build_prediction_alert_embed(
    pred_result: dict[str, Any], pred_csv_path: str | Path, target: str
) -> discord.Embed:
    """Summary + Top-5 Highest-Risk / Highest-Predicted Action Alerts card."""
    df = pd.read_csv(pred_csv_path)
    n_rows = len(df)

    # Locate Autofit's prediction/probability column cleanly
    prob_col = next(
        (
            c
            for c in df.columns
            if "proba" in c.lower() or c.lower().startswith("prob_") or c.lower() == "probability"
        ),
        None,
    )
    pred_col = next(
        (
            c
            for c in df.columns
            if c.lower() in (f"{target.lower()}_pred", "prediction", "pred", target.lower())
        ),
        df.columns[-1],
    )
    rank_col = prob_col or pred_col

    embed = discord.Embed(
        title=f"🔮 Predictions Ready — {n_rows:,} Rows Scored",
        description=_redact_local_paths(str(pred_result.get("text") or f"Scored {n_rows:,} rows.")),
        color=_COLOR_BLURPLE,
    )

    if pd.api.types.is_numeric_dtype(df[rank_col]):
        s = df[rank_col].dropna()
        if prob_col:
            high_risk = int((s >= 0.7).sum())
            embed.add_field(
                name="Score Distribution",
                value=(
                    f"Mean prob: **`{s.mean():.3f}`** · Median: **`{s.median():.3f}`** · "
                    f"High-risk (≥ 0.70): **`{high_risk:,}`** ({high_risk / max(n_rows, 1):.1%})"
                ),
                inline=False,
            )
        else:
            embed.add_field(
                name="Prediction Distribution",
                value=(
                    f"Mean: `{s.mean():,.3g}` · Median: `{s.median():,.3g}` · "
                    f"Range: `[{s.min():,.3g}, {s.max():,.3g}]`"
                ),
                inline=False,
            )

        # Actionable Top-5 alert rows
        top5 = df.sort_values(rank_col, ascending=False).head(5)
        id_col = df.columns[0] if df.columns[0] != rank_col else None
        alert_lines = []
        for idx, row in top5.iterrows():
            label = f"`{id_col}={row[id_col]}`" if id_col else f"Row `{idx}`"
            score_val = float(row[rank_col])
            alert_lines.append(f"🚨 {label} — **`{rank_col}={score_val:.4f}`**")
        embed.add_field(
            name="Top-5 Highest-Priority Alerts",
            value="\n".join(alert_lines),
            inline=False,
        )
    else:
        counts = df[pred_col].value_counts().head(5)
        summary = "\n".join(f"• `{k}`: **{v:,}** ({v / max(n_rows, 1):.1%})" for k, v in counts.items())
        embed.add_field(name="Predicted Class Breakdown", value=summary, inline=False)

    embed.set_footer(text="Full `predictions.csv` is attached below.")
    return embed


def build_score_embed(score_result: dict[str, Any]) -> discord.Embed:
    """Held-out test comparison: Autofit Ensemble vs. Plain TabPFN."""
    metric = score_result.get("metric") or "score"
    rows = int(score_result.get("rows") or 0)
    af = score_result.get("autofit")
    tp = score_result.get("tabpfn")
    delta_str = ""
    if af is not None and tp is not None:
        diff = float(af) - float(tp)
        delta_str = f" (`{diff:+.4f}` vs plain TabPFN)"

    embed = discord.Embed(
        title=f"🧪 Held-Out Test Evaluation (`{metric}`)",
        description=f"Scored on **{rows:,}** unseen labeled rows:",
        color=_COLOR_GREEN,
    )
    embed.add_field(name="Autofit Final Model", value=f"**{_fmt_score(af)}**{delta_str}", inline=True)
    embed.add_field(name="Plain TabPFN Baseline", value=f"**{_fmt_score(tp)}**", inline=True)
    return embed


def build_compare_embed(status_a: dict[str, Any], status_b: dict[str, Any]) -> discord.Embed:
    """Side-by-side comparison of two Autofit sessions (e.g., Unsteered vs. Steered)."""
    embed = discord.Embed(
        title=f"⚖️ Session Comparison: `{status_a['session_id']}` vs `{status_b['session_id']}`",
        color=_COLOR_BLURPLE,
    )
    for label, st in (("Session A", status_a), ("Session B", status_b)):
        best = st.get("best") or {}
        steers = sum(1 for e in (st.get("experiments") or []) if e.get("requested_by_user"))
        embed.add_field(
            name=f"{label}: `{st['session_id']}` ({st.get('state', '?')})",
            value=(
                f"Metric: `{st.get('metric')}`\n"
                f"Baseline: `{_fmt_score(st.get('baseline_score'))}`\n"
                f"Best: `{_fmt_score(best.get('score'))}` ({best.get('name', '-')})\n"
                f"Ensemble: **`{_fmt_score(st.get('ensemble_score'))}`**\n"
                f"Experiments: {st.get('experiments_done', 0)} ({steers} steered)\n"
                f"Cost: `${float(st.get('llm_cost_usd') or 0.0):.3f}`"
            ),
            inline=True,
        )
    return embed


def build_report_experiments_embed(
    results: dict[str, Any], status: dict[str, Any]
) -> discord.Embed:
    """In-Discord Report Tab 2: Detailed log of every experiment, score, delta & description."""
    sid = status.get("session_id", "?")
    metric = status.get("metric") or "score"
    baseline = status.get("baseline_score")
    greater_is_better = bool(status.get("greater_is_better", True))
    experiments = status.get("experiments") or []

    lines: list[str] = []
    for e in experiments[:20]:
        num = e.get("number", "?")
        name = str(e.get("name") or "")
        desc = str(e.get("description") or "").strip().replace("\n", " ")[:95]
        if e.get("status") != "success" or e.get("score") is None:
            lines.append(f"❌ **`#{num} {name}`** — `error` · _{desc or 'failed'}_")
            continue
        sc = float(e["score"])
        delta_txt = ""
        if baseline is not None and not e.get("setup"):
            diff = sc - float(baseline)
            helped = diff > 0 if greater_is_better else diff < 0
            delta_txt = f" (`{diff:+.4f}` {'✅' if helped else '🔻'})"
        badge = (
            "👤 "
            if e.get("requested_by_user")
            else ("🏆 " if e.get("new_best") and not e.get("setup") else "📌 " if e.get("setup") else "• ")
        )
        line = f"{badge}**`#{num} {name}`** → **`{sc:.4f}`**{delta_txt}"
        if desc:
            line += f"\n↳ _{desc}_"
        lines.append(line)

    body = "\n".join(lines) or "No experiments recorded."
    if len(body) > 3900:
        body = body[:3900] + "\n… (see attached HTML report for full list)"

    embed = discord.Embed(
        title=f"🧪 Experiment Log — Session `{sid}` ({metric})",
        description=body,
        color=_COLOR_BLURPLE,
    )
    embed.set_footer(text="📌 baseline · 🏆 new best · 👤 steered from Discord · ❌ failed")
    return embed


def build_report_ensemble_embed(
    results: dict[str, Any], status: dict[str, Any]
) -> discord.Embed:
    """In-Discord Report Tab 3: Final ensemble composition, weights & post-processing."""
    sid = status.get("session_id", "?")
    metric = status.get("metric") or "score"
    final_model = results.get("final_model") or {}
    weights: dict[str, float] = final_model.get("weights") or {}
    postprocess = results.get("postprocess") or {}

    embed = discord.Embed(
        title=f"🧩 Final Model & Ensemble — Session `{sid}`",
        description=(
            f"**Kind:** `{final_model.get('kind') or ('ensemble' if weights else 'single')}` · "
            f"**Baseline:** `{_fmt_score(results.get('baseline_score'))}` → "
            f"**Final ({metric}):** **`{_fmt_score(results.get('ensemble_score') or (results.get('best') or {}).get('score'))}`**"
        ),
        color=_COLOR_GREEN,
    )

    if weights:
        total = sum(float(v) for v in weights.values()) or 1.0
        sorted_w = sorted(weights.items(), key=lambda kv: float(kv[1]), reverse=True)
        bar_lines = []
        for member, w in sorted_w[:12]:
            share = float(w) / total
            filled = round(share * 12)
            bar = "█" * filled + "░" * (12 - filled)
            bar_lines.append(f"`{bar}` **{share:5.1%}** — `{member}`")
        embed.add_field(
            name="Ensemble Member Weights",
            value="\n".join(bar_lines),
            inline=False,
        )
    else:
        best_name = (results.get("best") or {}).get("name") or final_model.get("best") or "baseline"
        embed.add_field(
            name="Selected Model",
            value=f"Single best experiment: **`{best_name}`** (no ensemble beat it on CV).",
            inline=False,
        )

    if postprocess and postprocess.get("text"):
        embed.add_field(
            name="Post-Processing",
            value=str(postprocess["text"])[:400],
            inline=False,
        )

    if results.get("load_model"):
        embed.add_field(
            name="Load Saved Model in Python",
            value=f"```python\n{results['load_model']}\n```",
            inline=False,
        )
    return embed


def build_report_failures_embed(
    results: dict[str, Any], status: dict[str, Any]
) -> discord.Embed:
    """In-Discord Report Tab 5: Honest breakdown of what didn't work."""
    sid = status.get("session_id", "?")
    metric = status.get("metric") or "score"
    baseline = status.get("baseline_score")
    greater_is_better = bool(status.get("greater_is_better", True))
    experiments = status.get("experiments") or []

    errored: list[str] = []
    regressed: list[str] = []

    for e in experiments:
        if e.get("setup"):
            continue
        num = e.get("number", "?")
        name = str(e.get("name") or "")
        desc = str(e.get("description") or "").strip().replace("\n", " ")[:110]
        if e.get("status") != "success" or e.get("score") is None:
            err = str(e.get("error") or desc or "execution error")[:140]
            errored.append(f"• **`#{num} {name}`** — `{err}`")
        elif baseline is not None:
            sc = float(e["score"])
            base_f = float(baseline)
            helped = sc > base_f if greater_is_better else sc < base_f
            if not helped:
                diff = sc - base_f
                regressed.append(
                    f"• **`#{num} {name}`** → `{sc:.4f}` (`{diff:+.4f}` vs baseline)\n  ↳ _{desc or 'no improvement'}_"
                )

    embed = discord.Embed(
        title=f"⚠️ Honest Notes: What Didn't Work — Session `{sid}`",
        description=(
            f"Experiments that failed or did not beat the plain TabPFN baseline (`{_fmt_score(baseline)}` {metric}):"
        ),
        color=_COLOR_ORANGE,
    )
    embed.add_field(
        name=f"Did Not Beat Baseline ({len(regressed)})",
        value="\n".join(regressed[:10]) or "Every successful experiment beat the baseline!",
        inline=False,
    )
    embed.add_field(
        name=f"Failed / Errored ({len(errored)})",
        value="\n".join(errored[:10]) or "Zero failed experiments.",
        inline=False,
    )
    return embed


def build_doctor_embed(doctor_payload: dict[str, Any]) -> discord.Embed:
    """Environment health check embed."""
    ok = bool(doctor_payload.get("ok"))
    checks = doctor_payload.get("checks") or []
    lines = []
    for chk in checks:
        icon = "✅" if chk.get("ok") else "❌"
        detail = _redact_local_paths(str(chk.get("detail", "")))
        line = f"{icon} {detail}"
        if not chk.get("ok") and chk.get("fix"):
            line += f"\n↳ _{_redact_local_paths(str(chk['fix']))}_"
        lines.append(line)
    embed = discord.Embed(
        title="🩺 Autofit Doctor",
        description="\n".join(lines) or _redact_local_paths(str(doctor_payload.get("text") or "")),
        color=_COLOR_GREEN if ok else _COLOR_RED,
    )
    return embed
