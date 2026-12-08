"""Interactive Discord UI Views and Modals for framing, controls, and review gates."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import discord

from src.autofit_bridge import AutofitBackend, BridgeError
from src.embeds import (
    build_diff_embed,
    build_final_summary_embed,
    build_report_ensemble_embed,
    build_report_experiments_embed,
    build_report_failures_embed,
)
from src.manager_brief import build_shareable_report


class FramingView(discord.ui.View):
    """Buttons on the initial dataset framing card inside a new thread."""

    def __init__(
        self,
        on_start: Callable[[discord.Interaction, bool], Awaitable[None]],
        *,
        timeout: float = 900.0,
    ) -> None:
        super().__init__(timeout=timeout)
        self._on_start = on_start
        self._decided = False

    def _disable_all(self) -> None:
        self._decided = True
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

    @discord.ui.button(label="Start Autofit", emoji="🚀", style=discord.ButtonStyle.success)
    async def start_auto(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if self._decided:
            await interaction.response.send_message("Already handled.", ephemeral=True)
            return
        self._disable_all()
        await interaction.response.edit_message(view=self)
        await self._on_start(interaction, False)

    @discord.ui.button(
        label="Start with Review Mode", emoji="🛡️", style=discord.ButtonStyle.primary
    )
    async def start_review(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if self._decided:
            await interaction.response.send_message("Already handled.", ephemeral=True)
            return
        self._disable_all()
        await interaction.response.edit_message(view=self)
        await self._on_start(interaction, True)

    @discord.ui.button(label="Cancel", emoji="❌", style=discord.ButtonStyle.secondary)
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if self._decided:
            await interaction.response.send_message("Already handled.", ephemeral=True)
            return
        self._disable_all()
        await interaction.response.edit_message(
            content="Session cancelled before starting.", view=self
        )


class SessionControlView(discord.ui.View):
    """Controls attached to the pinned live scoreboard embed."""

    def __init__(
        self,
        backend: AutofitBackend,
        session_id: str,
        *,
        paused: bool = False,
        review_on: bool = False,
        finished: bool = False,
        live_url: str | None = None,
    ) -> None:
        super().__init__(timeout=None)
        self.backend = backend
        self.session_id = session_id
        self.paused = paused
        self.review_on = review_on

        self.pause_btn.label = "Resume" if paused else "Pause"
        self.pause_btn.emoji = "▶️" if paused else "⏸️"
        self.review_btn.label = f"Review: {'ON' if review_on else 'OFF'}"
        if finished:
            self.pause_btn.disabled = True
            self.review_btn.disabled = True
            self.stop_btn.disabled = True
        if live_url:
            self.add_item(
                discord.ui.Button(
                    label="Live Report",
                    emoji="🌐",
                    style=discord.ButtonStyle.link,
                    url=live_url,
                )
            )

    @discord.ui.button(label="Pause", emoji="⏸️", style=discord.ButtonStyle.secondary)
    async def pause_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            res = (
                await self.backend.resume(self.session_id)
                if self.paused
                else await self.backend.pause(self.session_id)
            )
            self.paused = not self.paused
            await interaction.followup.send(res.get("text", "Updated."), ephemeral=True)
        except BridgeError as exc:
            await interaction.followup.send(f"Error: {exc}", ephemeral=True)

    @discord.ui.button(label="Review: OFF", emoji="🛡️", style=discord.ButtonStyle.primary)
    async def review_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            res = await self.backend.approval(self.session_id, not self.review_on)
            self.review_on = not self.review_on
            await interaction.followup.send(res.get("text", "Updated."), ephemeral=True)
        except BridgeError as exc:
            await interaction.followup.send(f"Error: {exc}", ephemeral=True)

    @discord.ui.button(label="Latest Diff", emoji="📜", style=discord.ButtonStyle.secondary)
    async def diff_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.defer()
        try:
            st = await self.backend.status(self.session_id, all_experiments=True)
            exps = st.get("experiments") or []
            if not exps:
                await interaction.followup.send("No experiments logged yet.")
                return
            latest = exps[-1]
            diff_payload = await self.backend.diff(self.session_id, latest["name"])
            await interaction.followup.send(embed=build_diff_embed(diff_payload))
        except BridgeError as exc:
            await interaction.followup.send(f"Could not fetch diff: {exc}")

    @discord.ui.button(label="Stop & Finalize", emoji="⏹️", style=discord.ButtonStyle.danger)
    async def stop_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.defer()
        try:
            res = await self.backend.stop(self.session_id)
            await interaction.followup.send(f"⏹️ {res.get('text', 'Stopping session...')}")
        except BridgeError as exc:
            await interaction.followup.send(f"Could not stop: {exc}")


class EditExperimentModal(discord.ui.Modal, title="Revise Proposed Experiment"):
    """Modal opened when a user clicks 'Edit' on an Autofit approval card."""

    instruction = discord.ui.TextInput(
        label="What should Autofit change?",
        style=discord.TextStyle.paragraph,
        placeholder="e.g., Compute tenure ratio using log1p and avoid encoding customer_id",
        required=True,
        max_length=500,
    )

    def __init__(
        self,
        backend: AutofitBackend,
        session_id: str,
        experiment: str,
        parent_view: ApprovalView,
    ) -> None:
        super().__init__()
        self.backend = backend
        self.session_id = session_id
        self.experiment = experiment
        self.parent_view = parent_view

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        try:
            res = await self.backend.decide(
                self.session_id,
                "edit",
                str(self.instruction.value),
                experiment=self.experiment,
            )
            self.parent_view.disable_all()
            if interaction.message:
                await interaction.message.edit(view=self.parent_view)
            await interaction.followup.send(
                f"✏️ **Edit sent** for `{self.experiment}` by {interaction.user.mention}: "
                f"_{self.instruction.value}_\n{res.get('text', '')}"
            )
        except BridgeError as exc:
            await interaction.followup.send(f"Failed to send edit: {exc}")


class ApprovalView(discord.ui.View):
    """Approve / Edit / Skip buttons for an experiment waiting at the review gate."""

    def __init__(
        self,
        backend: AutofitBackend,
        session_id: str,
        experiment: str,
        *,
        timeout: float = 3600.0,
    ) -> None:
        super().__init__(timeout=timeout)
        self.backend = backend
        self.session_id = session_id
        self.experiment = experiment

    def disable_all(self) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

    @discord.ui.button(label="Approve", emoji="✅", style=discord.ButtonStyle.success)
    async def approve_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.defer()
        try:
            res = await self.backend.decide(
                self.session_id, "approve", experiment=self.experiment
            )
            self.disable_all()
            await interaction.edit_original_response(view=self)
            await interaction.followup.send(
                f"✅ `{self.experiment}` approved by {interaction.user.mention}. {res.get('text', '')}"
            )
        except BridgeError as exc:
            await interaction.followup.send(f"Approve failed: {exc}")

    @discord.ui.button(label="Edit", emoji="✏️", style=discord.ButtonStyle.primary)
    async def edit_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.send_modal(
            EditExperimentModal(self.backend, self.session_id, self.experiment, self)
        )

    @discord.ui.button(label="Skip", emoji="⏭️", style=discord.ButtonStyle.secondary)
    async def skip_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.defer()
        try:
            res = await self.backend.decide(
                self.session_id, "skip", experiment=self.experiment
            )
            self.disable_all()
            await interaction.edit_original_response(view=self)
            await interaction.followup.send(
                f"⏭️ `{self.experiment}` skipped by {interaction.user.mention}. {res.get('text', '')}"
            )
        except BridgeError as exc:
            await interaction.followup.send(f"Skip failed: {exc}")


class ReportViewerView(discord.ui.View):
    """Interactive in-Discord multi-tab viewer so users never need to download HTML."""

    def __init__(
        self,
        backend: AutofitBackend,
        session_id: str,
        results: dict[str, Any],
        status: dict[str, Any],
        *,
        chart_filename: str | None = None,
        report_url: str | None = None,
        brief_dir: Path | None = None,
        context: str | None = None,
    ) -> None:
        super().__init__(timeout=None)
        self.backend = backend
        self.session_id = session_id
        self.results = results
        self.status = status
        self.chart_filename = chart_filename
        self.brief_dir = brief_dir
        self.context = context
        self._set_active("overview")
        if report_url:
            self.add_item(
                discord.ui.Button(
                    label="Open Full HTML Report",
                    emoji="🌐",
                    style=discord.ButtonStyle.link,
                    url=report_url,
                    row=1,
                )
            )

    def _set_active(self, active: str) -> None:
        mapping = {
            "overview": self.overview_btn,
            "experiments": self.experiments_btn,
            "ensemble": self.ensemble_btn,
            "diff": self.diff_btn,
            "failures": self.failures_btn,
        }
        for key, btn in mapping.items():
            btn.style = (
                discord.ButtonStyle.primary if key == active else discord.ButtonStyle.secondary
            )

    @discord.ui.button(label="Overview", emoji="📋", style=discord.ButtonStyle.primary)
    async def overview_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self._set_active("overview")
        embed = build_final_summary_embed(self.results, self.status)
        if self.chart_filename:
            embed.set_image(url=f"attachment://{self.chart_filename}")
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Experiments", emoji="🧪", style=discord.ButtonStyle.secondary)
    async def experiments_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self._set_active("experiments")
        embed = build_report_experiments_embed(self.results, self.status)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Ensemble", emoji="🧩", style=discord.ButtonStyle.secondary)
    async def ensemble_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self._set_active("ensemble")
        embed = build_report_ensemble_embed(self.results, self.status)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Winning Diff", emoji="📜", style=discord.ButtonStyle.secondary)
    async def diff_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self._set_active("diff")
        best = self.results.get("best") or self.status.get("best") or {}
        best_name = best.get("name")
        if not best_name:
            embed = discord.Embed(
                title="📜 Winning Diff",
                description="No winning experiment recorded yet.",
                color=0x95A5A6,
            )
            await interaction.response.edit_message(embed=embed, view=self)
            return
        await interaction.response.defer()
        try:
            diff_payload = await self.backend.diff(self.session_id, best_name)
            embed = build_diff_embed(diff_payload)
        except BridgeError as exc:
            embed = discord.Embed(
                title="📜 Winning Diff",
                description=f"Could not fetch diff for `{best_name}`: {exc}",
                color=0xED4245,
            )
        await interaction.edit_original_response(embed=embed, view=self)

    @discord.ui.button(label="What Failed", emoji="⚠️", style=discord.ButtonStyle.secondary)
    async def failures_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self._set_active("failures")
        embed = build_report_failures_embed(self.results, self.status)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(
        label="Download Shareable Report",
        emoji="📄",
        style=discord.ButtonStyle.success,
        row=1,
    )
    async def manager_brief_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.defer()
        import asyncio

        out_dir = self.brief_dir or Path("./bot_data/reports_shareable")
        html_path, md_path, blurb = await asyncio.to_thread(
            build_shareable_report,
            self.status,
            self.results,
            output_dir=out_dir,
            context=self.context,
        )
        await interaction.followup.send(
            content=blurb,
            files=[
                discord.File(html_path, filename=html_path.name),
                discord.File(md_path, filename=md_path.name),
            ],
        )
