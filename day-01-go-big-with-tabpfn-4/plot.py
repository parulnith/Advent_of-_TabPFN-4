"""Generate the 3 benchmark plots from results/benchmark_results.json."""

import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

RESULTS_PATH = Path("results/benchmark_results.json")
PLOTS_DIR = Path("results/plots")

STYLES = {
    "tabpfn_4": ("TabPFN-4 (API, default)", "#2563eb", "o", "-"),
    "tabpfn_3_5": ("TabPFN-3.5 (API, default)", "#0891b2", "s", "-."),
    "xgboost_tuned": ("XGBoost (2-core CPU, hand-tuned)", "#dc2626", "v", "--"),
}


def fmt_rows(n):
    return f"{n / 1_000_000:g}M" if n >= 1_000_000 else f"{n / 1_000:g}k"


def fmt_time(s):
    return f"{s / 60:.1f}m" if s >= 120 else f"{s:.0f}s"


def make_plots():
    results = json.loads(RESULTS_PATH.read_text())
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    df = pd.DataFrame([
        {
            "model": r["model"],
            "n_train": r["n_train"],
            "accuracy": r["metrics"]["uniform_accuracy"] * 100.0,
            "rare_caught_pct": r["metrics"]["rare_macro_recall"] * 100.0,
            "total_time_s": r["total_time_s"],
        }
        for r in results
    ]).sort_values(["model", "n_train"])

    # 1. Scaling rare-attack detection and wall-clock time (100k -> 500k -> 1M -> 10M)
    sns.set_theme(style="whitegrid", font_scale=1.02)
    fig, axes = plt.subplots(1, 2, figsize=(13.2, 5.1), dpi=180)
    sizes = sorted(df["n_train"].unique())
    ticks = [fmt_rows(s) for s in sizes]

    panels = [
        ("rare_caught_pct", "A. Test Rare Recall (avg across 5 rarest)", "Test Recall (%)"),
        ("total_time_s", "B. Reported Fit + Predict Time (lower is faster)", "Time (log scale)"),
    ]
    for ax, (col, title, ylabel) in zip(axes, panels):
        for model in ["tabpfn_4", "tabpfn_3_5", "xgboost_tuned"]:
            grp = df[df["model"] == model]
            if grp.empty:
                continue
            label, color, marker, ls = STYLES[model]
            ax.plot(grp["n_train"], grp[col], label=label, color=color, marker=marker, ls=ls, lw=2.4, ms=7.5)
            for _, row in grp.iterrows():
                val = row[col]
                n = int(row["n_train"])
                txt = f"{val:.1f}%" if col == "rare_caught_pct" else fmt_time(val)
                if col == "rare_caught_pct":
                    if model == "tabpfn_4":
                        dy = 8
                    elif model == "xgboost_tuned":
                        dy = -14
                    else:
                        dy = -14 if n == 1_000_000 else 7
                else:
                    if model == "tabpfn_4":
                        dy = -15
                    elif model == "tabpfn_3_5":
                        dy = 8
                    else:
                        dy = -15
                ax.annotate(txt, (n, val), textcoords="offset points", xytext=(0, dy),
                            ha="center", fontsize=8.4, fontweight="bold", color=color)

        ax.set_xscale("log")
        ax.set_xlim(70_000, 16_000_000)
        ax.xaxis.set_minor_locator(plt.NullLocator())
        ax.xaxis.set_minor_formatter(plt.NullFormatter())
        ax.set_xticks(sizes)
        ax.set_xticklabels(ticks)
        ax.set_xlabel("Training rows")
        ax.set_ylabel(ylabel)
        ax.set_title(title, fontweight="bold")

        if col == "rare_caught_pct":
            ax.set_ylim(20, 100)
            ax.annotate("TabPFN-3.5 maxes out at 1M;\nonly TabPFN-4 scales to 10M", xy=(1_000_000, 32), xytext=(3_200_000, 32),
                        ha="center", va="center", fontsize=8.4, color="#475569",
                        bbox=dict(boxstyle="round,pad=0.35", fc="#f8fafc", ec="#cbd5e1"))
        else:
            ax.set_yscale("log")
            ax.set_ylim(8, 4200)
            ax.yaxis.set_minor_locator(plt.NullLocator())
            ax.set_yticks([15, 60, 300, 1800])
            ax.set_yticklabels(["15s", "1 min", "5 min", "30 min"])

    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=len(labels), frameon=True, bbox_to_anchor=(0.5, -0.05))
    fig.suptitle(f"CSE-CIC-IDS2018: Scaling Training Rows ({ticks[0]} to {ticks[-1]}) on Fixed 51,529-Row Test Set", fontsize=13.0, fontweight="bold", y=1.02)
    plt.tight_layout(rect=[0, 0.06, 1, 0.98])
    fig.savefig(PLOTS_DIR / "01_scaling_and_speed.png", bbox_inches="tight")
    plt.close(fig)

    # 2. Bar chart for the 3 rarest web/injection attacks (TabPFN-4 on held-out test set)
    v4_runs = sorted([r for r in results if r["model"] == "tabpfn_4"], key=lambda r: r["n_train"])
    test_totals = {"SQL Injection": 18, "Brute Force -XSS": 46, "Brute Force -Web": 123}
    focus = list(test_totals.keys())
    bar_rows = []
    for run in v4_runs:
        for cls in focus:
            rec = run["metrics"]["per_class_recall"][cls]
            tot = test_totals[cls]
            caught = int(round(rec * tot))
            bar_rows.append({
                "Attack": f"{cls}\n({tot} in test set)",
                "Training Size": f"{fmt_rows(run['n_train'])} train",
                "Caught (%)": rec * 100.0,
                "label": f"{rec * 100.0:.0f}%\n({caught}/{tot})",
            })
    bar_df = pd.DataFrame(bar_rows)

    fig, ax = plt.subplots(figsize=(10.2, 5.2), dpi=180)
    palette = ["#ef4444", "#f59e0b", "#0ea5e9", "#16a34a"][:len(v4_runs)]
    sns.barplot(data=bar_df, x="Attack", y="Caught (%)", hue="Training Size", palette=palette, ax=ax)
    ax.set_ylim(0, 118)
    ax.set_ylabel("Attacks Caught on Held-Out Test Set (%)")
    ax.set_xlabel("")
    ax.set_title("Rare Web & Injection Attacks Caught on Held-Out Test Set (TabPFN-4 default)", fontsize=12.2, fontweight="bold", pad=26)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.09), ncol=len(v4_runs), frameon=True, title=None)
    for i, container in enumerate(ax.containers):
        lbl = f"{fmt_rows(v4_runs[i]['n_train'])} train"
        sub = bar_df[bar_df["Training Size"] == lbl]
        ax.bar_label(container, labels=sub["label"].tolist(), fontsize=8.2, padding=3)
    plt.tight_layout()
    fig.savefig(PLOTS_DIR / "02_rare_attacks_by_scale.png", bbox_inches="tight")
    plt.close(fig)

    # 3. Head-to-head trained on 1M (TabPFN-3.5 max) + TabPFN-4 trained on 10M (scored on fixed 51,529-row test set)
    picks = [
        ("xgboost_tuned", 1_000_000, "XGBoost (hand-tuned)\n2-core CPU, 1M train", "#dc2626"),
        ("tabpfn_3_5", 1_000_000, "TabPFN-3.5 (default)\nAPI, 1M train (max)", "#0891b2"),
        ("tabpfn_4", 1_000_000, "TabPFN-4 (default)\nAPI, 1M train", "#60a5fa"),
        ("tabpfn_4", 10_000_000, "TabPFN-4 (default)\nAPI, 10M train", "#2563eb"),
    ]
    rows_comp, colors_comp = [], []
    for m, n, lbl, col in picks:
        sub = df[(df["model"] == m) & (df["n_train"] == n)]
        if not sub.empty:
            rows_comp.append({
                "Model": lbl,
                "Rare attacks caught (%)": sub.iloc[0]["rare_caught_pct"],
            })
            colors_comp.append(col)
    comp_df = pd.DataFrame(rows_comp)

    fig, ax = plt.subplots(figsize=(9.8, 5.0), dpi=180)
    bars = ax.bar(comp_df["Model"], comp_df["Rare attacks caught (%)"], color=colors_comp, width=0.52)
    ax.axvline(2.5, color="#94a3b8", linestyle="--", linewidth=1.3)
    ax.text(1.0, 99, "Trained on the same 1M rows", ha="center", va="top", fontsize=9.8, fontweight="bold", color="#334155")
    ax.text(3.0, 99, "Trained on 10M", ha="center", va="top", fontsize=9.8, fontweight="bold", color="#1d4ed8")
    ax.set_ylim(0, 108)
    ax.set_ylabel("Test Rare Recall (avg %)")
    ax.set_title("Held-Out Test Comparison: Trained on 1M vs 10M Rows (51,529 Test Flows, ~98.4% Acc)", fontweight="bold", pad=14)
    ax.bar_label(bars, fmt="%.1f%%", fontsize=10.5, fontweight="bold", padding=4)
    plt.tight_layout()
    fig.savefig(PLOTS_DIR / "03_model_comparison_best_scale.png", bbox_inches="tight")
    plt.close(fig)

    print("Saved 3 plots to results/plots/")


if __name__ == "__main__":
    make_plots()
