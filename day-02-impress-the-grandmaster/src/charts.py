"""Dark-mode multi-panel visual report card charts rendered inline in Discord."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.gridspec import GridSpec  # noqa: E402

# Discord dark-mode palette
_BG_FIG = "#2B2D31"
_BG_AX = "#1E1F22"
_TEXT = "#F2F3F5"
_MUTED = "#B5BAC1"
_GRID = "#383A40"
_BLURPLE = "#5865F2"
_GREEN = "#57F287"
_GOLD = "#FEE75C"
_PINK = "#EB459E"
_RED = "#ED4245"


def _style_axis(ax: Any) -> None:
    ax.set_facecolor(_BG_AX)
    ax.tick_params(colors=_MUTED, labelsize=8.5)
    ax.grid(True, color=_GRID, linestyle="-", linewidth=0.6, alpha=0.65)
    for spine in ax.spines.values():
        spine.set_color(_GRID)


def render_progress_chart(
    status: dict[str, Any],
    output_path: str | Path,
    *,
    results: dict[str, Any] | None = None,
) -> Path | None:
    """Render a dark-mode visual report card PNG viewable directly inline in Discord.

    - Top panel: Baseline -> Experiments -> Steered -> Ensemble progression curve.
    - Bottom-left: Gain/Loss delta vs. baseline per experiment (what worked vs. what didn't).
    - Bottom-right (when ensemble weights exist): Final ensemble weight breakdown.
    """
    experiments = status.get("experiments") or status.get("recent") or []
    scored = [
        exp
        for exp in experiments
        if exp.get("score") is not None and exp.get("status") != "error"
    ]
    if not scored:
        return None

    xs = [int(exp.get("number") or idx + 1) for idx, exp in enumerate(scored)]
    ys = [float(exp["score"]) for exp in scored]
    baseline = status.get("baseline_score")
    ensemble = status.get("ensemble_score")
    metric = str(status.get("metric") or "score")
    session_id = str(status.get("session_id") or "")
    greater_is_better = bool(status.get("greater_is_better", True))

    final_model = (results or {}).get("final_model") or {}
    weights: dict[str, float] = {
        str(k): float(v)
        for k, v in (final_model.get("weights") or {}).items()
        if float(v) > 0
    }
    non_base = [e for e in scored if not e.get("setup")]
    show_bottom = baseline is not None and (len(non_base) > 0 or bool(weights))

    if show_bottom:
        fig = plt.figure(figsize=(9.6, 6.8), dpi=155)
        gs = GridSpec(2, 2 if weights else 1, height_ratios=[1.25, 1.0], hspace=0.42, wspace=0.35)
        ax_top = fig.add_subplot(gs[0, :])
        ax_delta = fig.add_subplot(gs[1, 0])
        ax_weights = fig.add_subplot(gs[1, 1]) if weights else None
    else:
        fig, ax_top = plt.subplots(figsize=(8.6, 4.0), dpi=155)
        ax_delta = None
        ax_weights = None

    fig.patch.set_facecolor(_BG_FIG)
    _style_axis(ax_top)

    # --- Top panel: Score Progression ---
    ax_top.plot(xs, ys, color=_BLURPLE, linewidth=2.1, alpha=0.88, zorder=2)

    std_x, std_y, best_x, best_y, user_x, user_y = [], [], [], [], [], []
    for x, y, exp in zip(xs, ys, scored):
        if exp.get("requested_by_user"):
            user_x.append(x)
            user_y.append(y)
        elif exp.get("new_best"):
            best_x.append(x)
            best_y.append(y)
        else:
            std_x.append(x)
            std_y.append(y)

    if std_x:
        ax_top.scatter(std_x, std_y, color=_BLURPLE, s=50, zorder=3, label="Autofit experiment")
    if best_x:
        ax_top.scatter(best_x, best_y, color=_GOLD, marker="*", s=155, zorder=4, label="New best")
    if user_x:
        ax_top.scatter(
            user_x,
            user_y,
            color=_GREEN,
            marker="D",
            s=80,
            edgecolors="#111214",
            linewidths=0.8,
            zorder=5,
            label="Steered in Discord",
        )

    if baseline is not None:
        ax_top.axhline(
            float(baseline),
            color=_MUTED,
            linestyle="--",
            linewidth=1.2,
            alpha=0.85,
            label=f"Baseline ({float(baseline):.4f})",
        )
    if ensemble is not None:
        ax_top.axhline(
            float(ensemble),
            color=_PINK,
            linestyle=":",
            linewidth=2.0,
            alpha=0.95,
            label=f"Ensemble ({float(ensemble):.4f})",
        )

    best_row = status.get("best") or {}
    if best_row.get("score") is not None and best_row.get("number") is not None:
        bx, by = int(best_row["number"]), float(best_row["score"])
        bname = str(best_row.get("name") or "best")[:24]
        ax_top.annotate(
            f"{bname} ({by:.4f})",
            xy=(bx, by),
            xytext=(0, 10),
            textcoords="offset points",
            ha="center",
            fontsize=8.2,
            color=_GOLD,
            fontweight="bold",
        )

    title_parts = [f"Autofit Report Card · Session {session_id} ({metric})"]
    if status.get("ensemble_change"):
        title_parts.append(f"Ensemble: {status['ensemble_change']}")
    elif best_row.get("change"):
        title_parts.append(f"Best: {best_row['change']}")

    ax_top.set_title("  |  ".join(title_parts), color=_TEXT, fontsize=11.5, fontweight="bold", pad=10)
    ax_top.set_xlabel("Experiment #", color=_MUTED, fontsize=9)
    ax_top.set_ylabel(metric, color=_MUTED, fontsize=9)
    ax_top.set_xticks(xs)
    legend = ax_top.legend(
        loc="best", frameon=True, facecolor=_BG_FIG, edgecolor=_GRID, fontsize=8, labelcolor=_TEXT
    )
    legend.get_frame().set_alpha(0.9)

    # --- Bottom-left panel: Delta vs Baseline ---
    if ax_delta is not None and baseline is not None:
        _style_axis(ax_delta)
        base_f = float(baseline)
        # Show up to 10 non-baseline experiments
        items = non_base[-10:]
        if items:
            labels = []
            deltas = []
            colors = []
            for e in items:
                raw_delta = float(e["score"]) - base_f
                gain = raw_delta if greater_is_better else -raw_delta
                tag = " [steer]" if e.get("requested_by_user") else ""
                labels.append(f"#{e.get('number', '?')} {str(e.get('name', ''))[:16]}{tag}")
                deltas.append(gain)
                if e.get("requested_by_user") and gain >= 0:
                    colors.append(_GREEN)
                elif gain > 0:
                    colors.append(_BLURPLE)
                else:
                    colors.append(_RED)
            y_pos = list(range(len(labels)))
            ax_delta.barh(y_pos, deltas, color=colors, alpha=0.9, height=0.62)
            ax_delta.axvline(0.0, color=_MUTED, linewidth=1.0)
            ax_delta.set_yticks(y_pos)
            ax_delta.set_yticklabels(labels, fontsize=8, color=_TEXT)
            ax_delta.invert_yaxis()
            ax_delta.set_title(
                "Gain vs. Baseline (Green/Blue = Helped · Red = Hurt)",
                color=_TEXT,
                fontsize=9.5,
                fontweight="bold",
                pad=8,
            )
            ax_delta.set_xlabel(
                f"Improvement in {metric}" if greater_is_better else f"Reduction in {metric}",
                color=_MUTED,
                fontsize=8.5,
            )

    # --- Bottom-right panel: Ensemble Weights ---
    if ax_weights is not None and weights:
        _style_axis(ax_weights)
        total_w = sum(weights.values()) or 1.0
        sorted_w = sorted(weights.items(), key=lambda kv: kv[1], reverse=True)[:8]
        w_labels = [k[:22] for k, _ in sorted_w]
        w_pcts = [100.0 * v / total_w for _, v in sorted_w]
        y_pos = list(range(len(w_labels)))
        bars = ax_weights.barh(y_pos, w_pcts, color=_PINK, alpha=0.88, height=0.62)
        ax_weights.set_yticks(y_pos)
        ax_weights.set_yticklabels(w_labels, fontsize=8, color=_TEXT)
        ax_weights.invert_yaxis()
        ax_weights.set_xlim(0, max(w_pcts) * 1.25 if w_pcts else 100)
        for bar, pct in zip(bars, w_pcts):
            ax_weights.text(
                bar.get_width() + 1.2,
                bar.get_y() + bar.get_height() / 2,
                f"{pct:.0f}%",
                va="center",
                color=_TEXT,
                fontsize=8,
                fontweight="bold",
            )
        ax_weights.set_title("Final Ensemble Weights (%)", color=_TEXT, fontsize=9.5, fontweight="bold", pad=8)
        ax_weights.set_xlabel("Share of Ensemble (%)", color=_MUTED, fontsize=8.5)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.subplots_adjust(left=0.14, right=0.96, top=0.92, bottom=0.09)
    fig.savefig(out, facecolor=_BG_FIG)
    plt.close(fig)
    return out
