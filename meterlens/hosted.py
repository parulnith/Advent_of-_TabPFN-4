"""Prior Labs MCP transport. Never executes tool-supplied shell commands."""

import asyncio
import hashlib
import json
import re
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit
import httpx
import numpy as np
import pandas as pd
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import prior_auth

COURSE = Path(__file__).resolve().parent / ".deps/tabpfn-agent"
SERVER = json.loads((COURSE / ".mcp.json").read_text())["mcpServers"]["tabpfn"]["url"]
if SERVER != prior_auth.SERVER:
    raise RuntimeError("Unexpected MCP endpoint")
REQUIRED = {
    "prepare_train_set_upload",
    "fit",
    "get_fit_status",
    "prepare_test_set_upload",
    "predict",
}
CACHE = {}


class HandoffError(Exception):
    pass


class SignInRequired(HandoffError):
    pass


def unpack(response):
    if response.isError:
        raise HandoffError("The MCP tool rejected this request.")
    if response.structuredContent:
        return response.structuredContent
    parts = [part.text for part in response.content if part.type == "text"]
    try:
        return json.loads("".join(parts))
    except ValueError:
        raise HandoffError("Unexpected MCP response. Expected JSON.") from None


def field(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            found = field(v, key)
            if found is not None:
                return found
    if isinstance(obj, list):
        for v in obj:
            found = field(v, key)
            if found is not None:
                return found


def storage_url(value):
    found = re.findall(r"""https://[^\s'"<>]+""", str(value))
    if len(found) != 1:
        raise HandoffError("Expected one signed storage link.")
    parsed = urlsplit(found[0])
    approved = parsed.netloc == "p2or-datasets-prod.storage.googleapis.com" or (
        parsed.netloc == "storage.googleapis.com" and parsed.path.startswith("/p2or-datasets-prod/")
    )
    if (
        not approved
        or ".." in parsed.path
        or not parsed.query
    ):
        raise HandoffError("MeterLens blocked an unexpected file location. The transfer was stopped.")
    return found[0]


def upload_url(obj, role):
    candidates = []

    def walk(node, path):
        if isinstance(node, dict):
            for key, val in node.items():
                walk(val, path + " " + str(key))
        elif isinstance(node, list):
            for val in node:
                walk(val, path)
        elif (
            isinstance(node, str)
            and "https://" in node
            and role in (path + " " + node).lower()
        ):
            candidates.append(node)

    walk(obj, "")
    if len(candidates) != 1:
        raise HandoffError("Missing or ambiguous signed upload for " + role)
    return storage_url(candidates[0]), candidates[0]


async def upload(http, reply, role, content):
    url, cmd = upload_url(reply, role)
    headers = {}
    match = re.search(r"content-type:\s*([^'\"\s]+)", cmd, re.I)
    if match:
        headers["Content-Type"] = match[1]
    length = re.search(r"x-goog-content-length-range:\s*(\d+,\d+)", cmd, re.I)
    if length:
        headers["X-Goog-Content-Length-Range"] = length[1]
    res = await http.put(url, content=content, headers=headers)
    res.raise_for_status()


async def tools(session):
    names = {t.name for t in (await session.list_tools()).tools}
    if not REQUIRED <= names:
        raise HandoffError("Missing MCP tools: " + ", ".join(sorted(REQUIRED - names)))
    return sorted(names)


async def connect(token, work):
    async with httpx.AsyncClient(
        headers={"Authorization": "Bearer " + token}, timeout=120
    ) as http:
        async with streamable_http_client(SERVER, http_client=http) as (
            reader,
            writer,
            _,
        ):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                return await work(session)


def leaves(exc):
    for item in getattr(exc, "exceptions", []):
        yield from leaves(item)
    yield exc


def run(work):
    token = prior_auth.token()
    if not token:
        raise SignInRequired("Connect to Prior Labs to run predictions.")
    try:
        return asyncio.run(asyncio.wait_for(connect(token, work), timeout=240))
    except Exception as exc:
        for e in leaves(exc):
            if isinstance(e, HandoffError):
                raise e from None
            if isinstance(e, httpx.HTTPStatusError):
                status = e.response.status_code
                if status == 401 and e.request.url.host == "api.priorlabs.ai":
                    raise SignInRequired("Your Prior Labs session expired.") from None
                raise HandoffError(f"Prior Labs could not complete the request (HTTP {status}).") from None
        raise HandoffError(
            "Could not reach Prior Labs. Check your connection and retry."
        ) from None


def csv(frame):
    return frame.to_csv(index=False, lineterminator="\n").encode()


class HostedClassifier:
    task = "classification"

    def __init__(self, train, features, target, trace):
        self.features = features
        self.trace = trace
        self.x = csv(train[features])
        self.y = csv(train[[target]])
        self.labels = set(train[target].astype(str))
        self.trace.update(mcp=[], backend="Prior Labs MCP", cached=False)
        self.key = (
            hashlib.sha256(
                prior_auth.token().encode() + self.task.encode() + b"\0" + self.x + b"\0" + self.y
            ).hexdigest()
            if prior_auth.token()
            else None
        )

    async def infer(self, session, frame):
        await tools(session)

        async def call(name, **args):
            start = monotonic()
            try:
                result = unpack(await session.call_tool(name, args))
            except HandoffError as e:
                raise HandoffError(f"{name}: {e}") from None
            self.trace["mcp"].append(
                {"tool": name, "ms": round((monotonic() - start) * 1000)}
            )
            return result

        # No bearer header on storage requests. Never follow redirects.
        async with httpx.AsyncClient(timeout=90, follow_redirects=False) as storage:
            cached = CACHE.get(self.key)
            fit_id = cached[0] if cached and monotonic() - cached[1] < 1800 else None
            if not self.trace["mcp"]:
                self.trace["cached"] = bool(fit_id)
            if not fit_id:
                prep = await call("prepare_train_set_upload")
                upload_id = field(prep, "train_set_upload_id")
                if not upload_id:
                    raise HandoffError("Training upload ID missing.")
                for role, content in (("x_train", self.x), ("y_train", self.y)):
                    await upload(storage, prep, role, content)
                reply = await call(
                    "fit", train_set_upload_id=upload_id, task=self.task
                )
                fit_id = field(reply, "fitted_train_set_id")
                if not fit_id:
                    raise HandoffError("Fitted model ID missing.")
                for _ in range(60):
                    status = await call("get_fit_status", fitted_train_set_id=fit_id)
                    state = str(
                        field(status, "status") or field(status, "fit_status")
                    ).lower()
                    if state in (
                        "completed",
                        "complete",
                        "success",
                        "succeeded",
                        "ready",
                        "done",
                    ):
                        break
                    if state in ("failed", "failure", "error", "cancelled"):
                        raise HandoffError("TabPFN fit failed.")
                    await asyncio.sleep(
                        max(0.5, min(15, float(field(status, "retry_in_secs") or 2)))
                    )
                else:
                    raise HandoffError("TabPFN fit timed out.")
                if len(CACHE) >= 16:
                    CACHE.pop(next(iter(CACHE)))
                CACHE[self.key] = (fit_id, monotonic())
            try:
                prep = await call("prepare_test_set_upload", fitted_train_set_id=fit_id)
                upload_id = field(prep, "test_set_upload_id")
                if not upload_id:
                    raise HandoffError("Test upload ID missing.")
                await upload(storage, prep, "x_test", csv(frame))
                reply = await call(
                    "predict",
                    test_set_upload_id=upload_id,
                    fitted_train_set_id=fit_id,
                    task=self.task,
                )
                while not field(reply, "prediction_uri") and field(reply,"fitted_test_set_id"):
                    if str(field(reply,"status")).lower() in ("failed","error","cancelled"):
                        raise HandoffError("TabPFN prediction failed.")
                    await asyncio.sleep(max(0.5, float(field(reply,"retry_in_secs") or 2)))
                    reply = await call("get_predict_result", fitted_test_set_id=field(reply,"fitted_test_set_id"))
                url = storage_url(field(reply, "prediction_uri"))
                response = await storage.get(url)
                response.raise_for_status()
                if self.task == "regression":
                    return regression_values(response.json(), len(frame))
                labels = field(reply, "classes")
                if (
                    not isinstance(labels, list)
                    or set(map(str, labels)) != self.labels
                    or len(labels) != len(self.labels)
                ):
                    raise HandoffError("Cannot verify probability column labels.")
                prob = np.asarray(response.json(), dtype=float)
                if (
                    prob.shape != (len(frame), len(labels))
                    or not np.isfinite(prob).all()
                    or (prob < 0).any()
                    or (prob > 1).any()
                    or not np.allclose(prob.sum(1), 1, atol=1e-4)
                ):
                    raise HandoffError("Invalid probability matrix from TabPFN.")
                self.classes_ = np.array(labels, dtype=str)
                return prob
            except Exception:
                CACHE.pop(self.key, None)
                raise

    def predict_proba(self, values):
        return run(
            lambda session: self.infer(
                session, pd.DataFrame(values, columns=self.features)
            )
        )


if __name__ == "__main__":
    print(run(tools))


def regression_values(payload, count):
    try:
        values = np.asarray(payload, dtype=float)
    except (TypeError, ValueError):
        raise HandoffError("Expected numeric regression predictions.") from None
    if values.shape not in ((count,), (count, 1)) or not np.isfinite(values).all():
        raise HandoffError("Invalid regression output from TabPFN.")
    return values.reshape(-1)


class HostedRegressor(HostedClassifier):
    task = "regression"

    def predict(self, frame):
        return run(lambda session: self.infer(session, frame[self.features]))
