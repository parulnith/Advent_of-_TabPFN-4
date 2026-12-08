"""Main Discord bot wiring slash commands, thread steering, live polling, and scoring."""

from __future__ import annotations

import asyncio
import logging
import os
import re
from pathlib import Path
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands, tasks

from src.autofit_bridge import (
    AutofitBackend,
    BridgeError,
    MockAutofitBackend,
    ThreadSessionRecord,
    ThreadSessionStore,
)
from src.charts import render_progress_chart
from src.embeds import (
    build_approval_embed,
    build_compare_embed,
    build_diff_embed,
    build_doctor_embed,
    build_final_summary_embed,
    build_framing_embed,
    build_prediction_alert_embed,
    build_score_embed,
    build_scoreboard_embed,
)
from src.kaggle_loader import KaggleError, download_and_prepare
from src.llm_agent import rewrite_report_attribution
from src.manager_brief import build_shareable_report
from src.profiler import profile_csv
from src.report_server import ReportServer
from src.views import ApprovalView, FramingView, ReportViewerView, SessionControlView

logger = logging.getLogger("autofit_bot")

_STEER_PREFIX_RE = re.compile(r"^(?:!steer|steer:)\s*(.+)$", re.IGNORECASE | re.DOTALL)


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return cleaned or "upload.csv"


class AutofitDiscordBot(commands.Bot):
    """Discord bot orchestrating Prior Labs Autofit sessions in threads."""

    def __init__(
        self,
        backend: AutofitBackend,
        data_dir: str | Path,
        *,
        guild_id: int | None = None,
        default_max_iterations: int = 8,
        default_max_cost_usd: float = 1.0,
        report_port: int = 8765,
        report_base_url: str | None = None,
    ) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(command_prefix="!", intents=intents)

        self.backend = backend
        self.is_mock = isinstance(backend, MockAutofitBackend)
        self.data_dir = Path(data_dir).expanduser().resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = ThreadSessionStore(self.data_dir / "threads.json")
        self.guild_id = guild_id
        self.default_max_iterations = default_max_iterations
        self.default_max_cost_usd = default_max_cost_usd
        self.report_server = ReportServer(
            backend, port=report_port, public_base_url=report_base_url
        )
        self._last_scoreboard_sig: dict[str, tuple[Any, ...]] = {}
        self._register_commands()

    async def setup_hook(self) -> None:
        await self.report_server.start()
        if self.guild_id:
            guild = discord.Object(id=self.guild_id)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            logger.info("Synced slash commands to guild %s", self.guild_id)
        else:
            await self.tree.sync()
            logger.info("Synced global slash commands")
        self.poll_sessions.start()

    async def close(self) -> None:
        if self.poll_sessions.is_running():
            self.poll_sessions.cancel()
        await self.report_server.stop()
        await super().close()

    async def on_ready(self) -> None:
        mode = "MOCK" if self.is_mock else "LIVE"
        logger.info("Logged in as %s (%s) — mode=%s", self.user, getattr(self.user, "id", ""), mode)

    # ------------------------------------------------------------------
    # Slash commands
    # ------------------------------------------------------------------

    def _register_commands(self) -> None:
        @self.tree.command(
            name="autofit",
            description="Upload a CSV and launch an Autofit modeling session in a dedicated thread.",
        )
        @app_commands.describe(
            dataset="Training CSV file",
            target="Exact target column name to predict",
            context="Domain notes for Autofit (what a row is, units, hypotheses)",
            metric="Evaluation metric (default: auto-selected from target)",
            max_iterations="Experiment budget (default from .env)",
            max_cost="Max Claude spend cap in USD (default from .env)",
            lookup_table="Optional secondary CSV lookup table for multi-table joins",
            drop_columns="Optional comma-separated extra columns to drop before baseline",
        )
        async def autofit_cmd(
            interaction: discord.Interaction,
            dataset: discord.Attachment,
            target: str,
            context: str | None = None,
            metric: str | None = None,
            max_iterations: int | None = None,
            max_cost: float | None = None,
            lookup_table: discord.Attachment | None = None,
            drop_columns: str | None = None,
        ) -> None:
            if not dataset.filename.lower().endswith(".csv"):
                await interaction.response.send_message(
                    "Please upload a `.csv` file for `dataset`.", ephemeral=True
                )
                return

            await interaction.response.defer()
            work_folder = self.data_dir / "uploads" / str(interaction.id)
            work_folder.mkdir(parents=True, exist_ok=True)
            csv_path = work_folder / _safe_filename(dataset.filename)
            await dataset.save(csv_path)

            tables: dict[str, Path] = {}
            if lookup_table is not None:
                if not lookup_table.filename.lower().endswith(".csv"):
                    await interaction.followup.send("`lookup_table` must be a `.csv` file.")
                    return
                lpath = work_folder / _safe_filename(lookup_table.filename)
                await lookup_table.save(lpath)
                tables[Path(lookup_table.filename).stem] = lpath

            try:
                profile = profile_csv(csv_path, target=target)
            except Exception as exc:  # noqa: BLE001
                await interaction.followup.send(f"Could not profile CSV:\n{exc}")
                return

            chosen_metric = metric or profile.suggested_metric
            chosen_iters = max_iterations or self.default_max_iterations
            chosen_cost = max_cost if max_cost is not None else self.default_max_cost_usd
            extra_drops = [c.strip() for c in (drop_columns or "").split(",") if c.strip()]
            all_drops = list(dict.fromkeys([*profile.suggested_drops, *extra_drops]))

            # Create dedicated thread for this modeling session
            channel = interaction.channel
            if isinstance(channel, discord.TextChannel):
                anchor = await interaction.followup.send(
                    f"📊 Opened Autofit workspace for **`{dataset.filename}`** (target: `{target}`)",
                    wait=True,
                )
                thread = await channel.create_thread(
                    name=f"autofit-{Path(dataset.filename).stem[:32]}-{target[:20]}"[:100],
                    message=anchor,
                    auto_archive_duration=1440,
                )
            elif isinstance(channel, discord.Thread):
                thread = channel
                await interaction.followup.send("Framing session in this thread...")
            else:
                await interaction.followup.send(
                    "Please run `/autofit` inside a server text channel or thread."
                )
                return

            async def _launch(btn_interaction: discord.Interaction, approval_on: bool) -> None:
                report_dir = work_folder / "reports"
                report_dir.mkdir(parents=True, exist_ok=True)
                try:
                    started = await self.backend.start(
                        csv_path,
                        target=target,
                        context=context,
                        approval=approval_on,
                        config={"metric": chosen_metric, "max_iterations": chosen_iters},
                        max_cost_usd=chosen_cost,
                        drop_columns=all_drops or None,
                        tables=tables or None,
                        report_dir=report_dir,
                    )
                except BridgeError as exc:
                    await thread.send(f"❌ Failed to start Autofit:\n```{exc}```")
                    return

                sid = started["session_id"]
                st = await self.backend.status(sid, all_experiments=True)
                sb_embed = build_scoreboard_embed(st, context=context, is_mock=self.is_mock)
                ctrl_view = SessionControlView(
                    self.backend,
                    sid,
                    paused=False,
                    review_on=approval_on,
                    finished=False,
                    live_url=self.report_server.live_url(sid),
                )
                sb_msg = await thread.send(embed=sb_embed, view=ctrl_view)
                try:
                    await sb_msg.pin()
                except discord.HTTPException:
                    pass

                rec = ThreadSessionRecord(
                    thread_id=thread.id,
                    channel_id=channel.id,
                    session_id=sid,
                    data_path=str(csv_path),
                    target=target,
                    metric=chosen_metric,
                    context=context,
                    scoreboard_message_id=sb_msg.id,
                    last_experiment_count=int(st.get("experiments_done") or 0),
                    last_phase=str(st.get("phase") or ""),
                    last_state=str(st.get("state") or ""),
                )
                self.store.put(rec)
                await thread.send(
                    f"🚀 **Started Autofit session `{sid}`**!\n"
                    "• Reply `steer: <your domain insight or feature idea>` anytime to guide the next experiment.\n"
                    "• The pinned scoreboard above updates automatically."
                )

            framing_embed = build_framing_embed(
                profile,
                metric=chosen_metric,
                context=context,
                max_iterations=chosen_iters,
                max_cost_usd=chosen_cost,
                drop_columns=all_drops,
                lookup_names=list(tables.keys()),
            )
            await thread.send(embed=framing_embed, view=FramingView(_launch))

        @self.tree.command(
            name="kaggle",
            description="Download a Kaggle dataset or competition directly and run Autofit in a thread.",
        )
        @app_commands.describe(
            source="Kaggle dataset (`owner/slug`), competition slug, or Kaggle URL",
            target="Exact target column name to predict",
            context="Domain notes for Autofit",
            metric="Evaluation metric (default: auto-selected from target)",
            max_iterations="Experiment budget (default from .env)",
            max_cost="Max agent spend cap in USD",
            max_rows="Optional row cap (stratified subsample for fast runs on huge tables)",
            file_name="Optional CSV filename if the Kaggle archive contains multiple CSVs",
            drop_columns="Optional comma-separated extra columns to drop before baseline",
        )
        async def kaggle_cmd(
            interaction: discord.Interaction,
            source: str,
            target: str,
            context: str | None = None,
            metric: str | None = None,
            max_iterations: int | None = None,
            max_cost: float | None = None,
            max_rows: int | None = None,
            file_name: str | None = None,
            drop_columns: str | None = None,
        ) -> None:
            await interaction.response.defer()
            work_folder = self.data_dir / "kaggle" / str(interaction.id)
            try:
                bundle = await asyncio.to_thread(
                    download_and_prepare,
                    source,
                    work_folder,
                    target=target,
                    file_name=file_name,
                    max_rows=max_rows,
                )
                profile = await asyncio.to_thread(profile_csv, bundle.train_csv, target=target)
            except (KaggleError, Exception) as exc:  # noqa: BLE001
                await interaction.followup.send(f"❌ Kaggle import failed:\n{exc}")
                return

            chosen_metric = metric or profile.suggested_metric
            chosen_iters = max_iterations or self.default_max_iterations
            chosen_cost = max_cost if max_cost is not None else self.default_max_cost_usd
            extra_drops = [c.strip() for c in (drop_columns or "").split(",") if c.strip()]
            all_drops = list(dict.fromkeys([*profile.suggested_drops, *extra_drops]))

            channel = interaction.channel
            if isinstance(channel, discord.TextChannel):
                anchor = await interaction.followup.send(
                    f"📦 Pulled Kaggle {bundle.kind} **`{bundle.source}`** "
                    f"({bundle.n_rows_used:,}/{bundle.n_rows_original:,} rows, target: `{target}`)",
                    wait=True,
                )
                slug_short = bundle.source.split("/")[-1][:30]
                thread_name = f"kaggle-{slug_short}-{target[:20]}"[:100]
                try:
                    msg_obj = await channel.fetch_message(anchor.id)
                    thread = await msg_obj.create_thread(
                        name=thread_name,
                        auto_archive_duration=1440,
                    )
                except Exception:  # noqa: BLE001
                    try:
                        thread = await channel.create_thread(
                            name=thread_name,
                            type=discord.ChannelType.public_thread,
                            auto_archive_duration=1440,
                        )
                    except Exception:  # noqa: BLE001
                        thread = channel
            elif isinstance(channel, discord.Thread):
                thread = channel
                await interaction.followup.send(
                    f"📦 Pulled Kaggle {bundle.kind} **`{bundle.source}`** into this thread..."
                )
            else:
                await interaction.followup.send(
                    "Please run `/kaggle` inside a server text channel or thread."
                )
                return

            async def _launch_kaggle(btn_interaction: discord.Interaction, approval_on: bool) -> None:
                report_dir = work_folder / "reports"
                report_dir.mkdir(parents=True, exist_ok=True)
                try:
                    started = await self.backend.start(
                        bundle.train_csv,
                        target=target,
                        context=context,
                        approval=approval_on,
                        config={"metric": chosen_metric, "max_iterations": chosen_iters},
                        max_cost_usd=chosen_cost,
                        drop_columns=all_drops or None,
                        report_dir=report_dir,
                    )
                except BridgeError as exc:
                    await thread.send(f"❌ Failed to start Autofit:\n```{exc}```")
                    return

                sid = started["session_id"]
                st = await self.backend.status(sid, all_experiments=True)
                sb_embed = build_scoreboard_embed(st, context=context, is_mock=self.is_mock)
                ctrl_view = SessionControlView(
                    self.backend,
                    sid,
                    paused=False,
                    review_on=approval_on,
                    finished=False,
                    live_url=self.report_server.live_url(sid),
                )
                sb_msg = await thread.send(embed=sb_embed, view=ctrl_view)
                try:
                    await sb_msg.pin()
                except discord.HTTPException:
                    pass

                rec = ThreadSessionRecord(
                    thread_id=thread.id,
                    channel_id=channel.id,
                    session_id=sid,
                    data_path=str(bundle.train_csv),
                    target=target,
                    metric=chosen_metric,
                    context=context,
                    holdout_path=str(bundle.holdout_csv) if bundle.holdout_csv else None,
                    test_path=str(bundle.test_csv) if bundle.test_csv else None,
                    scoreboard_message_id=sb_msg.id,
                    last_experiment_count=int(st.get("experiments_done") or 0),
                    last_phase=str(st.get("phase") or ""),
                    last_state=str(st.get("state") or ""),
                )
                self.store.put(rec)
                extra_tips = []
                if bundle.holdout_csv:
                    extra_tips.append("• Auto-saved 20% Kaggle holdout: reply **`score`** when finished (no CSV upload needed!).")
                if bundle.test_csv:
                    extra_tips.append("• Auto-saved Kaggle test batch: reply **`predict`** when finished for `predictions.csv` + Top-5 Alerts!")
                tip_block = ("\n" + "\n".join(extra_tips)) if extra_tips else ""
                await thread.send(
                    f"🚀 **Started Kaggle Autofit session `{sid}`** on `{bundle.source}`!\n"
                    "• Reply `steer: <your domain insight>` anytime to guide the next experiment."
                    f"{tip_block}"
                )

            framing_embed = build_framing_embed(
                profile,
                metric=chosen_metric,
                context=context,
                max_iterations=chosen_iters,
                max_cost_usd=chosen_cost,
                drop_columns=all_drops,
            )
            kaggle_info = f"`{bundle.source}` ({bundle.kind})"
            if bundle.holdout_csv:
                kaggle_info += " · auto-split 80% train / 20% holdout"
            elif bundle.test_csv:
                kaggle_info += " · `test.csv` ready for predictions"
            framing_embed.add_field(name="Kaggle Source", value=kaggle_info, inline=False)
            await thread.send(embed=framing_embed, view=FramingView(_launch_kaggle))

        @self.tree.command(name="doctor", description="Check TabPFN token and Autofit setup health.")
        async def doctor_cmd(interaction: discord.Interaction) -> None:
            await interaction.response.defer(ephemeral=True)
            try:
                res = await self.backend.doctor()
                await interaction.followup.send(embed=build_doctor_embed(res), ephemeral=True)
            except BridgeError as exc:
                await interaction.followup.send(f"Doctor failed: {exc}", ephemeral=True)

        @self.tree.command(name="sessions", description="List recent Autofit sessions.")
        async def sessions_cmd(interaction: discord.Interaction) -> None:
            await interaction.response.defer()
            try:
                rows = await self.backend.list_sessions()
            except BridgeError as exc:
                await interaction.followup.send(f"Could not list sessions: {exc}")
                return
            if not rows:
                await interaction.followup.send("No Autofit sessions found yet. Run `/autofit` to start one!")
                return
            lines = []
            for s in rows[:10]:
                score = f"{float(s['best_score']):.4f}" if s.get("best_score") is not None else "—"
                lines.append(
                    f"• **`{s['session_id']}`** · `{s.get('target', '-')}` · "
                    f"{s.get('state', '?')} · {s.get('n_experiments', 0)} exps · best `{score}`"
                )
            embed = discord.Embed(
                title="📚 Autofit Sessions",
                description="\n".join(lines),
                color=0x5865F2,
            )
            await interaction.followup.send(embed=embed)

        @self.tree.command(
            name="compare",
            description="Compare two Autofit sessions side-by-side (e.g., unsteered vs steered).",
        )
        @app_commands.describe(session_a="First session ID", session_b="Second session ID")
        async def compare_cmd(
            interaction: discord.Interaction, session_a: str, session_b: str
        ) -> None:
            await interaction.response.defer()
            try:
                st_a = await self.backend.status(session_a, all_experiments=True)
                st_b = await self.backend.status(session_b, all_experiments=True)
            except BridgeError as exc:
                await interaction.followup.send(f"Compare failed: {exc}")
                return
            await interaction.followup.send(embed=build_compare_embed(st_a, st_b))

        @self.tree.command(
            name="diff",
            description="Show the Python code diff for an experiment in this thread's session.",
        )
        @app_commands.describe(experiment="Experiment name or number (e.g., 3 or user_tenure_ratio)")
        async def diff_cmd(interaction: discord.Interaction, experiment: str) -> None:
            rec = self.store.get(interaction.channel_id or 0)
            if not rec:
                await interaction.response.send_message(
                    "Run `/diff` inside an Autofit session thread.", ephemeral=True
                )
                return
            await interaction.response.defer()
            try:
                exp_ref: str | int = int(experiment) if experiment.isdigit() else experiment
                payload = await self.backend.diff(rec.session_id, exp_ref)
                await interaction.followup.send(embed=build_diff_embed(payload))
            except BridgeError as exc:
                await interaction.followup.send(f"Could not load diff: {exc}")

        @self.tree.command(
            name="continue",
            description="Continue this thread's Autofit session for more experiments.",
        )
        @app_commands.describe(
            iterations="Additional experiments to run (default: 5)",
            note="Optional guidance note for the next round",
        )
        async def continue_cmd(
            interaction: discord.Interaction, iterations: int = 5, note: str | None = None
        ) -> None:
            rec = self.store.get(interaction.channel_id or 0)
            if not rec:
                await interaction.response.send_message(
                    "Run `/continue` inside an Autofit session thread.", ephemeral=True
                )
                return
            await interaction.response.defer()
            try:
                res = await self.backend.continue_fit(
                    rec.session_id, iterations, notes=[note] if note else None
                )
                rec.notified_finished = False
                self.store.put(rec)
                await interaction.followup.send(f"🔁 {res.get('text', 'Continuing session...')}")
            except BridgeError as exc:
                await interaction.followup.send(f"Could not continue session: {exc}")

        @self.tree.command(
            name="predict",
            description="Run this thread's trained Autofit model on a new CSV and get predictions + alerts.",
        )
        @app_commands.describe(data="Unlabeled CSV file to predict")
        async def predict_cmd(
            interaction: discord.Interaction, data: discord.Attachment
        ) -> None:
            rec = self.store.get(interaction.channel_id or 0)
            if not rec:
                await interaction.response.send_message(
                    "Run `/predict` inside a finished Autofit session thread.", ephemeral=True
                )
                return
            await interaction.response.defer()
            await self._handle_predict(interaction.followup.send, rec, data)

        @self.tree.command(
            name="summary",
            description="Download a clean shareable Session Report (HTML + Markdown) for anyone to read.",
        )
        @app_commands.describe(session_id="Optional session ID (defaults to this thread or latest session)")
        async def summary_cmd(
            interaction: discord.Interaction, session_id: str | None = None
        ) -> None:
            await interaction.response.defer()
            rec = self.store.get(interaction.channel_id or 0)
            sid = session_id or (rec.session_id if rec else None)
            if not sid:
                try:
                    sessions_list = await self.backend.list_sessions()
                    if sessions_list:
                        sid = str(sessions_list[0]["session_id"])
                except Exception:  # noqa: BLE001
                    sid = None
            if not sid:
                await interaction.followup.send("No Autofit session found yet.")
                return
            try:
                st = await self.backend.status(sid, all_experiments=True)
                res = await self.backend.results(sid)
                html_path, md_path, blurb = await asyncio.to_thread(
                    build_shareable_report,
                    st,
                    res,
                    output_dir=self.data_dir / "reports_shareable",
                    context=rec.context if rec else None,
                )
                await interaction.followup.send(
                    content=blurb,
                    files=[
                        discord.File(html_path, filename=html_path.name),
                        discord.File(md_path, filename=md_path.name),
                    ],
                )
            except Exception as exc:  # noqa: BLE001
                logger.exception("Failed to build /summary for %s", sid)
                await interaction.followup.send(f"❌ Could not build shareable report: {exc}")

        @self.tree.command(
            name="report",
            description="Open the interactive in-Discord visual report for this thread (or a session ID).",
        )
        @app_commands.describe(session_id="Optional session ID (defaults to this thread or latest session)")
        async def report_cmd(
            interaction: discord.Interaction, session_id: str | None = None
        ) -> None:
            await interaction.response.defer()
            sid = session_id
            if not sid:
                rec = self.store.get(interaction.channel_id or 0)
                if rec:
                    sid = rec.session_id
                else:
                    try:
                        sessions_list = await self.backend.list_sessions()
                        if sessions_list:
                            sid = str(sessions_list[0]["session_id"])
                    except Exception:  # noqa: BLE001
                        sid = None
            if not sid:
                await interaction.followup.send(
                    "No Autofit session found yet. Run `/autofit` or `/kaggle` first, or pass `session_id`."
                )
                return
            try:
                embed, files, view = await self._build_report_bundle(sid)
                await interaction.followup.send(embed=embed, files=files, view=view)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Failed to build /report for session %s", sid)
                await interaction.followup.send(f"❌ Could not build report for `{sid}`: {exc}")

        @self.tree.command(
            name="score",
            description="Score this thread's Autofit model vs. plain TabPFN on a labeled test CSV.",
        )
        @app_commands.describe(test_data="Held-out labeled test CSV (must include target column)")
        async def score_cmd(
            interaction: discord.Interaction, test_data: discord.Attachment
        ) -> None:
            rec = self.store.get(interaction.channel_id or 0)
            if not rec:
                await interaction.response.send_message(
                    "Run `/score` inside a finished Autofit session thread.", ephemeral=True
                )
                return
            await interaction.response.defer()
            await self._handle_score(interaction.followup.send, rec, test_data)

    # ------------------------------------------------------------------
    # Thread message listener (steer:, predict CSV, score CSV)
    # ------------------------------------------------------------------

    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot:
            return

        rec = self.store.get(message.channel.id)
        if rec is None:
            return

        text = (message.content or "").strip()

        # 1. Live steering via thread reply: `steer: <domain insight>`
        steer_match = _STEER_PREFIX_RE.match(text)
        if steer_match:
            steer_text = steer_match.group(1).strip()
            try:
                res = await self.backend.steer(rec.session_id, steer_text)
                await message.add_reaction("📨")
                await message.reply(f"📨 **Steer queued:** {res.get('text', 'Sent to Autofit.')}")
            except BridgeError as exc:
                await message.reply(f"❌ Could not send steer: {exc}")
            return

        # 1.5 Thread text shortcuts: `report` / `!report`, plus zero-upload `score` / `predict` for Kaggle runs
        lowered = text.lower()
        if lowered in ("report", "!report"):
            try:
                embed, files, view = await self._build_report_bundle(rec.session_id, context=rec.context)
                await message.reply(embed=embed, files=files, view=view)
            except Exception as exc:  # noqa: BLE001
                await message.reply(f"❌ Could not build report: {exc}")
            return
        if lowered in ("summary", "!summary", "brief", "!brief"):
            try:
                st = await self.backend.status(rec.session_id, all_experiments=True)
                res = await self.backend.results(rec.session_id)
                html_path, md_path, blurb = await asyncio.to_thread(
                    build_shareable_report,
                    st,
                    res,
                    output_dir=self.data_dir / "reports_shareable",
                    context=rec.context,
                )
                await message.reply(
                    content=blurb,
                    files=[
                        discord.File(html_path, filename=html_path.name),
                        discord.File(md_path, filename=md_path.name),
                    ],
                )
            except Exception as exc:  # noqa: BLE001
                await message.reply(f"❌ Could not build shareable report: {exc}")
            return

        # 2. CSV dropped directly into thread for `predict` or `score`
        csv_attachments = [
            att for att in message.attachments if att.filename.lower().endswith(".csv")
        ]
        if csv_attachments:
            if "score" in lowered:
                await self._handle_score(message.reply, rec, csv_attachments[0])
                return
            if "predict" in lowered or not lowered:
                await self._handle_predict(message.reply, rec, csv_attachments[0])
                return

        # 3. Zero-upload `score` or `predict` using saved Kaggle holdout/test files
        if lowered in ("score", "!score") and rec.holdout_path and Path(rec.holdout_path).is_file():
            await self._handle_score_path(message.reply, rec, Path(rec.holdout_path))
            return
        if lowered in ("predict", "!predict") and rec.test_path and Path(rec.test_path).is_file():
            await self._handle_predict_path(message.reply, rec, Path(rec.test_path))
            return

    async def _handle_predict(
        self, send_fn: Any, rec: ThreadSessionRecord, attachment: discord.Attachment
    ) -> None:
        pred_dir = self.data_dir / "predictions" / rec.session_id
        pred_dir.mkdir(parents=True, exist_ok=True)
        in_path = pred_dir / _safe_filename(attachment.filename)
        await attachment.save(in_path)
        await self._handle_predict_path(send_fn, rec, in_path)

    async def _handle_predict_path(
        self, send_fn: Any, rec: ThreadSessionRecord, in_path: Path
    ) -> None:
        pred_dir = self.data_dir / "predictions" / rec.session_id
        pred_dir.mkdir(parents=True, exist_ok=True)
        out_path = pred_dir / f"predictions_{in_path.stem}.csv"
        try:
            pred_res = await self.backend.predict(rec.session_id, in_path, output=out_path)
            actual_out = Path(pred_res.get("predictions") or out_path)
            embed = build_prediction_alert_embed(pred_res, actual_out, rec.target)
            await send_fn(embed=embed, file=discord.File(actual_out, filename=actual_out.name))
        except BridgeError as exc:
            await send_fn(f"❌ Prediction failed: {exc}")

    async def _handle_score(
        self, send_fn: Any, rec: ThreadSessionRecord, attachment: discord.Attachment
    ) -> None:
        score_dir = self.data_dir / "scores" / rec.session_id
        score_dir.mkdir(parents=True, exist_ok=True)
        test_path = score_dir / _safe_filename(attachment.filename)
        await attachment.save(test_path)
        await self._handle_score_path(send_fn, rec, test_path)

    async def _handle_score_path(
        self, send_fn: Any, rec: ThreadSessionRecord, test_path: Path
    ) -> None:
        try:
            score_res = await self.backend.score(rec.session_id, test_path)
            await send_fn(embed=build_score_embed(score_res))
        except BridgeError as exc:
            await send_fn(f"❌ Scoring failed: {exc}")

    # ------------------------------------------------------------------
    # Background live poller
    # ------------------------------------------------------------------

    @tasks.loop(seconds=8.0)
    async def poll_sessions(self) -> None:
        for rec in self.store.active_records():
            try:
                await self._poll_one(rec)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Poll error for session %s: %s", rec.session_id, exc)

    @poll_sessions.before_loop
    async def _wait_ready(self) -> None:
        await self.wait_until_ready()

    async def _build_report_bundle(
        self, session_id: str, *, context: str | None = None
    ) -> tuple[discord.Embed, list[discord.File], ReportViewerView]:
        """Build the inline visual Report Card PNG + interactive multi-tab Report Viewer."""
        st = await self.backend.status(session_id, all_experiments=True)
        res = await self.backend.results(session_id)
        final_embed = build_final_summary_embed(res, st)
        files: list[discord.File] = []
        chart_name: str | None = None

        chart_path = await asyncio.to_thread(
            render_progress_chart,
            st,
            self.data_dir / "charts" / f"{session_id}_report_card.png",
            results=res,
        )
        if chart_path and chart_path.is_file():
            chart_name = chart_path.name
            final_embed.set_image(url=f"attachment://{chart_name}")
            files.append(discord.File(chart_path, filename=chart_name))

        report_file = res.get("report") or st.get("report")
        if report_file and Path(report_file).is_file():
            rp = Path(report_file)
            cleaned_html = rewrite_report_attribution(rp.read_text(encoding="utf-8", errors="replace"))
            clean_dir = self.data_dir / "reports_clean"
            clean_dir.mkdir(parents=True, exist_ok=True)
            clean_path = clean_dir / rp.name
            clean_path.write_text(cleaned_html, encoding="utf-8")
            files.append(discord.File(clean_path, filename=rp.name))

        view = ReportViewerView(
            self.backend,
            session_id,
            res,
            st,
            chart_filename=chart_name,
            report_url=self.report_server.report_url(session_id),
            brief_dir=self.data_dir / "briefs",
            context=context,
        )
        return final_embed, files, view

    async def _poll_one(self, rec: ThreadSessionRecord) -> None:
        st = await self.backend.status(rec.session_id, all_experiments=True)
        thread = self.get_channel(rec.thread_id)
        if thread is None:
            try:
                thread = await self.fetch_channel(rec.thread_id)
            except discord.HTTPException:
                return
        if not isinstance(thread, (discord.Thread, discord.TextChannel)):
            return

        # 1. Update pinned scoreboard embed only when state actually changed (avoids Discord 429s)
        controls = st.get("control") or {}
        sig = (
            st.get("state"),
            st.get("phase"),
            st.get("experiments_done"),
            st.get("paused"),
            bool(controls.get("approval")),
            len(st.get("pending") or []),
            st.get("llm_cost_usd"),
            (st.get("last_said") or {}).get("text"),
            st.get("finished"),
        )
        if rec.scoreboard_message_id and self._last_scoreboard_sig.get(rec.session_id) != sig:
            sb_embed = build_scoreboard_embed(st, context=rec.context, is_mock=self.is_mock)
            ctrl_view = SessionControlView(
                self.backend,
                rec.session_id,
                paused=bool(st.get("paused")),
                review_on=bool(controls.get("approval")),
                finished=bool(st.get("finished")),
                live_url=self.report_server.report_url(rec.session_id)
                if st.get("finished")
                else self.report_server.live_url(rec.session_id),
            )
            try:
                msg = await thread.fetch_message(rec.scoreboard_message_id)
                await msg.edit(embed=sb_embed, view=ctrl_view)
                self._last_scoreboard_sig[rec.session_id] = sig
            except discord.HTTPException:
                pass

        # 2. Announce new agent answers to user steers
        for m in st.get("messages") or []:
            reply = m.get("reply")
            key = f"{m.get('text')}::{reply}"
            if reply and key not in rec.notified_answers:
                rec.notified_answers.append(key)
                await thread.send(
                    f"💬 **Autofit replied to your steer** (`{str(m.get('text'))[:80]}`):\n> {reply}"
                )

        # 3. Announce newly completed experiments that set a new best or were user-steered
        exps = st.get("experiments") or []
        if len(exps) > rec.last_experiment_count:
            for row in exps[rec.last_experiment_count :]:
                if row.get("setup"):
                    continue
                if row.get("requested_by_user") or row.get("new_best"):
                    tag = "👤 Steered experiment" if row.get("requested_by_user") else "🏆 New best"
                    score_txt = (
                        f"{float(row['score']):.4f}" if row.get("score") is not None else "error"
                    )
                    desc = row.get("description") or ""
                    await thread.send(
                        f"{tag}: **`{row['name']}`** → **`{score_txt}`** — {desc[:180]}"
                    )
            rec.last_experiment_count = len(exps)

        # 4. Post Approval Card when Review Mode pauses on a pending experiment
        for pending in st.get("pending") or []:
            exp_id = str(pending.get("experiment") or "")
            if exp_id and exp_id not in rec.notified_pending:
                rec.notified_pending.append(exp_id)
                await thread.send(
                    embed=build_approval_embed(pending, rec.session_id),
                    view=ApprovalView(self.backend, rec.session_id, exp_id),
                )

        # 5. Finalize when session finishes
        if st.get("finished") and not rec.notified_finished:
            rec.notified_finished = True
            final_embed, files, report_view = await self._build_report_bundle(
                rec.session_id, context=rec.context
            )
            await thread.send(embed=final_embed, files=files, view=report_view)

        rec.last_phase = str(st.get("phase") or "")
        rec.last_state = str(st.get("state") or "")
        self.store.put(rec)
