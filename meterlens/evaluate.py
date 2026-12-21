"""Run the pinned course's evaluation and benchmark on the lab split."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from hosted import COURSE, HandoffError
from meter import read, score, KEY, X, TARGET


def script(name, *args):
    result = subprocess.check_output(
        [sys.executable, COURSE / "scripts" / name, *args], text=True
    )
    return json.loads(result)


def evaluate(baseline_only=False):
    data = read("data/demo.csv")
    history = data[data[TARGET] != ""]
    current = data[data[TARGET] == ""]
    trace = {}
    # Ground truth is never passed to the handoff.
    if not baseline_only:
        predictions = score(data, trace)
    truth = read("data/test.csv")
    aligned = current[KEY + X].merge(
        truth[KEY + [TARGET]], on=KEY, validate="one_to_one", how="left"
    )
    if aligned[TARGET].isna().any() or len(aligned) != len(truth):
        raise ValueError("Test data and query rows do not align.")
    out = Path("reports/lab")
    out.mkdir(parents=True, exist_ok=True)
    train_path = out / "clean_history.csv"
    truth_path = out / "clean_test.csv"
    history[X + [TARGET]].to_csv(train_path, index=False)
    aligned[X + [TARGET]].to_csv(truth_path, index=False)
    baseline = script("baseline.py", train_path, truth_path, TARGET)
    (out / "baseline.json").write_text(json.dumps(baseline, indent=2))
    print(baseline["models"])
    if baseline_only:
        return
    if not predictions[KEY].reset_index(drop=True).equals(aligned[KEY]):
        raise ValueError("Prediction order mismatch.")
    cols = [c for c in predictions if c.startswith("p_")]
    (out / "handoff.json").write_text(
        json.dumps(
            {"classes": [c[2:] for c in cols], "target": TARGET, "feature_columns": X}
        )
    )
    pred = out / "predictions.json"
    pred.write_text(json.dumps(predictions[cols].values.tolist()))
    evaluation = script("evaluate.py", truth_path, TARGET, pred)
    (out / "evaluation.json").write_text(json.dumps(evaluation, indent=2))
    print(evaluation)
    (out / "report.md").write_text(
        f"# Lab anomaly benchmark\n\n{len(history)} earlier examples, {len(current)} later profiles. "
        "Only injected anomalies are labelled. This does not measure field accuracy.\n\n"
        "| Classifier | Macro ROC AUC |\n|---|---|\n"
        f"| TabPFN via MCP | {evaluation['roc_auc_ovr']:.4f} |\n"
        f"| XGBoost | {baseline['models']['xgboost']['roc_auc_ovr']:.4f} |\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-only", action="store_true")
    try:
        evaluate(parser.parse_args().baseline_only)
    except HandoffError as e:
        sys.exit(str(e))
