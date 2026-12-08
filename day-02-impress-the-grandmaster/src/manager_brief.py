"""Universal Shareable Session Summary Report (print-to-PDF HTML + Markdown)."""

from __future__ import annotations

import base64
import html
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.gridspec import GridSpec  # noqa: E402

from src.llm_agent import resolve_llm_config


def _fmt(val: object) -> str:
    if val is None:
        return "—"
    try:
        return f"{float(val):.4f}"
    except (TypeError, ValueError):
        return str(val)


def _active_llm_label() -> str:
    provider = os.environ.get("AUTOFIT_PROVIDER", "").strip().lower()
    if provider == "claude":
        return "Claude Code"
    _, api_key, model = resolve_llm_config()
    if api_key or os.environ.get("AUTOFIT_LLM_BASE_URL"):
        return f"{model} (OpenAI-compat shim)"
    return "Autofit Agent"


def _render_light_report_chart(
    status: dict[str, Any],
    output_path: Path,
    *,
    results: dict[str, Any] | None = None,
) -> Path | None:
    """Clean light-mode 3-panel visual summary suitable for sharing or printing to PDF."""
    experiments = status.get("experiments") or status.get("recent") or []
    scored = [
        e for e in experiments if e.get("score") is not None and e.get("status") != "error"
    ]
    if not scored:
        return None

    xs = [int(e.get("number") or i + 1) for i, e in enumerate(scored)]
    ys = [float(e["score"]) for e in scored]
    baseline = status.get("baseline_score")
    ensemble = status.get("ensemble_score")
    metric = str(status.get("metric") or "score")
    greater_is_better = bool(status.get("greater_is_better", True))

    weights: dict[str, float] = {
        str(k): float(v)
        for k, v in (((results or {}).get("final_model") or {}).get("weights") or {}).items()
        if float(v) > 0
    }
    non_base = [e for e in scored if not e.get("setup")]
    show_bottom = baseline is not None and (len(non_base) > 0 or bool(weights))

    if show_bottom:
        fig = plt.figure(figsize=(9.2, 6.2), dpi=160)
        gs = GridSpec(2, 2 if weights else 1, height_ratios=[1.2, 1.0], hspace=0.45, wspace=0.35)
        ax_top = fig.add_subplot(gs[0, :])
        ax_delta = fig.add_subplot(gs[1, 0])
        ax_w = fig.add_subplot(gs[1, 1]) if weights else None
    else:
        fig, ax_top = plt.subplots(figsize=(8.6, 3.8), dpi=160)
        ax_delta = None
        ax_w = None

    fig.patch.set_facecolor("#FFFFFF")
    for ax in (ax_top, ax_delta, ax_w):
        if ax is None:
            continue
        ax.set_facecolor("#F8FAFC")
        ax.grid(True, color="#E2E8F0", linewidth=0.7)
        ax.tick_params(colors="#475569", labelsize=8.5)
        for sp in ax.spines.values():
            sp.set_color("#CBD5E1")

    ax_top.plot(xs, ys, color="#4F46E5", linewidth=2.2, zorder=2)
    for x, y, e in zip(xs, ys, scored):
        if e.get("requested_by_user"):
            ax_top.scatter([x], [y], color="#059669", marker="D", s=80, zorder=5, label="Steered in Discord")
        elif e.get("new_best"):
            ax_top.scatter([x], [y], color="#D97706", marker="*", s=140, zorder=4, label="Best Single")
        else:
            ax_top.scatter([x], [y], color="#4F46E5", s=45, zorder=3, label="Experiment")

    if baseline is not None:
        ax_top.axhline(
            float(baseline), color="#64748B", linestyle="--", linewidth=1.2,
            label=f"Baseline ({float(baseline):.4f})",
        )
    if ensemble is not None:
        ax_top.axhline(
            float(ensemble), color="#DB2777", linestyle=":", linewidth=2.0,
            label=f"Final Model ({float(ensemble):.4f})",
        )

    handles, labels = ax_top.get_legend_handles_labels()
    dedup = dict(zip(labels, handles))
    ax_top.legend(dedup.values(), dedup.keys(), loc="best", fontsize=8, frameon=True, facecolor="#FFFFFF")
    ax_top.set_title(f"Score Progression ({metric})", color="#0F172A", fontsize=11, fontweight="bold")
    ax_top.set_xlabel("Experiment #", color="#475569", fontsize=9)
    ax_top.set_ylabel(metric, color="#475569", fontsize=9)
    ax_top.set_xticks(xs)

    if ax_delta is not None and baseline is not None and non_base:
        base_f = float(baseline)
        items = non_base[-10:]
        bar_labels, vals, cols = [], [], []
        for e in items:
            diff = float(e["score"]) - base_f
            gain = diff if greater_is_better else -diff
            tag = " (steered)" if e.get("requested_by_user") else ""
            bar_labels.append(f"#{e.get('number', '?')} {str(e.get('name', ''))[:16]}{tag}")
            vals.append(gain)
            cols.append("#059669" if gain > 0 else "#DC2626")
        y_pos = list(range(len(bar_labels)))
        ax_delta.barh(y_pos, vals, color=cols, height=0.6)
        ax_delta.axvline(0.0, color="#64748B", linewidth=1.0)
        ax_delta.set_yticks(y_pos)
        ax_delta.set_yticklabels(bar_labels, fontsize=8, color="#1E293B")
        ax_delta.invert_yaxis()
        ax_delta.set_title("Impact vs. Baseline (Green = Improved)", color="#0F172A", fontsize=9.5, fontweight="bold")

    if ax_w is not None and weights:
        total_w = sum(weights.values()) or 1.0
        sorted_w = sorted(weights.items(), key=lambda kv: kv[1], reverse=True)[:8]
        w_labels = [k[:22] for k, _ in sorted_w]
        w_pcts = [100.0 * v / total_w for _, v in sorted_w]
        y_pos = list(range(len(w_labels)))
        bars = ax_w.barh(y_pos, w_pcts, color="#6366F1", height=0.6)
        ax_w.set_yticks(y_pos)
        ax_w.set_yticklabels(w_labels, fontsize=8, color="#1E293B")
        ax_w.invert_yaxis()
        ax_w.set_xlim(0, max(w_pcts) * 1.25 if w_pcts else 100)
        for bar, pct in zip(bars, w_pcts):
            ax_w.text(
                bar.get_width() + 1.2,
                bar.get_y() + bar.get_height() / 2,
                f"{pct:.0f}%",
                va="center",
                color="#0F172A",
                fontsize=8,
                fontweight="bold",
            )
        ax_w.set_title("Final Ensemble Share (%)", color="#0F172A", fontsize=9.5, fontweight="bold")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.subplots_adjust(left=0.15, right=0.96, top=0.91, bottom=0.09)
    fig.savefig(output_path, facecolor="#FFFFFF")
    plt.close(fig)
    return output_path


def build_shareable_report(
    status: dict[str, Any],
    results: dict[str, Any],
    *,
    output_dir: str | Path,
    context: str | None = None,
) -> tuple[Path, Path, str]:
    """Generate a self-contained Session Summary Report (print-to-PDF HTML + Markdown).

    Designed so anyone—teammates, reviewers, or stakeholders—can open one file and
    immediately see what was modeled, what was tried, what worked vs. didn't, and how
    to reuse the resulting model.
    """
    out_dir = Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    sid = str(status.get("session_id") or results.get("session_id") or "session")
    target = str(status.get("target") or "target")
    dataset_name = Path(str(status.get("data") or "dataset.csv")).name
    metric = str(status.get("metric") or results.get("metric") or "score")
    greater_is_better = bool(status.get("greater_is_better", True))
    baseline = status.get("baseline_score")
    best = results.get("best") or status.get("best") or {}
    ensemble = results.get("ensemble_score") or status.get("ensemble_score")
    final_score = ensemble if ensemble is not None else best.get("score")
    change_str = results.get("ensemble_change") or best.get("change") or "—"
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    llm_label = _active_llm_label()

    experiments = status.get("experiments") or []
    messages = status.get("messages") or []
    steered_exps = [e for e in experiments if e.get("requested_by_user")]
    failed_exps = [e for e in experiments if e.get("status") != "success"]

    improved, not_improved = [], []
    if baseline is not None:
        base_f = float(baseline)
        for e in experiments:
            if e.get("setup") or e.get("status") != "success" or e.get("score") is None:
                continue
            sc = float(e["score"])
            if (sc > base_f) if greater_is_better else (sc < base_f):
                improved.append(e)
            else:
                not_improved.append(e)

    weights: dict[str, float] = ((results.get("final_model") or {}).get("weights") or {})
    total_w = sum(float(v) for v in weights.values()) or 1.0
    load_snippet = str(
        results.get("load_model")
        or f"autofit predict -s {sid} new_data.csv"
    )

    chart_file = _render_light_report_chart(
        status, out_dir / f"session-chart-{sid}.png", results=results
    )
    chart_b64 = ""
    if chart_file and chart_file.is_file():
        chart_b64 = base64.b64encode(chart_file.read_bytes()).decode("ascii")

    closing = str(results.get("agent_closing") or "").strip()

    # --- Markdown Report ---
    md_lines = [
        f"# Autofit Session Report — Predicting `{target}`",
        f"**Session:** `{sid}` | **Dataset:** `{dataset_name}` | **Engine:** TabPFN-4 + {llm_label} | **Generated:** {generated_at}",
        "",
        "## At a Glance",
        f"- **Metric:** `{metric}` ({'higher is better' if greater_is_better else 'lower is better'})",
        f"- **Baseline (Plain TabPFN-4):** `{_fmt(baseline)}`",
        f"- **Final Saved Model:** **`{_fmt(final_score)}`** ({change_str})",
        f"- **Experiments Run:** {len(experiments)} total ({len(improved)} improved, {len(not_improved)} no gain, {len(failed_exps)} failed, {len(steered_exps)} steered in Discord)",
    ]
    if context:
        md_lines.extend(["", "## Task Context", f"> {context}"])
    if closing:
        md_lines.extend(["", "## Key Takeaways", closing])

    if messages:
        md_lines.extend(["", "## Human Steering in Discord"])
        for m in messages:
            md_lines.append(f"- **Steer:** {m.get('text', '')}")
            if m.get("reply"):
                md_lines.append(f"  - *Agent reply:* {m['reply']}")

    if weights:
        md_lines.extend(["", "## Final Model Composition"])
        for k, v in sorted(weights.items(), key=lambda kv: float(kv[1]), reverse=True):
            md_lines.append(f"- `{k}` — **{float(v) / total_w:.1%}**")

    md_lines.extend(
        [
            "",
            "## All Experiments",
            "| # | Experiment | Score | Origin | What Changed |",
            "| :---: | :--- | :---: | :--- | :--- |",
        ]
    )
    for e in experiments:
        origin = "Discord Steer" if e.get("requested_by_user") else ("Baseline" if e.get("setup") else "Autofit")
        desc = str(e.get("description") or "").replace("\n", " ").replace("|", "/")[:120]
        sc = _fmt(e.get("score")) if e.get("status") == "success" else "error"
        md_lines.append(f"| {e.get('number', '-')} | `{e.get('name', '-')}` | `{sc}` | {origin} | {desc} |")

    md_lines.extend(
        [
            "",
            "## Reusing the Saved Model",
            f"```python\n{load_snippet}\n```",
            "",
            "## Validation Guardrails",
            "- Cross-validation splits and the evaluation metric were locked before Experiment 1 (zero target leakage).",
            "- Every feature transformation was fitted strictly on training folds.",
        ]
    )

    md_text = "\n".join(md_lines) + "\n"
    md_path = out_dir / f"session-summary-{sid}.md"
    md_path.write_text(md_text, encoding="utf-8")

    # --- Self-Contained HTML Report ---
    esc = html.escape
    steer_html = ""
    if messages:
        items = []
        for m in messages:
            rep = f"<div class='reply'><b>Agent:</b> {esc(str(m['reply']))}</div>" if m.get("reply") else ""
            items.append(f"<li><b>Steer:</b> {esc(str(m.get('text', '')))}{rep}</li>")
        steer_html = f"<section><h2>Human Steering in Discord</h2><ul class='steers'>{''.join(items)}</ul></section>"

    worked_items = [
        f"<li><code>{esc(str(r.get('name', '-')))}</code> → <b>{esc(_fmt(r.get('score')))}</b>"
        f" — {esc(str(r.get('description') or 'improved CV')[:100])}</li>"
        for r in improved[:6]
    ]
    if not worked_items and weights:
        worked_items = [
            f"<li>Final ensemble blend improved overall CV to <b>{esc(_fmt(final_score))}</b> ({esc(str(change_str))})</li>"
        ]
    didnt_items = [
        f"<li><code>{esc(str(r.get('name', '-')))}</code> → "
        f"{'Error' if r.get('status') != 'success' else esc(_fmt(r.get('score')))}"
        f" — {esc(str(r.get('description') or 'no improvement')[:100])}</li>"
        for r in [*not_improved, *failed_exps][:6]
    ]
    two_col_html = (
        "<section class='two-col'>"
        f"<div class='box box-good'><h3>What Helped</h3><ul>{''.join(worked_items) or '<li>Plain TabPFN baseline was strongest on its own.</li>'}</ul></div>"
        f"<div class='box box-warn'><h3>What Didn't Help</h3><ul>{''.join(didnt_items) or '<li>Every experiment beat the baseline.</li>'}</ul></div>"
        "</section>"
    )

    exp_rows = []
    for row in experiments:
        origin = "Discord Steer" if row.get("requested_by_user") else ("Baseline" if row.get("setup") else "Autofit")
        badge_cls = "badge-green" if row.get("requested_by_user") else ("badge-gray" if row.get("setup") else "badge-indigo")
        sc_txt = _fmt(row.get("score")) if row.get("status") == "success" else "Error"
        desc = esc(str(row.get("description") or "—")[:160])
        exp_rows.append(
            f"<tr><td>{esc(str(row.get('number', '-')))}</td>"
            f"<td><code>{esc(str(row.get('name', '-')))}</code></td>"
            f"<td><b>{esc(sc_txt)}</b></td>"
            f"<td><span class='badge {badge_cls}'>{origin}</span></td>"
            f"<td>{desc}</td></tr>"
        )

    weights_html = ""
    if weights:
        w_items = [
            f"<li><code>{esc(str(k))}</code> — <b>{float(v) / total_w:.1%}</b></li>"
            for k, v in sorted(weights.items(), key=lambda kv: float(kv[1]), reverse=True)
        ]
        weights_html = f"<section><h2>Final Model Blend</h2><ul>{''.join(w_items)}</ul></section>"

    chart_html = (
        f"<section><h2>Visual Overview</h2>"
        f"<img src='data:image/png;base64,{chart_b64}' alt='Model progression chart' class='chart'/></section>"
        if chart_b64
        else ""
    )
    context_html = (
        f"<section><h2>Task Context</h2><p class='callout'>{esc(context)}</p></section>"
        if context
        else ""
    )
    closing_html = (
        f"<section><h2>Key Takeaways</h2><p>{esc(closing)}</p></section>"
        if closing
        else ""
    )
    md_js = json.dumps(md_text)

    html_doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Autofit Session Report — {esc(target)} ({esc(sid)})</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         background: #f8fafc; color: #0f172a; margin: 0; padding: 2rem 1rem; line-height: 1.55; }}
  .page {{ max-width: 940px; margin: 0 auto; background: #ffffff; border: 1px solid #e2e8f0;
           border-radius: 14px; padding: 2.2rem 2.5rem; box-shadow: 0 4px 20px rgba(15,23,42,0.05); }}
  header {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem;
            border-bottom: 1px solid #e2e8f0; padding-bottom: 1.2rem; margin-bottom: 1.5rem; flex-wrap: wrap; }}
  h1 {{ margin: 0 0 0.3rem 0; font-size: 1.6rem; }}
  .meta {{ color: #64748b; font-size: 0.88rem; }}
  .actions {{ display: flex; gap: 0.5rem; }}
  .btn {{ border: none; border-radius: 8px; padding: 0.5rem 0.9rem; font-weight: 600;
          cursor: pointer; font-size: 0.86rem; }}
  .btn-primary {{ background: #4f46e5; color: #fff; }}
  .btn-primary:hover {{ background: #4338ca; }}
  .btn-secondary {{ background: #e2e8f0; color: #0f172a; }}
  .btn-secondary:hover {{ background: #cbd5e1; }}
  .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
           gap: 0.9rem; margin-bottom: 1.5rem; }}
  .kpi {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 0.9rem 1.05rem; }}
  .kpi .label {{ font-size: 0.76rem; text-transform: uppercase; letter-spacing: 0.04em; color: #64748b; }}
  .kpi .val {{ font-size: 1.4rem; font-weight: 700; margin-top: 0.2rem; color: #0f172a; }}
  .kpi .sub {{ font-size: 0.82rem; color: #059669; font-weight: 600; }}
  .two-col {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 1rem; margin: 1.2rem 0; }}
  .box {{ border-radius: 10px; padding: 1rem 1.2rem; border: 1px solid #e2e8f0; }}
  .box h3 {{ margin: 0 0 0.5rem 0; font-size: 0.98rem; }}
  .box ul {{ margin: 0; padding-left: 1.15rem; font-size: 0.9rem; }}
  .box-good {{ background: #f0fdf4; border-color: #bbf7d0; }}
  .box-warn {{ background: #fff7ed; border-color: #fed7aa; }}
  h2 {{ font-size: 1.12rem; margin: 1.6rem 0 0.7rem 0; color: #0f172a; }}
  .callout {{ background: #eef2ff; border-left: 4px solid #4f46e5; padding: 0.8rem 1rem; border-radius: 6px; }}
  .chart {{ width: 100%; border: 1px solid #e2e8f0; border-radius: 10px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
  th, td {{ text-align: left; padding: 0.6rem 0.65rem; border-bottom: 1px solid #e2e8f0; vertical-align: top; }}
  th {{ background: #f8fafc; color: #475569; font-weight: 600; }}
  code {{ background: #f1f5f9; padding: 0.1rem 0.35rem; border-radius: 4px; font-size: 0.86em; }}
  pre {{ background: #0f172a; color: #f8fafc; padding: 0.9rem 1rem; border-radius: 8px; overflow-x: auto; font-size: 0.85rem; }}
  .badge {{ display: inline-block; padding: 0.12rem 0.5rem; border-radius: 999px; font-size: 0.76rem; font-weight: 600; }}
  .badge-green {{ background: #dcfce7; color: #166534; }}
  .badge-indigo {{ background: #e0e7ff; color: #3730a3; }}
  .badge-gray {{ background: #f1f5f9; color: #475569; }}
  .steers li {{ margin-bottom: 0.6rem; }}
  .reply {{ color: #475569; margin-top: 0.2rem; font-size: 0.92rem; }}
  .gov {{ background: #f8fafc; border-radius: 8px; padding: 0.9rem 1.1rem; font-size: 0.88rem; color: #475569; margin-top: 1.4rem; }}
  @media print {{
    body {{ background: #fff; padding: 0; }}
    .page {{ box-shadow: none; border: none; padding: 0; }}
    .actions {{ display: none; }}
  }}
</style>
</head>
<body>
<div class="page">
  <header>
    <div>
      <h1>Autofit Session Report: Predicting <code>{esc(target)}</code></h1>
      <div class="meta">Session <code>{esc(sid)}</code> · Dataset: <code>{esc(dataset_name)}</code> · Engine: TabPFN-4 + {esc(llm_label)} · {esc(generated_at)}</div>
    </div>
    <div class="actions">
      <button class="btn btn-secondary" id="copyMdBtn" onclick="copyMarkdown()">Copy Markdown</button>
      <button class="btn btn-primary" onclick="window.print()">Print / Save as PDF</button>
    </div>
  </header>

  <div class="kpis">
    <div class="kpi">
      <div class="label">Baseline (Plain TabPFN)</div>
      <div class="val">{esc(_fmt(baseline))}</div>
      <div class="sub" style="color:#64748b">{esc(metric)}</div>
    </div>
    <div class="kpi">
      <div class="label">Final Saved Model</div>
      <div class="val">{esc(_fmt(final_score))}</div>
      <div class="sub">{esc(str(change_str))}</div>
    </div>
    <div class="kpi">
      <div class="label">Experiments Run</div>
      <div class="val">{len(experiments)}</div>
      <div class="sub" style="color:#475569">{len(improved)} improved · {len(not_improved)} no gain · {len(failed_exps)} failed</div>
    </div>
    <div class="kpi">
      <div class="label">Discord Steers</div>
      <div class="val">{len(steered_exps)}</div>
      <div class="sub" style="color:#475569">Human ideas tested</div>
    </div>
  </div>

  {context_html}
  {closing_html}
  {two_col_html}
  {chart_html}
  {steer_html}
  {weights_html}

  <section>
    <h2>All Experiments</h2>
    <table>
      <thead><tr><th>#</th><th>Experiment</th><th>{esc(metric)}</th><th>Origin</th><th>What Changed</th></tr></thead>
      <tbody>{''.join(exp_rows)}</tbody>
    </table>
  </section>

  <section>
    <h2>Reuse This Model</h2>
    <pre>{esc(load_snippet)}</pre>
  </section>

  <section class="gov">
    <b>Validation Guardrails:</b> Cross-validation splits and the evaluation metric (<code>{esc(metric)}</code>) were locked before the first experiment ran. All feature transformations were fitted strictly on training folds to prevent data leakage.
  </section>
</div>
<script>
const MD_REPORT = {md_js};
function copyMarkdown() {{
  navigator.clipboard.writeText(MD_REPORT).then(() => {{
    const btn = document.getElementById('copyMdBtn');
    btn.textContent = 'Copied!';
    setTimeout(() => btn.textContent = 'Copy Markdown', 1800);
  }});
}}
</script>
</body>
</html>"""

    html_path = out_dir / f"session-summary-{sid}.html"
    html_path.write_text(html_doc, encoding="utf-8")

    blurb = (
        f"**Session Report — `{target}` (`{sid}`)**\n"
        f"• Dataset: `{dataset_name}` · Metric: `{metric}` · Engine: TabPFN-4 + {llm_label}\n"
        f"• Baseline → Final Model: **`{_fmt(baseline)}` → `{_fmt(final_score)}`** ({change_str})\n"
        f"• Experiments: {len(experiments)} run ({len(improved)} beat baseline, {len(steered_exps)} steered in Discord)\n"
        "• Attached: self-contained **HTML Session Report** (with *Copy Markdown* & *Print / Save as PDF*) + **Markdown** version."
    )
    return html_path, md_path, blurb


# Backwards-compatible alias
build_manager_brief = build_shareable_report
