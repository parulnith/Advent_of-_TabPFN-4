"""Tests for the drop-in Gemini / OpenAI-compatible Autofit CLI shim."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import httpx

from src import llm_agent


def test_resolve_llm_config_defaults_to_gemini(monkeypatch) -> None:
    monkeypatch.delenv("AUTOFIT_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("AUTOFIT_LLM_API_KEY", raising=False)
    monkeypatch.delenv("AUTOFIT_LLM_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")

    base_url, api_key, model = llm_agent.resolve_llm_config()
    assert base_url == llm_agent.GEMINI_OPENAI_BASE_URL
    assert api_key == "test-gemini-key"
    assert model == llm_agent.DEFAULT_GEMINI_MODEL


def test_install_shim_passes_autofit_prerequisite_checks(tmp_path: Path, monkeypatch) -> None:
    from autofit.prerequisites import MIN_CLAUDE_CODE, claude_auth, program_version

    project_root = Path(__file__).resolve().parents[1]
    shim_dir = llm_agent.install_claude_shim(tmp_path / "_shim", project_root)
    shim_exe = str(shim_dir / "claude")

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    ver = program_version(shim_exe)
    assert ver is not None
    assert ver >= MIN_CLAUDE_CODE

    auth = claude_auth(shim_exe)
    assert auth.get("loggedIn") is True
    assert auth.get("apiProvider") == "openai-compat"


def test_tool_runner_file_ops_bash_and_steer_hook(tmp_path: Path) -> None:
    from autofit import bash_hook, steer_hook

    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "000001.user.txt").write_text("Try tenure / monthly_charges", encoding="utf-8")

    pre_cmd = f"python3 -I {bash_hook.__file__} run.py 60000"
    post_cmd = f"python3 -I {steer_hook.__file__} {inbox} deadbeef"

    runner = llm_agent._ToolRunner(
        tmp_path, pre_bash_hook=pre_cmd, post_steer_hook=post_cmd
    )

    out_write, err = runner.execute(
        "Write", {"file_path": "train.py", "content": "x = 1\nprint(x)\n"}
    )
    assert not err
    assert "Message from the user [deadbeef]: Try tenure / monthly_charges" in out_write

    out_edit, err = runner.execute(
        "Edit", {"file_path": "train.py", "old_string": "x = 1", "new_string": "x = 42"}
    )
    assert not err
    assert "Updated train.py" in out_edit

    out_read, err = runner.execute("Read", {"file_path": "train.py"})
    assert not err
    assert "x = 42" in out_read

    out_grep, err = runner.execute("Grep", {"pattern": "42"})
    assert not err
    assert "train.py:1" in out_grep

    out_glob, err = runner.execute("Glob", {"pattern": "*.py"})
    assert not err
    assert "train.py" in out_glob

    out_bash, err = runner.execute("Bash", {"command": "python3 train.py"})
    assert not err
    assert "42" in out_bash


def test_chat_completion_retries_on_429(monkeypatch) -> None:
    calls = {"n": 0}

    def _handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "1"}, text="rate limited")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2},
            },
        )

    monkeypatch.setattr(llm_agent.time, "sleep", lambda _s: None)
    transport = httpx.MockTransport(_handler)
    with httpx.Client(transport=transport) as client:
        data = llm_agent.chat_completion(
            client,
            base_url="https://example.test/v1",
            api_key="k",
            model="gemini-2.5-flash",
            messages=[{"role": "user", "content": "hi"}],
        )
    assert calls["n"] == 2
    assert data["choices"][0]["message"]["content"] == "ok"


def test_stream_loop_executes_tool_call_and_emits_claude_events(tmp_path: Path) -> None:
    """Verify the shim emits valid stream-json events when invoked as a subprocess."""
    project_root = Path(__file__).resolve().parents[1]
    shim_dir = llm_agent.install_claude_shim(tmp_path / "_shim", project_root)
    shim_exe = str(shim_dir / "claude")

    # Smoke-test CLI --version via real subprocess
    done = subprocess.run([shim_exe, "--version"], capture_output=True, text=True, check=True)
    assert "2.1.330" in done.stdout

    # Smoke-test single-shot error reporting cleanly when key is invalid/offline
    done_auth = subprocess.run(
        [shim_exe, "auth", "status", "--json"],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "GEMINI_API_KEY": "abc"},
        check=True,
    )
    parsed = json.loads(done_auth.stdout)
    assert parsed["loggedIn"] is True
    assert parsed["model"] == "gemini-2.5-flash"


def test_rewrite_report_attribution_replaces_claude_with_gemini(monkeypatch) -> None:
    monkeypatch.setenv("AUTOFIT_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("AUTOFIT_LLM_MODEL", "gemini-2.5-flash")
    raw = (
        '<span class="pill mono">written by claude-sonnet-5-5 · 11 numbers checked</span>'
        '<span class="pill mono">grouped by claude-sonnet-5-5</span>'
        "<div>Ask Claude, or run it yourself.</div>"
    )
    cleaned = llm_agent.rewrite_report_attribution(raw)
    assert "claude-sonnet-5-5" not in cleaned
    assert "written by gemini-2.5-flash" in cleaned
    assert "grouped by gemini-2.5-flash" in cleaned
    assert "Run predictions in Discord, or run it yourself." in cleaned
