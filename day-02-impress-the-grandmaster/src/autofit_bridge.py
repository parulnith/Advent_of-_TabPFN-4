"""Async-safe bridge to Prior Labs Autofit (`autofit.session.control`) + Mock backend."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

import pandas as pd


class BridgeError(RuntimeError):
    """User-facing error raised when an Autofit session operation fails."""


@dataclass
class ThreadSessionRecord:
    """Persisted mapping between a Discord thread and an Autofit session."""

    thread_id: int
    channel_id: int
    session_id: str
    data_path: str
    target: str
    metric: str | None = None
    context: str | None = None
    holdout_path: str | None = None
    test_path: str | None = None
    scoreboard_message_id: int | None = None
    last_experiment_count: int = 0
    last_phase: str | None = None
    last_state: str | None = None
    notified_pending: list[str] | None = None
    notified_answers: list[str] | None = None
    notified_finished: bool = False

    def __post_init__(self) -> None:
        if self.notified_pending is None:
            self.notified_pending = []
        if self.notified_answers is None:
            self.notified_answers = []


class ThreadSessionStore:
    """Atomic JSON store mapping Discord thread IDs to Autofit sessions."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._records: dict[int, ThreadSessionRecord] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        for tid_str, payload in (raw or {}).items():
            try:
                rec = ThreadSessionRecord(**payload)
                self._records[int(tid_str)] = rec
            except TypeError:
                continue

    def _save(self) -> None:
        payload = {str(tid): asdict(rec) for tid, rec in self._records.items()}
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def put(self, record: ThreadSessionRecord) -> None:
        self._records[record.thread_id] = record
        self._save()

    def get(self, thread_id: int) -> ThreadSessionRecord | None:
        return self._records.get(thread_id)

    def all_records(self) -> list[ThreadSessionRecord]:
        return list(self._records.values())

    def active_records(self) -> list[ThreadSessionRecord]:
        return [r for r in self._records.values() if not r.notified_finished]


class AutofitBackend(Protocol):
    """Interface shared by RealAutofitBackend and MockAutofitBackend."""

    async def doctor(self) -> dict[str, Any]: ...
    async def start(
        self,
        data: str | Path,
        *,
        target: str,
        context: str | None = None,
        approval: bool = False,
        config: dict[str, Any] | None = None,
        max_cost_usd: float | None = None,
        drop_columns: list[str] | None = None,
        tables: dict[str, str | Path] | None = None,
        report_dir: str | Path | None = None,
    ) -> dict[str, Any]: ...
    async def status(
        self, session_id: str, *, all_experiments: bool = True
    ) -> dict[str, Any]: ...
    async def diff(self, session_id: str, experiment: str | int) -> dict[str, Any]: ...
    async def steer(self, session_id: str, text: str) -> dict[str, Any]: ...
    async def approval(self, session_id: str, on: bool) -> dict[str, Any]: ...
    async def decide(
        self,
        session_id: str,
        action: str,
        text: str = "",
        experiment: str | None = None,
    ) -> dict[str, Any]: ...
    async def pause(self, session_id: str) -> dict[str, Any]: ...
    async def resume(self, session_id: str) -> dict[str, Any]: ...
    async def stop(self, session_id: str) -> dict[str, Any]: ...
    async def continue_fit(
        self, session_id: str, iterations: int | None = None, notes: list[str] | None = None
    ) -> dict[str, Any]: ...
    async def results(self, session_id: str) -> dict[str, Any]: ...
    async def predict(
        self, session_id: str, data: str | Path, *, output: str | Path | None = None
    ) -> dict[str, Any]: ...
    async def score(self, session_id: str, test: str | Path) -> dict[str, Any]: ...
    async def list_sessions(self) -> list[dict[str, Any]]: ...


class RealAutofitBackend:
    """Calls `autofit.session.control` in worker threads so Discord stays responsive."""

    def __init__(self, session_root: str | Path | None = None) -> None:
        self.session_root = Path(session_root).expanduser().resolve() if session_root else None

    async def _call(self, fn: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            return await asyncio.to_thread(fn, *args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            raise BridgeError(str(exc)) from exc

    @staticmethod
    def _control() -> Any:
        from autofit.session import control

        return control

    async def doctor(self) -> dict[str, Any]:
        ctrl = self._control()
        return await self._call(ctrl.check_setup, self.session_root, tabpfn_tokens=True)

    async def start(
        self,
        data: str | Path,
        *,
        target: str,
        context: str | None = None,
        approval: bool = False,
        config: dict[str, Any] | None = None,
        max_cost_usd: float | None = None,
        drop_columns: list[str] | None = None,
        tables: dict[str, str | Path] | None = None,
        report_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        ctrl = self._control()
        return await self._call(
            ctrl.start,
            data,
            target=target,
            context=context,
            approval=approval,
            config=config,
            max_cost_usd=max_cost_usd,
            drop_columns=drop_columns,
            tables=tables,
            session_root=self.session_root,
            report_dir=report_dir,
        )

    async def status(
        self, session_id: str, *, all_experiments: bool = True
    ) -> dict[str, Any]:
        ctrl = self._control()
        return await self._call(
            ctrl.status,
            session_id,
            all_experiments=all_experiments,
            session_root=self.session_root,
        )

    async def diff(self, session_id: str, experiment: str | int) -> dict[str, Any]:
        ctrl = self._control()
        return await self._call(
            ctrl.diff, session_id, experiment, session_root=self.session_root
        )

    async def steer(self, session_id: str, text: str) -> dict[str, Any]:
        ctrl = self._control()
        # Autofit validates `via` against host.VIA; "cli" is the supported headless origin.
        return await self._call(
            ctrl.steer, session_id, text, via="cli", session_root=self.session_root
        )

    async def approval(self, session_id: str, on: bool) -> dict[str, Any]:
        ctrl = self._control()
        return await self._call(
            ctrl.approval, session_id, on, via="cli", session_root=self.session_root
        )

    async def decide(
        self,
        session_id: str,
        action: str,
        text: str = "",
        experiment: str | None = None,
    ) -> dict[str, Any]:
        ctrl = self._control()
        return await self._call(
            ctrl.decide,
            session_id,
            action,
            text,
            experiment=experiment,
            via="cli",
            session_root=self.session_root,
        )

    async def pause(self, session_id: str) -> dict[str, Any]:
        ctrl = self._control()
        return await self._call(
            ctrl.pause, session_id, via="cli", session_root=self.session_root
        )

    async def resume(self, session_id: str) -> dict[str, Any]:
        ctrl = self._control()
        return await self._call(
            ctrl.resume, session_id, via="cli", session_root=self.session_root
        )

    async def stop(self, session_id: str) -> dict[str, Any]:
        ctrl = self._control()
        return await self._call(
            ctrl.stop, session_id, via="cli", session_root=self.session_root
        )

    async def continue_fit(
        self, session_id: str, iterations: int | None = None, notes: list[str] | None = None
    ) -> dict[str, Any]:
        ctrl = self._control()
        return await self._call(
            ctrl.continue_fit,
            session_id,
            iterations,
            notes=notes,
            session_root=self.session_root,
        )

    async def results(self, session_id: str) -> dict[str, Any]:
        ctrl = self._control()
        return await self._call(ctrl.results, session_id, session_root=self.session_root)

    async def predict(
        self, session_id: str, data: str | Path, *, output: str | Path | None = None
    ) -> dict[str, Any]:
        ctrl = self._control()
        return await self._call(
            ctrl.predict,
            session_id,
            data,
            output=output,
            session_root=self.session_root,
        )

    async def score(self, session_id: str, test: str | Path) -> dict[str, Any]:
        ctrl = self._control()
        return await self._call(
            ctrl.score, session_id, test, session_root=self.session_root
        )

    async def list_sessions(self) -> list[dict[str, Any]]:
        ctrl = self._control()
        return await self._call(ctrl.list_sessions, self.session_root)


class MockAutofitBackend:
    """Zero-cost stateful simulator matching `autofit.session.control` payloads.

    Useful for local UX testing, CI unit tests, and judge demos without API keys.
    """

    def __init__(self, work_dir: str | Path, step_interval_s: float = 4.0) -> None:
        self.work_dir = Path(work_dir)
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.step_interval_s = step_interval_s
        self._sessions: dict[str, dict[str, Any]] = {}

    def _get(self, session_id: str) -> dict[str, Any]:
        if session_id not in self._sessions:
            raise BridgeError(f"Unknown mock session: {session_id}")
        return self._sessions[session_id]

    def _advance(self, s: dict[str, Any]) -> None:
        """Progress a simulated session based on elapsed wall-clock time."""
        if s["state"] != "fitting" or s["paused"] or s["pending"]:
            return
        now = time.monotonic()
        if now - s["_last_tick"] < self.step_interval_s:
            return
        s["_last_tick"] = now

        done = len(s["experiments"])
        max_it = s["max_iterations"]
        if done >= max_it:
            self._finalize(s, stop_reason="budget")
            return

        # Pop a queued user steer first if available
        user_msg = next((m for m in s["messages"] if m["state"] == "sent"), None)
        next_num = done + 1

        if s["approval"] and done >= 1 and not s["_approved_once"]:
            exp_name = (
                f"user_discord_steer_{next_num}"
                if user_msg
                else f"domain_ratio_exp_{next_num}"
            )
            desc = (
                f"User-steered feature: {user_msg['text']}"
                if user_msg
                else "Add domain ratio & group-mean aggregation features"
            )
            s["pending"] = [
                {
                    "experiment": f"{next_num:03d}_{exp_name}",
                    "description": desc,
                    "train_py": str(self.work_dir / f"{s['session_id']}_train.py"),
                    "changes": {
                        "against": "001_baseline",
                        "diff": (
                            "--- a/train.py\n+++ b/train.py\n"
                            "@@ -12,4 +12,9 @@\n"
                            "+class DomainRatios(BaseEstimator, TransformerMixin):\n"
                            "+    def fit(self, X, y=None): return self\n"
                            "+    def transform(self, X):\n"
                            "+        out = X.copy()\n"
                            "+        out['charge_per_month'] = out.iloc[:, 0] / (out.iloc[:, 1].abs() + 1)\n"
                            "+        return out\n"
                        ),
                    },
                }
            ]
            return

        s["_approved_once"] = False
        base = s["baseline_score"]
        if user_msg:
            user_msg["state"] = "answered"
            user_msg["reply"] = (
                f"Great domain hint — testing `{user_msg['text'][:80]}` next as "
                f"`user_discord_steer_{next_num}`."
            )
            score = round(s["_best_score"] + 0.0085, 4)
            name = f"user_discord_steer_{next_num}"
            desc = f"Discord steer: {user_msg['text']}"
            req_user = True
        else:
            delta = [0.0, 0.0042, -0.0018, 0.0061, 0.0029, -0.0009, 0.0054][
                done % 7
            ]
            score = round(base + delta + 0.0012 * done, 4)
            names = [
                "baseline",
                "portfolio_quantile",
                "high_cardinality_freq",
                "tenure_charge_ratios",
                "contract_interactions",
                "target_encoding_oof",
                "tabpfn_temp_085",
            ]
            name = names[done % len(names)]
            desc = f"Mock experiment testing {name.replace('_', ' ')}"
            req_user = False

        new_best = score > s["_best_score"]
        if new_best:
            s["_best_score"] = score
        row = {
            "number": next_num,
            "name": name,
            "status": "success",
            "score": score,
            "new_best": new_best,
            "requested_by_user": req_user,
            "description": desc,
            "setup": done == 0,
        }
        s["experiments"].append(row)
        s["llm_cost_usd"] = round(s["llm_cost_usd"] + 0.06, 4)
        s["phase"] = "agent"
        s["last_said"] = {"text": f"Scored {name}: {score:.4f} ({desc})."}

        if len(s["experiments"]) >= max_it:
            self._finalize(s, stop_reason="budget")

    def _finalize(self, s: dict[str, Any], stop_reason: str) -> None:
        s["state"] = "finished"
        s["phase"] = "done"
        s["running"] = False
        s["stop_reason"] = stop_reason
        s["pending"] = []
        s["ensemble_score"] = round(s["_best_score"] + 0.0031, 4)
        report_path = Path(s["report_dir"]) / f"autofit-report-{s['session_id']}.html"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        rows_html = "".join(
            f"<tr><td>{e['number']}</td><td>{e['name']}</td><td>{e['score']:.4f}</td>"
            f"<td>{'User Steer' if e['requested_by_user'] else 'Autofit'}</td></tr>"
            for e in s["experiments"]
        )
        report_path.write_text(
            "<!doctype html><html><head><meta charset='utf-8'>"
            f"<title>Autofit Mock Report {s['session_id']}</title></head>"
            "<body style='font-family:system-ui;max-width:860px;margin:2rem auto;'>"
            f"<h1>Autofit Session {s['session_id']} (Mock Preview)</h1>"
            f"<p>Target: <b>{s['target']}</b> | Metric: <b>{s['metric']}</b> | "
            f"Baseline: <b>{s['baseline_score']:.4f}</b> | "
            f"Ensemble: <b>{s['ensemble_score']:.4f}</b></p>"
            "<table border='1' cellpadding='6' cellspacing='0'>"
            "<tr><th>#</th><th>Experiment</th><th>Score</th><th>Origin</th></tr>"
            f"{rows_html}</table></body></html>",
            encoding="utf-8",
        )
        s["report"] = str(report_path)

    async def doctor(self) -> dict[str, Any]:
        return {
            "ok": True,
            "checks": [
                {"ok": True, "detail": "Mock mode active (no Claude / TabPFN calls)", "fix": ""},
                {"ok": True, "detail": "Discord bridge healthy", "fix": ""},
            ],
            "text": "Mock Autofit backend is ready.",
        }

    async def start(
        self,
        data: str | Path,
        *,
        target: str,
        context: str | None = None,
        approval: bool = False,
        config: dict[str, Any] | None = None,
        max_cost_usd: float | None = None,
        drop_columns: list[str] | None = None,
        tables: dict[str, str | Path] | None = None,
        report_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        df = pd.read_csv(data)
        sid = secrets.token_hex(3)
        cfg = config or {}
        metric = str(cfg.get("metric") or "roc_auc")
        max_it = int(cfg.get("max_iterations") or 6)
        base_score = 0.8120
        s: dict[str, Any] = {
            "session_id": sid,
            "session_dir": str(self.work_dir / sid),
            "report_dir": str(report_dir or self.work_dir / sid),
            "data": str(data),
            "target": target,
            "metric": metric,
            "greater_is_better": True,
            "context": context,
            "state": "fitting",
            "phase": "setup",
            "running": True,
            "paused": False,
            "approval": approval,
            "max_iterations": max_it,
            "max_cost_usd": max_cost_usd,
            "baseline_score": base_score,
            "_best_score": base_score,
            "ensemble_score": None,
            "experiments": [
                {
                    "number": 1,
                    "name": "baseline",
                    "status": "success",
                    "score": base_score,
                    "new_best": True,
                    "requested_by_user": False,
                    "description": "Plain TabPFN baseline",
                    "setup": True,
                }
            ],
            "messages": [],
            "pending": [],
            "last_said": {"text": f"Scored plain TabPFN baseline: {base_score:.4f}."},
            "llm_cost_usd": 0.04,
            "stop_reason": None,
            "report": None,
            "created": time.time(),
            "_last_tick": time.monotonic(),
            "_approved_once": False,
        }
        self._sessions[sid] = s
        return {
            "session_id": sid,
            "session_dir": s["session_dir"],
            "state": "fitting",
            "approval": approval,
            "rows": int(df.shape[0]),
            "features": int(df.shape[1] - 1),
            "tables": {k: 0 for k in (tables or {})},
            "config": cfg,
            "text": f"[MOCK] Started session {sid} on {len(df):,} rows.",
        }

    async def status(
        self, session_id: str, *, all_experiments: bool = True
    ) -> dict[str, Any]:
        s = self._get(session_id)
        self._advance(s)
        best = max(s["experiments"], key=lambda r: float(r["score"]))
        delta = float(best["score"]) - float(s["baseline_score"])
        ens_change = (
            f"+{float(s['ensemble_score']) - float(s['baseline_score']):.4f}"
            if s["ensemble_score"] is not None
            else None
        )
        return {
            "session_id": s["session_id"],
            "session_dir": s["session_dir"],
            "state": s["state"],
            "phase": s["phase"],
            "running": s["running"],
            "paused": s["paused"],
            "finished": s["state"] != "fitting",
            "stop_reason": s["stop_reason"],
            "last_error": None,
            "round": 1,
            "data": s["data"],
            "target": s["target"],
            "metric": s["metric"],
            "greater_is_better": s["greater_is_better"],
            "experiments_done": len(s["experiments"]),
            "max_iterations": s["max_iterations"],
            "baseline_score": s["baseline_score"],
            "best": {**best, "change": f"+{delta:.4f}" if delta > 0 else "0.0000"},
            "ensemble_score": s["ensemble_score"],
            "ensemble_change": ens_change,
            "experiments": list(s["experiments"]) if all_experiments else s["experiments"][-5:],
            "recent": s["experiments"][-5:],
            "llm_cost_usd": s["llm_cost_usd"],
            "messages": list(s["messages"]),
            "last_said": s["last_said"],
            "control": {"paused": s["paused"], "approval": s["approval"]},
            "pending": list(s["pending"]),
            "running_experiments": [],
            "report": s["report"],
            "model_path": str(Path(s["session_dir"]) / "model.pkl") if s["report"] else None,
        }

    async def diff(self, session_id: str, experiment: str | int) -> dict[str, Any]:
        self._get(session_id)
        return {
            "experiment": str(experiment),
            "changes": {
                "against": "001_baseline",
                "diff": (
                    "--- a/train.py\n+++ b/train.py\n"
                    "@@ -18,3 +18,11 @@\n"
                    "+class DomainFeatureAdder(BaseEstimator, TransformerMixin):\n"
                    "+    def fit(self, X, y=None):\n"
                    "+        return self\n"
                    "+    def transform(self, X):\n"
                    "+        df = X.copy()\n"
                    "+        df['ratio_feat'] = df.select_dtypes('number').iloc[:, 0] / "
                    "(df.select_dtypes('number').iloc[:, -1].abs() + 1.0)\n"
                    "+        return df\n"
                ),
                "more": False,
            },
        }

    async def steer(self, session_id: str, text: str) -> dict[str, Any]:
        s = self._get(session_id)
        s["messages"].append({"text": text, "state": "sent", "reply": None})
        return {
            "session_id": session_id,
            "delivered": "steer",
            "text": "Sent to the agent; it reads it after its current step.",
        }

    async def approval(self, session_id: str, on: bool) -> dict[str, Any]:
        s = self._get(session_id)
        s["approval"] = on
        if not on:
            s["pending"] = []
        return {"session_id": session_id, "approval": on, "text": f"Review mode {'on' if on else 'off'}."}

    async def decide(
        self,
        session_id: str,
        action: str,
        text: str = "",
        experiment: str | None = None,
    ) -> dict[str, Any]:
        s = self._get(session_id)
        s["pending"] = []
        if action == "approve":
            s["_approved_once"] = True
            s["_last_tick"] = 0.0
        elif action == "edit" and text:
            s["messages"].append({"text": f"Edit request: {text}", "state": "sent", "reply": None})
            s["_approved_once"] = True
            s["_last_tick"] = 0.0
        return {"session_id": session_id, "action": action, "text": f"Recorded `{action}`."}

    async def pause(self, session_id: str) -> dict[str, Any]:
        s = self._get(session_id)
        s["paused"] = True
        return {"session_id": session_id, "text": "Session paused."}

    async def resume(self, session_id: str) -> dict[str, Any]:
        s = self._get(session_id)
        s["paused"] = False
        s["_last_tick"] = 0.0
        return {"session_id": session_id, "text": "Session resumed."}

    async def stop(self, session_id: str) -> dict[str, Any]:
        s = self._get(session_id)
        self._finalize(s, stop_reason="stop")
        return {"session_id": session_id, "text": "Stopped early and built ensemble from best runs."}

    async def continue_fit(
        self, session_id: str, iterations: int | None = None, notes: list[str] | None = None
    ) -> dict[str, Any]:
        s = self._get(session_id)
        add = iterations or 3
        s["max_iterations"] += add
        s["state"] = "fitting"
        s["phase"] = "agent"
        s["running"] = True
        s["stop_reason"] = None
        for note in notes or []:
            s["messages"].append({"text": note, "state": "sent", "reply": None})
        return {"session_id": session_id, "iterations": add, "text": f"Continuing for {add} more experiments."}

    async def results(self, session_id: str) -> dict[str, Any]:
        st = await self.status(session_id, all_experiments=True)
        exps = [e for e in st.get("experiments") or [] if e.get("status") == "success"]
        top_exps = sorted(exps, key=lambda e: float(e["score"]), reverse=True)[:3]
        raw_weights = [0.55, 0.30, 0.15][: len(top_exps)]
        total_w = sum(raw_weights) or 1.0
        weights = {
            f"{e['number']:03d}_{e['name']}": round(w / total_w, 3)
            for e, w in zip(top_exps, raw_weights)
        }
        return {
            "session_id": session_id,
            "state": st["state"],
            "stop_reason": st["stop_reason"],
            "metric": st["metric"],
            "baseline_score": st["baseline_score"],
            "best": st["best"],
            "ensemble_score": st["ensemble_score"],
            "ensemble_change": st["ensemble_change"],
            "experiments_done": st["experiments_done"],
            "report": st["report"],
            "model_path": st["model_path"],
            "final_model": {
                "kind": "ensemble" if len(weights) > 1 else "experiment",
                "best": (st.get("best") or {}).get("name"),
                "weights": weights or None,
            },
            "agent_closing": (
                "Domain ratios and your Discord steering notes delivered the largest gains; "
                "high-cardinality frequency encoding slightly hurt CV and was excluded from the ensemble."
            ),
        }

    async def predict(
        self, session_id: str, data: str | Path, *, output: str | Path | None = None
    ) -> dict[str, Any]:
        s = self._get(session_id)
        df = pd.read_csv(data)
        out_path = Path(output) if output else Path(data).with_name("predictions.csv")
        # Deterministic mock probabilities in [0.05, 0.96]
        n = len(df)
        probs = [round(0.08 + ((i * 37) % 89) / 100.0, 4) for i in range(n)]
        pred_df = df.copy()
        pred_df[f"{s['target']}_pred_proba"] = probs
        pred_df[f"{s['target']}_pred"] = [1 if p >= 0.5 else 0 for p in probs]
        pred_df.to_csv(out_path, index=False)
        return {
            "session_id": session_id,
            "rows": n,
            "predictions": str(out_path),
            "text": f"[MOCK] Wrote {n:,} predictions to {out_path.name}.",
        }

    async def score(self, session_id: str, test: str | Path) -> dict[str, Any]:
        s = self._get(session_id)
        df = pd.read_csv(test)
        base = float(s["baseline_score"])
        ens = float(s["ensemble_score"] or s["_best_score"])
        return {
            "session_id": session_id,
            "rows": len(df),
            "metric": s["metric"],
            "autofit": round(ens - 0.0021, 4),
            "tabpfn": round(base - 0.0014, 4),
        }

    async def list_sessions(self) -> list[dict[str, Any]]:
        out = []
        for s in self._sessions.values():
            best = max(s["experiments"], key=lambda r: float(r["score"]))
            out.append(
                {
                    "session_id": s["session_id"],
                    "name": None,
                    "data": Path(s["data"]).name,
                    "target": s["target"],
                    "state": s["state"],
                    "running": s["running"],
                    "n_experiments": len(s["experiments"]),
                    "best_score": best["score"],
                    "created": s["created"],
                }
            )
        return out
