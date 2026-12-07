# Draft GitHub Issue for `PriorLabs/autofit`

> Copy-paste onto https://github.com/PriorLabs/autofit/issues/new (and link the opened issue URL in your README & challenge submission!).

---

**Title:** Feature / DX: Pluggable LLM provider interface, accurate non-Claude report attribution, and extensible `host.VIA` origins

**Body:**

### Summary

While building a Discord bot integration on top of `autofit.session.control` and porting Autofit's agent loop to run on **Google Gemini 2.5 Flash** (via an OpenAI-compatible `/v1/chat/completions` shim), we were impressed by how cleanly `PriorLabs/autofit` already separates the core TabPFN modeling harness from the LLM layer (`core/agent.py` + `core/report_text.py`).

However, we hit **three small hardcoded constraints** that currently block clean third-party LLM providers and external chat/workflow integrations without workarounds:

---

### 1. Hardcoded Claude model allowlists cause misattributed HTML reports & errors for non-Claude providers

- **`src/autofit/core/agent.py` (lines 48, 79–92, 292–308):** `MODELS = ("claude-opus-5-5", "claude-fable-5-2")` and `model_id()` raise `ValueError` for any non-Claude model string, and `_PRICES` estimates cost using Claude Opus token rates even for free-tier or self-hosted models.
- **`src/autofit/core/report_text.py` (lines 30, 287–296, 320):** `report_model_id()` raises `ValueError` for any model name not starting with `"claude-"`.
- **`src/autofit/core/report_html.py` (line 554):** Renders `written by {text.get("model")}` using the configured Claude name.

**Observed reproduction (v0.1.1):**
1. Run an end-to-end Autofit session via a non-Claude shim on `PATH` (e.g., backed by `gemini-2.5-flash`).
2. `report_text.py` calls the shim, Gemini writes the summary and passes all 11 fact checks (`"11 numbers in the text, all found in the facts"`), **but** the generated HTML report still prints:
   > `written by claude-sonnet-5-5 · 11 numbers checked`
3. Passing `Autofit(model="gemini-2.5-flash", report_model="gemini-2.5-flash")` fails immediately:
   ```python
   from autofit.core.agent import model_id
   from autofit.core.report_text import report_model_id

   model_id("gemini-2.5-flash")        # ValueError: the agent runs on claude-opus-5-5 or claude-fable-5-2
   report_model_id("gemini-2.5-flash") # ValueError: the report text runs on a Claude model
   ```

**Suggested fix:**
- Support an optional `provider` / `agent_runner` abstraction (or `AUTOFIT_AGENT_BIN` / OpenAI-compatible provider backend) so non-Claude providers don't have to spoof `claude --version >= 2.1.328` via `PATH` (`src/autofit/prerequisites.py`, lines 46 & 197–222).
- Allow `report_text.py` to accept non-Claude model IDs (or read the actual model string returned in the JSON payload) so HTML reports accurately display `written by gemini-2.5-flash` (or `ollama/qwen2.5-coder`).

---

### 2. `host.VIA` rejects external integration origins (`discord`, `slack`, `api`, `bot`)

- **`src/autofit/session/host.py` (lines 110, 1320, 1996):**
  ```python
  VIA = ("card", "sidebar", "command", "cli", "mcp", "rule", "claude")
  if via is not None and via not in VIA:
      raise CommandError(f"unknown via {via!r}: one of {', '.join(VIA)}")
  ```

**Minimal repro (v0.1.1):**
```python
from autofit.session import control

# Inside a Discord/Slack bot wrapping autofit.session.control:
control.steer(session_id, "Try tenure / monthly_charges", via="discord")
# Raises: ControlError: unknown via 'discord': one of card, sidebar, command, cli, mcp, rule, claude
```

Because `host.py` enforces this closed tuple, external integrations built on `autofit.session.control` have to pass `via="cli"`, losing provenance in `status["control_changes"]` and session logs.

**Suggested fix:**
Either add `"bot"` / `"api"` / `"external"` to `VIA`, or accept any short alphanumeric identifier (e.g., `^[a-z0-9_-]{1,24}$`) for `via` so integrations like Slack/Discord bots, Airflow DAGs, and CI jobs preserve accurate audit provenance.

---

### Environment
- `autofit==0.1.1` (commit `0fb572a`)
- Python `3.11.11`, macOS Apple Silicon (`uv 0.13.5`)
- Repro / full Gemini shim & Discord integration repo: *(paste your GitHub repo link here)*
