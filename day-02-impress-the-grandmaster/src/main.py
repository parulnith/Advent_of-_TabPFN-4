"""CLI entrypoint for the Autofit Discord Bot."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from src.autofit_bridge import MockAutofitBackend, RealAutofitBackend
from src.bot import AutofitDiscordBot
from src.llm_agent import install_claude_shim, resolve_llm_config


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="autofit-bot",
        description="Run the Autofit Discord Bot (Gemini/OpenAI-compat, Claude, or --mock).",
    )
    parser.add_argument(
        "--provider",
        default=None,
        choices=("gemini", "openai-compat", "claude", "mock"),
        help=(
            "LLM backend for Autofit's agent loop. Defaults to 'gemini' when GEMINI_API_KEY "
            "or AUTOFIT_LLM_BASE_URL is set, else 'claude'."
        ),
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override LLM model for gemini/openai-compat (default: gemini-2.5-flash).",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Shortcut for --provider mock (zero-cost local simulator).",
    )
    parser.add_argument(
        "--step-interval",
        type=float,
        default=4.0,
        help="Seconds between simulated experiments in --mock mode (default: 4.0).",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        help="Logging verbosity.",
    )
    return parser.parse_args(argv)


def activate_llm_shim(data_dir: Path, *, model_override: str | None = None) -> tuple[str, str]:
    """Install the OpenAI-compatible `claude` shim and prepend it to PATH."""
    if model_override:
        os.environ["AUTOFIT_LLM_MODEL"] = model_override
    project_root = Path(__file__).resolve().parents[1]
    shim_dir = install_claude_shim(data_dir / "_shim_bin", project_root)
    os.environ["PATH"] = f"{shim_dir}:{os.environ.get('PATH', '')}"
    base_url, _, model = resolve_llm_config()
    return base_url, model


def main(argv: list[str] | None = None) -> None:
    load_dotenv()
    args = parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger = logging.getLogger("autofit_bot")

    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    if not token or token == "your_discord_bot_token_here":
        print(
            "Error: DISCORD_BOT_TOKEN is not set. Copy .env.example to .env and add your bot token.",
            file=sys.stderr,
        )
        sys.exit(1)

    guild_raw = os.environ.get("DISCORD_GUILD_ID", "").strip()
    guild_id = int(guild_raw) if guild_raw.isdigit() else None
    data_dir = Path(os.environ.get("AUTOFIT_BOT_DATA_DIR", "./bot_data")).expanduser().resolve()
    default_iters = int(os.environ.get("AUTOFIT_DEFAULT_MAX_ITERATIONS", "8"))
    default_cost = float(os.environ.get("AUTOFIT_DEFAULT_MAX_COST_USD", "1.0"))
    report_port = int(os.environ.get("AUTOFIT_REPORT_PORT", "8765"))
    report_base_url = os.environ.get("AUTOFIT_REPORT_BASE_URL", "").strip() or None

    provider = args.provider
    if args.mock:
        provider = "mock"
    elif provider is None:
        env_provider = os.environ.get("AUTOFIT_PROVIDER", "").strip().lower()
        if env_provider in ("gemini", "openai-compat", "claude", "mock"):
            provider = env_provider
        elif os.environ.get("GEMINI_API_KEY", "").strip() or os.environ.get(
            "AUTOFIT_LLM_BASE_URL", ""
        ).strip():
            provider = "gemini"
        else:
            provider = "claude"

    if provider == "mock":
        backend = MockAutofitBackend(data_dir / "mock_sessions", step_interval_s=args.step_interval)
        logger.info("Starting Discord bot with MOCK Autofit backend")
    else:
        if provider in ("gemini", "openai-compat"):
            base_url, model = activate_llm_shim(data_dir, model_override=args.model)
            logger.info(
                "Activated OpenAI-compatible Autofit shim (provider=%s, model=%s, base_url=%s)",
                provider,
                model,
                base_url,
            )
        backend = RealAutofitBackend()

    bot = AutofitDiscordBot(
        backend,
        data_dir=data_dir,
        guild_id=guild_id,
        default_max_iterations=default_iters,
        default_max_cost_usd=default_cost,
        report_port=report_port,
        report_base_url=report_base_url,
    )
    bot.run(token)


if __name__ == "__main__":
    main()
