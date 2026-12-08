"""Lightweight built-in HTTP server for clickable Live & Final Autofit HTML reports."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from aiohttp import web

from src.autofit_bridge import AutofitBackend
from src.llm_agent import rewrite_report_attribution

logger = logging.getLogger("autofit_bot.report_server")

_WAITING_HTML = """<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta http-equiv="refresh" content="3">
<title>Autofit Session {sid}</title>
<style>
  body {{ font-family: system-ui, sans-serif; background: #1e1f22; color: #f2f3f5;
         display: grid; place-items: center; height: 100vh; margin: 0; }}
  .card {{ background: #2b2d31; padding: 2rem 2.5rem; border-radius: 12px; text-align: center; }}
</style></head>
<body><div class="card">
  <h2>Autofit Session <code>{sid}</code></h2>
  <p>Setting up folds and baseline… this page refreshes automatically.</p>
</div></body></html>"""


class ReportServer:
    """Serves Autofit's `autofit-live-*.html` and `autofit-report-*.html` over HTTP."""

    def __init__(
        self,
        backend: AutofitBackend,
        *,
        host: str = "127.0.0.1",
        port: int = 8765,
        public_base_url: str | None = None,
    ) -> None:
        self.backend = backend
        self.host = host
        self.port = port
        self._public_base = (public_base_url or f"http://{host}:{port}").rstrip("/")
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None

    @property
    def base_url(self) -> str:
        return self._public_base

    def live_url(self, session_id: str) -> str:
        return f"{self.base_url}/live/{session_id}"

    def report_url(self, session_id: str) -> str:
        return f"{self.base_url}/report/{session_id}"

    async def start(self) -> None:
        app = web.Application()
        app.router.add_get("/live/{session_id}", self._handle_live)
        app.router.add_get("/report/{session_id}", self._handle_report)
        app.router.add_get("/health", lambda _req: web.Response(text="ok"))

        self._runner = web.AppRunner(app)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, self.host, self.port)
        try:
            await self._site.start()
            logger.info("Live report server listening at %s", self.base_url)
        except OSError as exc:
            logger.warning("Could not bind report server on %s:%s (%s)", self.host, self.port, exc)
            await self.stop()

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
            self._site = None

    async def _serve_session_html(
        self, session_id: str, *, prefer_final: bool
    ) -> web.StreamResponse:
        try:
            st: dict[str, Any] = await self.backend.status(session_id, all_experiments=False)
        except Exception:  # noqa: BLE001
            return web.Response(status=404, text=f"Session {session_id!r} not found.")

        candidates = (
            [st.get("report"), st.get("live")]
            if prefer_final
            else [st.get("live"), st.get("report")]
        )
        for raw_path in candidates:
            if raw_path and Path(str(raw_path)).is_file():
                html = Path(str(raw_path)).read_text(encoding="utf-8", errors="replace")
                html = rewrite_report_attribution(html)
                return web.Response(
                    text=html,
                    content_type="text/html",
                    headers={"Cache-Control": "no-store"},
                )

        return web.Response(
            text=_WAITING_HTML.format(sid=session_id),
            content_type="text/html",
            headers={"Cache-Control": "no-store"},
        )

    async def _handle_live(self, request: web.Request) -> web.StreamResponse:
        sid = request.match_info["session_id"]
        return await self._serve_session_html(sid, prefer_final=False)

    async def _handle_report(self, request: web.Request) -> web.StreamResponse:
        sid = request.match_info["session_id"]
        return await self._serve_session_html(sid, prefer_final=True)
