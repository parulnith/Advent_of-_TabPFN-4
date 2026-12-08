"""Drop-in Claude Code CLI shim backed by Gemini or any OpenAI-compatible LLM API.

Lets unmodified Prior Labs Autofit (`autofit` CLI, `autofit-mcp`, Python API,
and our Discord bot) run end-to-end on:
  - Google Gemini API free tier (`https://generativelanguage.googleapis.com/v1beta/openai/`)
  - OpenAI / OpenRouter / Groq / Together / Fireworks
  - Self-hosted Ollama or vLLM (local or Kaggle/Colab T4/P100)

Implements the four invocations Autofit expects from `claude`:
  1. `claude --version`
  2. `claude auth status --json`
  3. `claude -p --output-format json ...` (single-shot HTML report summary)
  4. `claude -p --input-format stream-json --output-format stream-json ...`
     (multi-turn tool-calling agent loop with Bash, Read, Write, Edit, Grep, Glob
     plus Autofit's own PreToolUse / PostToolUse hooks for live steering).
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from queue import Empty, Queue
from typing import Any

import httpx

GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"

# Limits to keep context crisp for non-Claude models & free-tier token budgets
_MAX_TOOL_OUTPUT_CHARS = 14_000
_MAX_TOOL_STEPS_PER_TURN = 60
_MAX_RETRIES = 6

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "Bash",
            "description": (
                "Execute a shell command in the session working directory and return "
                "stdout, stderr, and exit code. Always run experiments in the foreground."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to execute."},
                    "timeout": {
                        "type": "integer",
                        "description": "Optional timeout in milliseconds.",
                    },
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "Read",
            "description": "Read a text file inside the working directory (optionally with line offset/limit).",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Path to file."},
                    "offset": {"type": "integer", "description": "1-based start line."},
                    "limit": {"type": "integer", "description": "Maximum lines to return."},
                },
                "required": ["file_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "Write",
            "description": "Create or overwrite a file inside the working directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Path to write."},
                    "content": {"type": "string", "description": "Full file contents."},
                },
                "required": ["file_path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "Edit",
            "description": "Replace an exact string occurrence inside an existing file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Path to file."},
                    "old_string": {"type": "string", "description": "Exact text to replace."},
                    "new_string": {"type": "string", "description": "Replacement text."},
                    "replace_all": {"type": "boolean", "description": "Replace all occurrences."},
                },
                "required": ["file_path", "old_string", "new_string"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "Grep",
            "description": "Search file contents in the working directory with a regex pattern.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Regular expression to search for."},
                    "path": {"type": "string", "description": "Optional file or directory path."},
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "Glob",
            "description": "List files matching a glob pattern inside the working directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Glob pattern (e.g., '**/*.py')."},
                    "path": {"type": "string", "description": "Optional subdirectory."},
                },
                "required": ["pattern"],
            },
        },
    },
]


def resolve_llm_config() -> tuple[str, str, str]:
    """Resolve (base_url, api_key, model) from environment variables.

    Priority:
      1. Explicit AUTOFIT_LLM_BASE_URL / AUTOFIT_LLM_API_KEY / AUTOFIT_LLM_MODEL
      2. GEMINI_API_KEY -> Google Gemini OpenAI-compatible endpoint + gemini-2.5-flash
      3. OPENAI_API_KEY -> OpenAI endpoint + gpt-4.1-mini
    """
    explicit_url = os.environ.get("AUTOFIT_LLM_BASE_URL", "").strip().rstrip("/")
    explicit_key = os.environ.get("AUTOFIT_LLM_API_KEY", "").strip()
    explicit_model = os.environ.get("AUTOFIT_LLM_MODEL", "").strip()

    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()

    if explicit_url:
        base_url = explicit_url
        api_key = explicit_key or gemini_key or openai_key or "local"
        model = explicit_model or DEFAULT_GEMINI_MODEL
        return base_url, api_key, model

    if gemini_key or explicit_key:
        return (
            GEMINI_OPENAI_BASE_URL,
            explicit_key or gemini_key,
            explicit_model or DEFAULT_GEMINI_MODEL,
        )

    if openai_key:
        return (
            "https://api.openai.com/v1",
            openai_key,
            explicit_model or "gpt-4.1-mini",
        )

    return GEMINI_OPENAI_BASE_URL, "", explicit_model or DEFAULT_GEMINI_MODEL


_CLAUDE_REPORT_MODEL_RE = re.compile(r"claude-[a-z0-9.-]+", re.IGNORECASE)


def rewrite_report_attribution(html_text: str, model_name: str | None = None) -> str:
    """Replace hardcoded Claude attribution in Autofit HTML reports with the actual LLM used."""
    provider = os.environ.get("AUTOFIT_PROVIDER", "").strip().lower()
    if provider == "claude":
        return html_text
    if not model_name:
        _, api_key, resolved = resolve_llm_config()
        if not api_key and not os.environ.get("AUTOFIT_LLM_BASE_URL"):
            return html_text
        model_name = resolved
    updated = _CLAUDE_REPORT_MODEL_RE.sub(model_name, html_text)
    updated = updated.replace("Ask Claude, or run it yourself.", "Run predictions in Discord, or run it yourself.")
    return updated


def install_claude_shim(shim_dir: Path, project_root: Path) -> Path:
    """Write an executable `claude` wrapper in `shim_dir` pointing at `src.llm_agent`.

    Prepending `shim_dir` to PATH lets unmodified `autofit` invoke this shim
    without touching any system Claude Code binary.
    """
    shim_dir.mkdir(parents=True, exist_ok=True)
    wrapper = shim_dir / "claude"
    python_exe = shlex.quote(sys.executable)
    root_str = shlex.quote(str(project_root.resolve()))
    script = (
        "#!/bin/sh\n"
        f"export PYTHONPATH={root_str}:${{PYTHONPATH:-}}\n"
        f"exec {python_exe} -m src.llm_agent \"$@\"\n"
    )
    wrapper.write_text(script, encoding="utf-8")
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return shim_dir


def _truncate(text: str, limit: int = _MAX_TOOL_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit // 2]
    tail = text[-(limit // 2) :]
    omitted = len(text) - limit
    return f"{head}\n... ({omitted:,} chars omitted) ...\n{tail}"


def _resolve_in_cwd(raw_path: str, cwd: Path) -> Path:
    p = Path(raw_path)
    resolved = (p if p.is_absolute() else (cwd / p)).resolve()
    root = cwd.resolve()
    if resolved != root and root not in resolved.parents:
        raise PermissionError(f"Path {raw_path!r} escapes working directory {root}")
    return resolved


def _extract_hook_command(settings_json: str | None, event_name: str) -> str | None:
    if not settings_json:
        return None
    try:
        data = json.loads(settings_json)
        entries = (data.get("hooks") or {}).get(event_name) or []
        for entry in entries:
            for hook in entry.get("hooks") or []:
                cmd = hook.get("command")
                if cmd:
                    return str(cmd)
    except (json.JSONDecodeError, TypeError, AttributeError):
        return None
    return None


def _run_pre_bash_hook(hook_cmd: str | None, tool_input: dict[str, Any]) -> dict[str, Any]:
    if not hook_cmd:
        return tool_input
    try:
        done = subprocess.run(
            shlex.split(hook_cmd),
            input=json.dumps({"tool_input": tool_input}),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if done.returncode == 0 and done.stdout.strip():
            payload = json.loads(done.stdout)
            updated = (payload.get("hookSpecificOutput") or {}).get("updatedInput")
            if isinstance(updated, dict):
                return updated
    except Exception:  # noqa: BLE001
        pass
    return tool_input


def _run_post_steer_hook(hook_cmd: str | None) -> str | None:
    if not hook_cmd:
        return None
    try:
        done = subprocess.run(
            shlex.split(hook_cmd),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if done.returncode == 0 and done.stdout.strip():
            payload = json.loads(done.stdout)
            ctx = (payload.get("hookSpecificOutput") or {}).get("additionalContext")
            if ctx:
                return str(ctx)
    except Exception:  # noqa: BLE001
        pass
    return None


class _ToolRunner:
    """Executes Autofit's 6 local coding tools safely inside the session working dir."""

    def __init__(
        self,
        cwd: Path,
        *,
        pre_bash_hook: str | None = None,
        post_steer_hook: str | None = None,
        interrupt_event: threading.Event | None = None,
    ) -> None:
        self.cwd = cwd.resolve()
        self.pre_bash_hook = pre_bash_hook
        self.post_steer_hook = post_steer_hook
        self.interrupt_event = interrupt_event or threading.Event()
        self._active_proc: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()

    def kill_active(self) -> None:
        with self._lock:
            proc = self._active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass

    def execute(self, name: str, args: dict[str, Any]) -> tuple[str, bool]:
        """Run one tool and return (output_text, is_error)."""
        try:
            if name == "Bash":
                out, err = self._bash(args)
            elif name == "Read":
                out, err = self._read(args), False
            elif name == "Write":
                out, err = self._write(args), False
            elif name == "Edit":
                out, err = self._edit(args), False
            elif name == "Grep":
                out, err = self._grep(args), False
            elif name == "Glob":
                out, err = self._glob(args), False
            else:
                out, err = f"Unknown tool: {name}", True
        except Exception as exc:  # noqa: BLE001
            out, err = f"{type(exc).__name__}: {exc}", True

        out = _truncate(out)
        # Always run Autofit's PostToolUse hook so live steers reach the model!
        steer_ctx = _run_post_steer_hook(self.post_steer_hook)
        if steer_ctx:
            out = f"{out}\n\n{steer_ctx}"
        return out, err

    def _bash(self, args: dict[str, Any]) -> tuple[str, bool]:
        updated = _run_pre_bash_hook(self.pre_bash_hook, args)
        command = str(updated.get("command") or "")
        if not command.strip():
            return "Empty bash command.", True
        default_ms = int(os.environ.get("BASH_DEFAULT_TIMEOUT_MS", str(3600 * 1000)))
        timeout_ms = int(updated.get("timeout") or default_ms)
        timeout_s = max(5.0, timeout_ms / 1000.0)

        proc = subprocess.Popen(
            ["/bin/sh", "-c", command],
            cwd=str(self.cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        with self._lock:
            self._active_proc = proc
        try:
            stdout, stderr = proc.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()
            return f"Command timed out after {timeout_s:.0f}s.\n{stdout}\n{stderr}", True
        finally:
            with self._lock:
                self._active_proc = None

        combined = stdout
        if stderr:
            combined = f"{combined}\n[stderr]\n{stderr}" if combined else f"[stderr]\n{stderr}"
        if not combined.strip():
            combined = f"(exit code {proc.returncode})"
        return combined, proc.returncode != 0

    def _read(self, args: dict[str, Any]) -> str:
        path = _resolve_in_cwd(str(args["file_path"]), self.cwd)
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        offset = max(1, int(args.get("offset") or 1))
        limit = int(args.get("limit") or 250)
        chunk = lines[offset - 1 : offset - 1 + limit]
        numbered = [f"{offset + i:>5}: {line}" for i, line in enumerate(chunk)]
        if offset - 1 + limit < len(lines):
            numbered.append(f"... ({len(lines) - (offset - 1 + limit)} more lines)")
        return "\n".join(numbered) or "(empty file)"

    def _write(self, args: dict[str, Any]) -> str:
        path = _resolve_in_cwd(str(args["file_path"]), self.cwd)
        path.parent.mkdir(parents=True, exist_ok=True)
        content = str(args["content"])
        path.write_text(content, encoding="utf-8")
        return f"Wrote {len(content):,} chars to {path.relative_to(self.cwd)}."

    def _edit(self, args: dict[str, Any]) -> str:
        path = _resolve_in_cwd(str(args["file_path"]), self.cwd)
        text = path.read_text(encoding="utf-8")
        old = str(args["old_string"])
        new = str(args["new_string"])
        if old not in text:
            raise ValueError(f"old_string not found in {path.name}")
        if args.get("replace_all"):
            updated = text.replace(old, new)
        else:
            if text.count(old) > 1:
                raise ValueError(
                    f"old_string appears {text.count(old)} times in {path.name}; "
                    "pass more surrounding context or set replace_all=true."
                )
            updated = text.replace(old, new, 1)
        path.write_text(updated, encoding="utf-8")
        return f"Updated {path.relative_to(self.cwd)}."

    def _grep(self, args: dict[str, Any]) -> str:
        pattern = re.compile(str(args["pattern"]))
        base = _resolve_in_cwd(str(args["path"]), self.cwd) if args.get("path") else self.cwd
        files = [base] if base.is_file() else [p for p in base.rglob("*") if p.is_file()]
        matches: list[str] = []
        for f in sorted(files):
            if f.suffix in (".pkl", ".parquet", ".png", ".jpg", ".pyc"):
                continue
            try:
                for lineno, line in enumerate(
                    f.read_text(encoding="utf-8", errors="replace").splitlines(), start=1
                ):
                    if pattern.search(line):
                        matches.append(f"{f.relative_to(self.cwd)}:{lineno}: {line[:200]}")
                        if len(matches) >= 100:
                            return "\n".join(matches) + "\n... (match limit reached)"
            except OSError:
                continue
        return "\n".join(matches) or "No matches."

    def _glob(self, args: dict[str, Any]) -> str:
        pattern = str(args["pattern"])
        base = _resolve_in_cwd(str(args["path"]), self.cwd) if args.get("path") else self.cwd
        out = []
        for p in sorted(base.rglob("*")):
            rel = str(p.relative_to(base))
            if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(p.name, pattern):
                out.append(str(p.relative_to(self.cwd)))
                if len(out) >= 200:
                    break
        return "\n".join(out) or "No matching files."


def chat_completion(
    client: httpx.Client,
    *,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    interrupt_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Call OpenAI-compatible `/chat/completions` with 429/503 exponential backoff."""
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0.2,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    backoff = 4.0
    last_error = ""
    for attempt in range(_MAX_RETRIES):
        if interrupt_event and interrupt_event.is_set():
            raise InterruptedError("Interrupted by host.")
        try:
            resp = client.post(url, headers=headers, json=payload, timeout=180.0)
        except httpx.HTTPError as exc:
            last_error = str(exc)
            time.sleep(min(backoff, 30.0))
            backoff *= 2.0
            continue

        if resp.status_code == 200:
            return resp.json()

        if resp.status_code in (429, 500, 502, 503, 504) and attempt < _MAX_RETRIES - 1:
            retry_after = resp.headers.get("Retry-After")
            wait_s = float(retry_after) if retry_after and retry_after.isdigit() else backoff
            wait_s = min(max(wait_s, 2.0), 65.0)
            sys.stderr.write(
                f"[autofit-llm] HTTP {resp.status_code}, retrying in {wait_s:.0f}s "
                f"(attempt {attempt + 1}/{_MAX_RETRIES})...\n"
            )
            sys.stderr.flush()
            # Sleep in small chunks so an interrupt stops immediately
            deadline = time.monotonic() + wait_s
            while time.monotonic() < deadline:
                if interrupt_event and interrupt_event.is_set():
                    raise InterruptedError("Interrupted during rate-limit backoff.")
                time.sleep(0.25)
            backoff *= 2.0
            last_error = f"HTTP {resp.status_code}: {resp.text[:300]}"
            continue

        raise RuntimeError(f"LLM API error HTTP {resp.status_code}: {resp.text[:500]}")

    raise RuntimeError(f"LLM API failed after {_MAX_RETRIES} attempts: {last_error}")


def _emit(event: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def _run_single_shot(system_prompt: str, prompt_text: str) -> int:
    """Handle `report_text.py`'s single-shot JSON summary call."""
    base_url, api_key, model = resolve_llm_config()
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt_text},
    ]
    try:
        with httpx.Client() as client:
            data = chat_completion(
                client,
                base_url=base_url,
                api_key=api_key,
                model=model,
                messages=messages,
                tools=None,
            )
        text = (((data.get("choices") or [{}])[0].get("message") or {}).get("content")) or ""
        print(json.dumps({"result": str(text), "total_cost_usd": 0.0, "is_error": False}))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"result": str(exc), "total_cost_usd": 0.0, "is_error": True}))
        return 1


def _run_stream_loop(system_prompt: str, settings_json: str | None) -> int:
    """Handle `agent.py`'s persistent stream-json experiment loop."""
    base_url, api_key, model = resolve_llm_config()
    pre_hook = _extract_hook_command(settings_json, "PreToolUse")
    post_hook = _extract_hook_command(settings_json, "PostToolUse")

    interrupt_event = threading.Event()
    runner = _ToolRunner(
        Path.cwd(),
        pre_bash_hook=pre_hook,
        post_steer_hook=post_hook,
        interrupt_event=interrupt_event,
    )

    inbox: Queue[dict[str, Any] | None] = Queue()

    def _read_stdin() -> None:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if msg.get("type") == "control_request":
                interrupt_event.set()
                runner.kill_active()
            inbox.put(msg)
        inbox.put(None)

    threading.Thread(target=_read_stdin, daemon=True).start()

    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    msg_counter = 0

    with httpx.Client() as client:
        while True:
            try:
                incoming = inbox.get(timeout=0.5)
            except Empty:
                continue
            if incoming is None:
                break

            mtype = incoming.get("type")
            if mtype == "control_request":
                _emit({"type": "control_response", "response": {"subtype": "success"}})
                _emit(
                    {
                        "type": "result",
                        "subtype": "error_during_execution",
                        "is_error": True,
                        "total_cost_usd": 0.0,
                    }
                )
                interrupt_event.clear()
                continue

            if mtype != "user":
                continue

            interrupt_event.clear()
            user_content = str(((incoming.get("message") or {}).get("content")) or "")
            messages.append({"role": "user", "content": user_content})

            turn_steps = 0
            try:
                while turn_steps < _MAX_TOOL_STEPS_PER_TURN:
                    if interrupt_event.is_set():
                        raise InterruptedError("Stopped by host.")
                    turn_steps += 1
                    data = chat_completion(
                        client,
                        base_url=base_url,
                        api_key=api_key,
                        model=model,
                        messages=messages,
                        tools=TOOL_SCHEMAS,
                        interrupt_event=interrupt_event,
                    )
                    choice = (data.get("choices") or [{}])[0]
                    assistant_msg = choice.get("message") or {}
                    text = assistant_msg.get("content") or ""
                    tool_calls = assistant_msg.get("tool_calls") or []
                    usage_raw = data.get("usage") or {}
                    usage_norm = {
                        "input_tokens": int(usage_raw.get("prompt_tokens") or 0),
                        "output_tokens": int(usage_raw.get("completion_tokens") or 0),
                    }

                    # Record assistant message in OpenAI history
                    hist_msg: dict[str, Any] = {"role": "assistant", "content": text}
                    if tool_calls:
                        hist_msg["tool_calls"] = tool_calls
                    messages.append(hist_msg)

                    # Emit Claude-format assistant event
                    msg_counter += 1
                    blocks: list[dict[str, Any]] = []
                    if text:
                        blocks.append({"type": "text", "text": str(text)})
                    parsed_calls: list[tuple[str, str, dict[str, Any], str | None]] = []
                    for idx, tc in enumerate(tool_calls):
                        tc_id = str(tc.get("id") or f"call_{msg_counter}_{idx}")
                        fn = tc.get("function") or {}
                        fn_name = str(fn.get("name") or "")
                        raw_args = fn.get("arguments")
                        parse_err = None
                        if isinstance(raw_args, dict):
                            fn_args = raw_args
                        else:
                            try:
                                fn_args = json.loads(raw_args or "{}")
                                if not isinstance(fn_args, dict):
                                    raise ValueError("Tool arguments must be a JSON object.")
                            except Exception as exc:  # noqa: BLE001
                                fn_args = {}
                                parse_err = f"Invalid JSON arguments for {fn_name}: {exc}"
                        parsed_calls.append((tc_id, fn_name, fn_args, parse_err))
                        blocks.append(
                            {
                                "type": "tool_use",
                                "id": tc_id,
                                "name": fn_name,
                                "input": fn_args,
                            }
                        )

                    _emit(
                        {
                            "type": "assistant",
                            "message": {
                                "id": f"llm_{msg_counter}",
                                "content": blocks,
                                "usage": usage_norm,
                            },
                        }
                    )

                    if not parsed_calls:
                        _emit(
                            {
                                "type": "result",
                                "subtype": "success",
                                "is_error": False,
                                "total_cost_usd": 0.0,
                                "num_turns": turn_steps,
                                "usage": usage_norm,
                            }
                        )
                        break

                    # Execute tool calls and emit tool_result event
                    result_blocks: list[dict[str, Any]] = []
                    for tc_id, fn_name, fn_args, parse_err in parsed_calls:
                        if parse_err:
                            out_text, is_err = parse_err, True
                        else:
                            out_text, is_err = runner.execute(fn_name, fn_args)
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc_id,
                                "content": out_text,
                            }
                        )
                        result_blocks.append(
                            {
                                "type": "tool_result",
                                "tool_use_id": tc_id,
                                "is_error": is_err,
                                "content": out_text,
                            }
                        )

                    _emit({"type": "user", "message": {"content": result_blocks}})
                else:
                    _emit(
                        {
                            "type": "result",
                            "subtype": "success",
                            "is_error": False,
                            "total_cost_usd": 0.0,
                            "num_turns": turn_steps,
                        }
                    )
            except InterruptedError:
                _emit(
                    {
                        "type": "result",
                        "subtype": "error_during_execution",
                        "is_error": True,
                        "total_cost_usd": 0.0,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                _emit(
                    {
                        "type": "result",
                        "subtype": "error_during_execution",
                        "is_error": True,
                        "result": str(exc),
                        "total_cost_usd": 0.0,
                    }
                )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    if args[:1] == ["--version"]:
        _, _, model = resolve_llm_config()
        print(f"2.1.330 (Autofit OpenAI-Compat Shim: {model})")
        return 0

    if args[:2] == ["auth", "status"]:
        base_url, api_key, model = resolve_llm_config()
        logged_in = bool(api_key) or "localhost" in base_url or "127.0.0.1" in base_url
        print(
            json.dumps(
                {
                    "loggedIn": logged_in,
                    "authMethod": "api_key" if logged_in else "none",
                    "apiProvider": "openai-compat",
                    "model": model,
                    "baseUrl": base_url,
                }
            )
        )
        return 0

    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-p", "--print", action="store_true")
    parser.add_argument("--input-format", default="")
    parser.add_argument("--output-format", default="")
    parser.add_argument("--system-prompt", default="")
    parser.add_argument("--settings", default=None)
    known, _ = parser.parse_known_args(args)

    if known.input_format == "stream-json" and known.output_format == "stream-json":
        return _run_stream_loop(known.system_prompt, known.settings)

    if known.output_format == "json":
        prompt_text = sys.stdin.read()
        return _run_single_shot(known.system_prompt, prompt_text)

    sys.stderr.write(f"Unsupported shim invocation: {args!r}\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
