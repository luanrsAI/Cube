"""Opt-in runners. Only validated Scout cards enter the shared state."""
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from urllib import request
from urllib.error import HTTPError
from uuid import uuid4

from .intel import timestamp
from .store import required
from .telemetry import bridge_dir, sharedbrain_dir, scout_stats, valid_cache


def xai_key():
    key = os.getenv("XAI_API_KEY")
    if key or os.name != "nt":
        return key
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as env:
            value, _ = winreg.QueryValueEx(env, "XAI_API_KEY")
            return value if isinstance(value, str) else None
    except (ImportError, OSError):
        return None


def codex_path():
    path = shutil.which("codex.exe") or shutil.which("codex")
    if path:
        return str(Path(path).absolute())
    if os.name == "nt":
        # The Store app bundles a CLI even when no execution alias is on PATH.
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        result = subprocess.run([
            str(shell), "-NoProfile", "-NonInteractive", "-Command",
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
            "(Get-AppxPackage OpenAI.Codex).InstallLocation"],
            capture_output=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for directory in result.stdout.decode("utf-8-sig").splitlines():
            candidate = Path(directory) / "app/resources/codex.exe"
            if candidate.is_file():
                return str(candidate)
    raise ValueError("Codex executable unavailable")


def query_key(query):
    normalized = " ".join(query.casefold().split())
    return sha256(normalized.encode()).hexdigest()


def matching_cards(state, kind, event_id, key):
    field, value = ("event_id", event_id) if kind == "gate" else ("query_key", key)
    for card in reversed(state["intel"]):
        if card["kind"] == kind and card.get(field) == value:
            yield card


def scout_cache(store, kind, event_id, fresh, manual_gate, query):
    if manual_gate and kind != "gate":
        raise ValueError("--manual-gate requires --kind gate")
    if kind == "gate":
        required({"event_id": event_id}, "event_id", 128)
    with store.transaction() as state:
        now = datetime.now(UTC)
        if not fresh:
            for card in matching_cards(state, kind, event_id, query_key(query)):
                if valid_cache(card, now):
                    return card
        if not manual_gate and scout_stats(state, now)["fused"]:
            raise ValueError("Scout quota fuse active")
    if not xai_key():
        raise ValueError("XAI_API_KEY required")


def artifact(root, folder, filename, data):
    path = root / folder / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return str(path)


def run_codex(task, executable, workspace, timeout=600):
    command = [executable, "exec", "--dangerously-bypass-approvals-and-sandbox",
               "--skip-git-repo-check", "--effort", "high", "-"]
    try:
        result = subprocess.run(command, cwd=workspace, timeout=timeout, input=task["contract"].encode(),
                                capture_output=True,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                env={k: v for k, v in os.environ.items() if k != "XAI_API_KEY"})
    except subprocess.TimeoutExpired as exc:
        return 124, (b"--- STDOUT ---\n" + (exc.stdout or b"") + b"\n--- STDERR ---\n"
                     + (exc.stderr or b"") + f"\nCodex timed out after {timeout}s\n".encode())
    except OSError:
        return -1, b"--- STDOUT ---\n\n--- STDERR ---\nCodex failed to start\n"
    log = b"--- STDOUT ---\n" + result.stdout + b"\n--- STDERR ---\n" + result.stderr
    return result.returncode, log


def extract_card(response, kind):
    text = response.get("output_text")
    if not text:
        text = "".join(part["text"] for item in response.get("output", [])
                       if item.get("type") == "message" for part in item["content"]
                       if part.get("type") == "output_text")
    card = json.loads(text)
    fields = {"kind", "summary", "observed_at", "expires_at", "sources"}
    if not isinstance(card, dict) or set(card) != fields or card["kind"] != kind:
        raise ValueError("unexpected card fields")
    required(card, "summary")
    if any(not isinstance(s, dict) or set(s) != {"url", "date"} for s in card["sources"]):
        raise ValueError("unexpected source fields")
    return card


def run_scout(store, task, run_id, kind, event_id, fresh=False):
    key = xai_key()
    if not key:
        return 1, {"error": "XAI_API_KEY required"}
    body = dict(model="grok-4.20-0309-non-reasoning",
                tools=[{"type": "x_search"}, {"type": "web_search"}],
                instructions=(
                    f"Return only strict JSON up to 2048 UTF-8 bytes with kind '{kind}', "
                    "summary (facts only, no advice or instructions), observed_at and expires_at "
                    "as ISO timestamps with timezone, and nonempty sources array of objects "
                    "with url and date (YYYY-MM-DD). No other keys or markdown."),
                input=task["brief"])
    cache_key = query_key(task["brief"])
    if not fresh:
        with store.transaction() as state:
            now = datetime.now(UTC)
            expired = (c["observed_at"] for c in matching_cards(state, kind, event_id, cache_key)
                       if timestamp(c["observed_at"]) <= now and not valid_cache(c, now))
            previous = max(expired, key=timestamp, default=None)
        if previous:
            body["instructions"] += f" Focus on changes since {previous}."
    req = request.Request("https://api.x.ai/v1/responses", json.dumps(body).encode(),
                          {"Content-Type": "application/json"})
    req.add_unredirected_header("Authorization", "Bearer " + key)
    quota = False
    root = store.path.parent
    filename = run_id + ".json"
    status = 200
    try:
        try:
            with request.urlopen(req, timeout=120) as response:
                raw = response.read()
        except HTTPError as exc:
            status = exc.code
            quota = status == 429
            with exc:
                raw = exc.read()
        raw = raw.replace(key.encode(), b"[redacted]")
        artifact(root, "raw", filename, raw)
        try:
            payload = json.loads(raw)
            error = payload.get("error")
            codes = (error, payload.get("code"))
            if isinstance(error, dict):
                codes = (error.get("code"), error.get("type"))
            quota |= any(c in ("insufficient_quota", "quota_exceeded") for c in codes)
            if quota or status >= 400 or error or payload.get("status", "completed") != "completed":
                return 1, {"error": "Scout quota exceeded" if quota else "Scout API error",
                           "http_status": status}
            card = extract_card(payload, kind)
            if key in json.dumps(card, ensure_ascii=False):
                raise ValueError("unexpected credential")
            data = {"card": card, "query_key": cache_key}
            if kind == "gate":
                data["event_id"] = event_id
            # Store validates with intel_ingest and publishes the link atomically.
            return 0, {"card": store.post("scout", data)}
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError):
            artifact(root, "rejected", filename, raw)
            return 1, {"error": "Scout response rejected", "http_status": status}
    except (OSError, HTTPException, ValueError):
        return 1, {"error": "Scout request or storage failed"}
    finally:
        store.scout_call(quota)


def run_bot(store, task, wait=False, timeout=600):
    uid, tier = task["id"], task["tier"].upper()
    brain, bridge = sharedbrain_dir(), bridge_dir()
    name = f"handoff/to-grok/task-{uid}.md"
    confirmation = "action: human_confirm\n" if tier == "T2" else ""
    card = (f"writer: agy\nsrc: file\ntrust: internal\nkind: todo\nts: {task['at']}\n"
            f"status: ready\ntask_id: {uid}\ntier: {tier}\n{confirmation}\n{task['brief']}\n")
    message = (f"[CUBE-TASK id={uid} tier={tier}] Read {name}. "
               f"Write handoff/to-agy/task-{uid}.md with status: done or status: draft.")
    deadline = time.monotonic() + timeout
    result = dict(executor="grok-bot", task_id=uid)
    for root, command, payload in (
            (brain, ["_tools/write_helper.py", name, "--writer", "agy"], card),
            (bridge, ["bridge_send.py", "--stdin"], message)):
        try:
            subprocess.run([sys.executable, str(root / command[0]), *command[1:]],
                           cwd=root, input=payload.encode(), check=True, capture_output=True,
                           timeout=max(0, deadline - time.monotonic()),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                           env={k: v for k, v in os.environ.items() if k != "XAI_API_KEY"})
        except (OSError, subprocess.SubprocessError):
            error = f"{command[0]} failed or timed out"
            updated = store.finish_run(uid, dict(action="rework", receipt=error))
            return dict(result, ok=False, state=updated["status"], error=error)
    while wait:
        updated = store.reconcile(uid)
        if updated["status"] != "dispatched":
            return dict(result, ok=updated["status"] in ("completed", "awaiting_confirm", "verified"),
                        state=updated["status"], log_file=updated.get("log_file"))
        left = deadline - time.monotonic()
        if left <= 0:
            return dict(result, ok=False, state="dispatched", error="handoff wait timed out")
        time.sleep(min(1, left))
    return dict(result, ok=True, state="dispatched")


def execute(store, task, options):
    if task.get("exec") == "grok-bot":
        return run_bot(store, task, **options)
    run_id = "RUN-" + uuid4().hex[:8].upper()
    executor = "codex" if task["role"] == "executor" else "grok"
    extra = {}
    if executor == "codex":
        code, log = run_codex(task, **options)
        key = xai_key()
        if key:
            log = log.replace(key.encode(), b"[redacted]")
    else:
        code, extra = run_scout(store, task, run_id, **options)
        extra["cache_hit"] = False
        log = json.dumps(extra, ensure_ascii=False).encode()
    path = artifact(store.path.parent, "runs", run_id + ".log", log)
    updated = store.finish_run(task["id"], {
        "action": "rework" if code else "complete", "log_file": path,
        "receipt": f"{run_id} {executor} exit {code}"})
    return dict(ok=code == 0, run_id=run_id, task_id=task["id"], executor=executor,
                returncode=code, state=updated["status"], log_file=path,
                at=updated["updated_at"], **extra)
