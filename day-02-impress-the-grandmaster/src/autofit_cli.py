"""Run any unmodified `autofit` CLI command backed by Gemini / OpenAI-compatible LLMs.

Example:
    uv run python -m src.autofit_cli doctor
    uv run python -m src.autofit_cli start examples/sample_telco_train.csv --target churn
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

from src.main import activate_llm_shim


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = list(sys.argv[1:] if argv is None else argv)
    data_dir = Path(os.environ.get("AUTOFIT_BOT_DATA_DIR", "./bot_data")).expanduser().resolve()
    activate_llm_shim(data_dir)
    cmd = [sys.executable, "-m", "autofit.session.cli", *args]
    return subprocess.call(cmd, env=os.environ)


if __name__ == "__main__":
    raise SystemExit(main())
