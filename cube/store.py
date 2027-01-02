"""Atomic state shared by local CLI and HTTP clients."""
import json
import math
import os
import re
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from . import telemetry
from .intel import intel_ingest, timestamp

CORES = {
    "hub": ("Hub", "#00d4ff", None),
    "executor": ("Executor", "#00f59b", None),
    "advisor": ("Advisor", "#ffb020", None),
    "scout": ("Scout", "#ff4d6d", None),
}
BRIEF_LIMIT = 6144
GATE_TYPES = ("project_kickoff_plan", "event_plan", "major_plan_fork",
              "visual_or_tone", "rework_arbitration", "release_review")
LABELS = {
    "scout_intel": ("情报汇入", "Scout intel"),
    "gate_review": ("关口审查", "Gate review"),
    "task_dispatch": ("合约派单", "Task dispatch"),
    "verify_receipt": ("验收回执", "Verification receipt"),
    "bridge_sync": ("桌面同步", "Bridge sync"),
}
WAVE = [("scout", "hub", "scout_intel"), ("hub", "advisor", "gate_review"),
        ("advisor", "executor", "task_dispatch"), ("executor", "hub", "verify_receipt")]
LOCK = threading.RLock()


def extract_title(brief):
    for line in brief.splitlines():
        line = re.sub(r"^[#>*\s-]+", "", line).strip()
        if re.fullmatch(r"(?:Single-Axis Task Brief|1[.)]?\s*Request and scope|1\. Scope / 范围)", line, re.I):
            continue
        line = re.sub(r"^(?:(?:Goal|User requested)\s*:\s*\**\s*)+", "", line, flags=re.I)
        if line:
            return re.sub(r"C:[\\/]Users[\\/][^\\/\s]+", "~", line, flags=re.I)[:90]
    return "Task"


QUOTA_KEYS = {"5h_pct", "weekly_pct", "reset_at"}


def weekly_only(overrides):
    for key in ("5h_pct", "5h_reset_at", "pct", "quota_pct"):
        overrides.pop(key, None)
    if not overrides.keys() & QUOTA_KEYS:
        overrides.pop("updated_at", None)


def initial():
    return dict(tasks=[], links=[], decisions=[], gates=[], intel=[], calls=[],
                calibration={}, polling=True)


def required(data, key, limit=2048):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value.encode()) > limit:
        raise ValueError(f"{key} required, maximum {limit} bytes")
    return value


def contract_for(brief):
    sections = ("request and scope|scope|范围", "protected invariants|boundaries|边界",
                "execution|执行", "evidence|证据")
    position = 0
    for number, section in enumerate(sections, 1):
        match = re.search(rf"^[ \t#]*{number}[.)、][ \t]*(?:{section})\b",
                          brief[position:], re.I | re.M)
        if not match:
            return (f"1. Scope / 范围\n{brief}\n2. Boundaries / 边界\nStay within scope.\n"
                    "3. Execution / 执行\nRun relevant checks.\n"
                    "4. Evidence / 证据\nReport changes, results and risks.")
        position += match.end()
    return brief


def bot_reply(task):
    path = telemetry.sharedbrain_dir() / "handoff/to-agy" / f"task-{task['id']}.md"
    try:
        if not path.is_file() or path.is_symlink():
            return
        with path.open(encoding="utf-8-sig") as stream:
            header = stream.read(8192).lstrip().removeprefix("---\n").split("\n\n", 1)[0]
    except (OSError, UnicodeError):
        return
    meta = {}
    for line in header.splitlines():
        key, sep, value = line.partition(":")
        if not sep:
            break
        if key in meta:
            return
        meta[key] = value.strip()
    if meta.get("writer", "grok") != "grok" or meta.get("task_id", task["id"]) != task["id"]:
        return
    status = meta.get("status")
    if status == "done" or (status == "draft" and task["status"] == "dispatched"):
        return dict(action="complete" if status == "done" else "draft",
                    receipt=f"Grok Bot {status} · {path.name}", log_file=str(path))


def lookup(items, key):
    for item in items:
        if item["id"] == key:
            return item
    raise KeyError("unknown id")


def event(state, source, target, kind, status="active", **extra):
    zh, en = LABELS[kind]
    link = dict(id=uuid4().hex, from_core=source, to_core=target, kind=kind,
                label_zh=zh, label_en=en, status=status, at=datetime.now(UTC).isoformat(), **extra)
    state["links"].append(link)
    state["links"] = state["links"][-500:]
    return link


def budget(state, now, live=None):
    advisor = (live or {}).get("advisor", {})
    calibration = state["calibration"].get("advisor", {})
    known = any(calibration.get(k) is not None or
                (advisor.get("source", "live") == "live" and advisor.get(k) is not None)
                for k in ("5h_pct", "weekly_pct"))
    limit = 4 if known else 3
    recent = [g for g in state["gates"] if now - timedelta(hours=5) < timestamp(g["at"]) <= now]
    return dict(limit=limit, used=len(recent), remaining=max(0, limit-len(recent)), window_hours=5)


class Store:
    def __init__(self, directory=None):
        root = directory or os.getenv("CUBE_DATA") or Path(__file__).resolve().parents[1] / "data"
        self.path = Path(root).expanduser().resolve() / "state.json"
        self.live = {}
        self.last = -math.inf
        self.probe_lock = threading.Lock()

    @contextmanager
    def transaction(self, write=False):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with LOCK, self.path.with_suffix(".lock").open("a+b") as lock:
            lock.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX)
            state = json.loads(self.path.read_text("utf8")) if self.path.exists() else initial()
            yield state
            if write:
                self._save(state)

    def _save(self, state):
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as tmp:
            tmp.write(json.dumps(state, ensure_ascii=False, allow_nan=False).encode())
        os.replace(tmp.name, self.path)

    def reconcile(self, task_id=None):
        with self.transaction() as state:
            tasks = [lookup(state["tasks"], task_id)] if task_id else state["tasks"]
            changed = False
            for task in tasks:
                if (task.get("exec") == "grok-bot"
                        and task["status"] in ("dispatched", "awaiting_confirm")
                        and (reply := bot_reply(task))):
                    self._apply(state, f"tasks/{task['id']}/action", reply, datetime.now(UTC))
                    changed = True
            if changed:
                self._save(state)
            return tasks[0] if task_id else state

    def _refresh(self, wait):
        readings = dict(telemetry.probe(wait=wait))
        now = datetime.now(UTC)
        for role, reading in readings.items():
            previous = self.live.get(role, {})
            resets = list(telemetry.early_resets(previous, reading, now))
            historical = not resets and reading.get("early_resets")
            if historical:
                resets = reading["early_resets"]
            if not resets:
                continue
            readings[role] = dict(reading, early_resets=resets)
            if role == "scout":  # Desktop telemetry cannot unfreeze the API.
                continue
            with self.transaction() as state:
                overrides = state["calibration"].get(role)
                if overrides:
                    # Do not replay a stale reading over a later manual decision.
                    cutoff = state.get("calibrated_at", {}).get(role, overrides.get("updated_at"))
                    observed = reading.get("updated_at")
                    if historical and (not cutoff or not observed):
                        continue
                    if cutoff and observed and timestamp(observed) <= timestamp(cutoff):
                        continue
                    for window in resets:
                        overrides.pop(window + "_pct", None)
                    overrides.pop("reset_at", None)
                    overrides.pop("reset_anchor", None)
                    overrides["fused"] = False
                    if not overrides.keys() & QUOTA_KEYS:
                        overrides.pop("updated_at", None)
                    state.setdefault("calibrated_at", {})[role] = now.isoformat()
                    self._save(state)
        return readings

    def snapshot(self, demo=False, lang="zh", wait=False):
        if demo:
            state = initial()
            for step in WAVE:
                event(state, *step, status="demo")
            live = {role: {"5h_pct": pct, "weekly_pct": pct}
                    for role, pct in zip(("hub", "executor", "advisor"), (62, 89, 4))}
            live["scout"] = {"weekly_pct": 75}
        else:
            with self.transaction() as state:
                polling = state["polling"]
            with self.probe_lock:
                if polling and (wait or time.monotonic() - self.last >= 1):
                    self.live = self._refresh(wait)
                    self.last = time.monotonic()
                live = self.live
            state = self.reconcile()
            state["links"] = [link for link in state["links"] if link.get("status") != "demo"]
            for task in state["tasks"]:
                if not task.get("title"):
                    task["title"] = extract_title(task.get("brief") or task["contract"])
        now = datetime.now(UTC)
        weekly_only(state["calibration"].get("scout", {}))
        cores = {}
        for role, (name, accent, secondary) in CORES.items():
            core = dict(id=role, name=name, accent=accent, secondary=secondary,
                        active_sessions=None, fused=False, source="fallback", updated_at=None)
            core.update({"5h_pct": None, "weekly_pct": None})
            reading = live.get(role, {})
            if role == "scout" and not demo:
                core.update(telemetry.scout_stats(state, now))
                desktop = dict(reading.get("desktop_bot", reading))
                desktop.setdefault("bridge", dict(configured=False, online=False, status="unknown", age_sec=None))
                telemetry.sync_windows(desktop, now, ("weekly",))
                core["desktop_bot"] = desktop
                reading = {}
            core.update(reading)
            if demo:
                core.update(source="estimated", updated_at=now.isoformat())
            elif reading.get("weekly_pct") is not None or (role != "scout" and reading.get("5h_pct") is not None):
                core.update(source=reading.get("source", "live"), updated_at=reading.get("updated_at"))
            overrides = state["calibration"].get(role, {})
            expiry = overrides.get("reset_at")
            if expiry and timestamp(expiry) <= now:
                # A newer provider sample supersedes an expired manual calibration.
                overrides = {"reset_anchor": expiry}
            core.update(overrides)
            if overrides.keys() & QUOTA_KEYS:
                core.update(source="calibrated", updated_at=overrides.get("updated_at"))
            if overrides.get("reset_at"):
                core.pop("window_state", None)
                for window in ("5h", "weekly"):
                    core.pop(window + "_window_state", None)
                core["weekly_reset_at"] = core["reset_at"]
                if role != "scout":
                    core["5h_reset_at"] = core["reset_at"]
                core["reset_sec"] = max(0, int((timestamp(core["reset_at"]) - now).total_seconds()))
            if role == "scout":
                core["5h_pct"] = core["5h_reset_at"] = None
            windows = ("weekly",) if role == "scout" else ("5h", "weekly")
            for window in windows:
                if window + "_pct" in overrides:
                    core.pop(window + "_window_state", None)
            anchor = overrides.get("reset_anchor")
            telemetry.sync_windows(core, now, windows, anchor)
            if anchor and core.get("window_state") == "ready":
                core.update(source="calibrated", updated_at=anchor)
            values = [core[k] for k in ("5h_pct", "weekly_pct") if core[k] is not None]
            core["tight"] = bool(values and min(values) < 10)
            core["status"] = ("fused" if core["fused"] else "tight" if core["tight"]
                              else "ok" if values else "unknown")
            cores[role] = core
        for link in state["links"]:
            link["label"] = link["label_" + lang]
        return dict(state, cores=cores, demo=demo, lang=lang,
                    gate_types=list(GATE_TYPES), gate_budget=budget(state, now, live))

    def post(self, route, data):
        if not isinstance(data, dict):
            raise ValueError("expected JSON object")
        with self.transaction(True) as state:
            return self._apply(state, route, data, datetime.now(UTC))

    def finish_run(self, task_id, result):
        """A late worker must not supersede a manual action, including rework."""
        with self.transaction(True) as state:
            task = lookup(state["tasks"], task_id)
            if task["status"] != "dispatched":
                return task
            return self._apply(state, f"tasks/{task_id}/action", result, datetime.now(UTC))

    def _apply(self, s, route, d, now):
        at = now.isoformat()
        uid = uuid4().hex
        if route == "tasks":
            role = d.get("role", d.get("exec", "executor"))
            bot = role == "grok-bot"
            if bot and d.get("tier") not in ("t1", "t2"):
                raise ValueError("grok-bot requires tier t1 or t2")
            role = {"codex": "executor", "grok": "scout", "grok-bot": "scout"}.get(str(role), role)
            if role not in ("executor", "scout", "advisor"):
                raise ValueError("invalid target")
            brief = required(d, "brief", BRIEF_LIMIT)
            task = dict(id=uid, role=role, brief=brief, title=extract_title(brief),
                        contract=contract_for(brief), status="dispatched", at=at)
            if bot:
                task.update(exec="grok-bot", tier=d["tier"])
            s["tasks"].append(task)
            event(s, "hub", role, "task_dispatch", task_id=uid)
            return task
        if route.startswith("tasks/") and route.endswith("/action") and route.count("/") == 2:
            task = lookup(s["tasks"], route.split("/")[1])
            action = required(d, "action")
            allowed = {"dispatched": ("complete", "cancel", "rework"),
                       "completed": ("verify", "rework", "cancel"),
                       "awaiting_confirm": ("complete", "rework", "cancel"),
                       "rework": ("complete", "cancel")}
            if task.get("exec") == "grok-bot":
                allowed["dispatched"] += ("draft",)
            if action not in allowed.get(task["status"], ()):
                raise ValueError("invalid task transition")
            if action == "rework":
                rounds = task.get("rework_rounds")
                if rounds is None:
                    rounds = sum(link.get("task_id") == task["id"] and link["kind"] == "task_dispatch"
                                 and link["status"] == "rework" for link in s["links"])
                rounds += 1
                if rounds > 3 and d.get("override") is not True:
                    raise ValueError("more than three rework rounds requires override")
                task["rework_rounds"] = rounds
            if action == "complete" and task["status"] == "rework":
                task.pop("receipt", None)
                task.pop("log_file", None)
            if "receipt" in d:
                task["receipt"] = required(d, "receipt", 8192)
            if "log_file" in d:
                task["log_file"] = required(d, "log_file", 4096)
            if action == "verify":
                required(task, "receipt", 8192)
                if not Path(required(task, "log_file", 4096)).is_file():
                    raise ValueError("log_file must exist")
            task.update(status={"draft": "awaiting_confirm", "complete": "completed", "verify": "verified",
                                "rework": "rework", "cancel": "cancelled"}[action], updated_at=at)
            event(s, task["role"], "hub", "verify_receipt", task["status"], task_id=task["id"])
            if action == "rework":
                event(s, "hub", task["role"], "task_dispatch", "rework", task_id=task["id"])
            return task
        if route == "decisions":
            if "action" in d or "id" in d:
                decision = lookup(s["decisions"], required(d, "id"))
                action = required(d, "action")
                if action not in ("approve", "defer", "reject") or decision["status"] in ("approve", "reject"):
                    raise ValueError("invalid decision action")
                decision.update(status=action, updated_at=at)
            else:
                decision = dict(id=uid, title=required(d, "title"), at=at, status="pending")
                s["decisions"].append(decision)
            return decision
        if route == "gates":
            if not isinstance(d.get("override", False), bool):
                raise ValueError("expected boolean override")
            event_id = required(d, "event_id", 128)
            gate = required(d, "gate", 128)
            if gate not in GATE_TYPES:
                raise ValueError("unknown gate")
            reason = required(d, "reason", 3072)
            prompt = (f"B+ · {gate} · {event_id}\n{reason}\n"
                      "1. 阶段与裁决\n2. 边界锁定（可改 / 禁动）\n3. 侦察依据与回退预案\n4. [需拍板]")
            if len(prompt.encode("utf-8")) > 3072:
                raise ValueError("gate prompt exceeds 3072 bytes")
            live = self.live
            if d.get("override") is not True:
                if any(g.get("event_id") == event_id and g.get("gate") == gate for g in s["gates"]):
                    raise ValueError("duplicate Advisor gate for event")
                if not budget(s, now, live)["remaining"]:
                    raise ValueError("Advisor gate budget exhausted")
            record = dict(id=uid, event_id=event_id, gate=gate, reason=reason, at=at,
                          override=d.get("override") is True)
            s["gates"].append(record)
            event(s, "hub", "advisor", "gate_review", gate_id=uid)
            return dict(record, prompt=prompt, budget=budget(s, now, live))
        if route == "scout":
            if d.get("kind") == "bridge_sync":
                source = required(d, "from_core")
                if source not in ("hub", "scout"):
                    raise ValueError("invalid bridge source")
                target = "hub" if source == "scout" else "scout"
                return event(s, source, target, "bridge_sync")
            raw = d.get("card", d)
            if isinstance(raw, dict) and "query_key" in raw:
                raise ValueError("query_key is reserved for Scout metadata")
            card = intel_ingest(raw)
            if "query_key" in d:
                card = dict(card, query_key=required(d, "query_key", 64))
            if card["kind"] == "gate" and ("event_id" in d or "event_id" in card):
                event_id = required(d if "event_id" in d else card, "event_id", 128)
                if card.get("event_id", event_id) != event_id:
                    raise ValueError("conflicting event IDs")
                card = dict(card, event_id=event_id)
            s["intel"].append(card)
            event(s, "scout", "hub", "scout_intel")
            return card
        if route == "calibrate":
            role = required(d, "core")
            if role not in CORES or len(d) < 2:
                raise ValueError("expected core and calibration")
            overrides = s["calibration"].setdefault(role, {})
            if overrides.get("reset_at") and timestamp(overrides["reset_at"]) <= now:
                expiry = overrides["reset_at"]
                overrides.clear()
                overrides["reset_anchor"] = expiry
            s.setdefault("calibrated_at", {})[role] = at
            if role == "scout":
                weekly_only(overrides)
            if "reset_now" in d:
                if len(d) != 2 or d["reset_now"] is not True:
                    raise ValueError("reset_now requires true and core only")
                overrides.clear()
                overrides.update(reset_anchor=at, fused=False)
                return dict(core=role, **overrides)
            previous = {k: overrides.get(k) for k in QUOTA_KEYS}
            if len(d.keys() & {"pct", "quota_pct", "5h_pct"}) > 1:
                raise ValueError("duplicate short-window calibration")
            for key, value in d.items():
                if key == "core":
                    continue
                key = {"pct": "5h_pct", "quota_pct": "5h_pct"}.get(key, key)
                if key not in ("5h_pct", "weekly_pct", "reset_hours", "fused"):
                    raise ValueError("unknown calibration")
                if value is None:
                    overrides.pop("reset_at" if key == "reset_hours" else key, None)
                elif key == "fused" and isinstance(value, bool):
                    overrides[key] = value
                elif key != "fused" and type(value) in (int, float) and 0 <= value <= (
                        8760 if key == "reset_hours" else 100):
                    if key == "reset_hours":
                        overrides["reset_at"] = (now + timedelta(hours=value)).isoformat()
                    elif role != "scout" or key != "5h_pct":
                        overrides[key] = value
                else:
                    raise ValueError("invalid calibration")
            if not overrides.keys() & QUOTA_KEYS:
                overrides.pop("updated_at", None)
            elif any(overrides.get(k) != previous[k] for k in QUOTA_KEYS):
                overrides["updated_at"] = at
            return dict(core=role, **overrides)
        if route == "simulate":
            return {"links": [event(s, *step, status="simulated") for step in WAVE]}
        if route == "polling":
            enabled = d.get("enabled", not s["polling"])
            if not isinstance(enabled, bool):
                raise ValueError("expected boolean")
            s["polling"] = enabled
            return {"polling": enabled}
        raise KeyError("unknown route")

    def scout_call(self, quota_error=False):
        with self.transaction(True) as state:
            state["calls"].append(dict(at=datetime.now(UTC).isoformat(), quota_error=quota_error))
            if quota_error:
                state["calibration"].get("scout", {}).pop("fused", None)
