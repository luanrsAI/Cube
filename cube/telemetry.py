"""Read-only local probes. Extract only quota metadata from bounded session tails."""
import json
import os
import re
import shutil
import subprocess
import time
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .intel import timestamp


def parse_usage(payload):
    result = {"hub": {}, "advisor": {}}

    def visit(node, role=None):
        if isinstance(node, list):
            for item in node:
                visit(item, role)
        elif isinstance(node, dict):
            name = str(node.get("name", "")).lower()
            if "gemini" in name:
                role = "hub"
            elif "claude" in name:
                role = "advisor"
            window = node.get("window")
            if role and window in ("5h", "weekly"):
                value = node.get("remaining_fraction")
                if isinstance(value, (int, float)) and 0 <= value <= 1:
                    result[role][window + "_pct"] = round(100 * value, 2)
                for key in ("reset_time", "resetTime", "resets_at"):
                    reset = node.get(key)
                    if type(reset) in (int, float):
                        try:
                            seconds = reset / 1000 if reset > 1e11 else reset
                            reset = datetime.fromtimestamp(seconds, UTC).isoformat()
                        except (OSError, ValueError, OverflowError):
                            continue
                    if isinstance(reset, str) and reset.strip():
                        result[role][window + "_reset_at"] = reset
                        break
            for key, item in node.items():
                child = {"gemini": "hub", "claude": "advisor"}.get(key.lower(), role)
                if child and key in ("5h", "weekly", "5h_pct", "weekly_pct"):
                    if isinstance(item, (float, int)) and 0 <= item <= 100:
                        result[child][key.removesuffix("_pct") + "_pct"] = item
                visit(item, child)

    visit(payload)
    if isinstance(payload, dict) and isinstance(payload.get("response"), str):
        for line in payload["response"].lower().splitlines():
            role = "hub" if "gemini" in line else "advisor" if "claude" in line else None
            match = re.search(r"(\d+(?:\.\d+)?)%", line)
            if role and match and float(match[1]) <= 100:
                key = "weekly_pct" if "weekly" in line else "5h_pct"
                result[role].setdefault(key, float(match[1]))
    return result


def usage(timeout=3):
    try:
        executable = shutil.which("agy") or shutil.which("agy.cmd")
        if executable:
            out = subprocess.run([executable, "usage", "--json"], timeout=timeout,
                                 capture_output=True, check=True,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            values = parse_usage(json.loads(out.stdout))
            updated = datetime.now(UTC).isoformat()
            for reading in values.values():
                if "5h_pct" in reading or "weekly_pct" in reading:
                    reading.update(source="live", updated_at=updated)
            return values
    except (OSError, ValueError, subprocess.SubprocessError, RecursionError):
        pass
    return {}


def sessions(root, now, brain=False):
    active = set()
    for directory, _, files in os.walk(root):
        for filename in files:
            path = Path(directory) / filename
            try:
                if 0 <= now - path.stat(follow_symlinks=False).st_mtime <= 900:
                    active.add(path.relative_to(root).parts[0] if brain else path)
            except OSError:
                continue
    return len(active)


def bridge(path, now):
    info = dict(configured=False, online=False, status="missing", age_sec=None)
    try:
        age = max(0, int(now - path.stat().st_mtime))
        info.update(configured=True, age_sec=age)
        with path.open("rb") as stream:
            state = json.loads(stream.read(65536))
        if not isinstance(state, dict):
            raise ValueError
        status = str(state.get("status", "running" if state.get("online") is True else "unknown")).lower()
        online = age <= 120 and state.get("online", True) is True and status in (
            "running", "online", "healthy", "ok", "watching", "active")
        info.update(online=online, status="stale" if age > 120 else "online" if online else "offline")
    except FileNotFoundError:
        pass
    except (OSError, ValueError, RecursionError):
        info["status"] = "unavailable"
    return info


def sharedbrain_dir():
    return Path(os.getenv("CUBE_SHAREDBRAIN_DIR") or Path.home() / "SharedBrain").expanduser().resolve()


def bridge_dir():
    local = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData/Local")
    return Path(os.getenv("CUBE_BRIDGE_DIR") or local / "AgyGrokBridge").expanduser().resolve()


def local_metrics():
    home = Path.home()
    values = {"executor": rollout_limits(home / ".codex/sessions")}
    now = time.time()
    values.setdefault("hub", {})["active_sessions"] = sessions(
        home / ".gemini/antigravity/brain", now, True)
    values.setdefault("executor", {})["active_sessions"] = sessions(home / ".codex/sessions", now)
    values["scout"] = {"bridge": bridge_metrics(bridge_dir(), now)}
    values["scout"].update(desktop_weekly(now))
    return values


def desktop_weekly(now):
    roaming = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")
    return grok_weekly(roaming / "Grok Bot/sand-client-persistence", now)


def ready(reading, window):
    reading[window + "_pct"] = 100
    reading[window + "_reset_at"] = None
    reading[window + "_window_state"] = "ready"
    if window == "5h" or "5h_pct" not in reading or reading["5h_pct"] is None:
        reading.update(window_state="ready", reset_at=None, reset_sec=None)


def sync_windows(reading, now, windows, anchor=None):
    """Expire cached readings too, including a probe retained after a failure."""
    for window in windows:
        reset = reading.get(window + "_reset_at")
        updated = reading.get("updated_at")
        try:
            if anchor and (not updated or timestamp(updated) <= timestamp(anchor)):
                ready(reading, window)
                continue
            if reset and timestamp(reset) <= now:
                if not updated or timestamp(updated) <= timestamp(reset):
                    ready(reading, window)
                    continue
                reading[window + "_reset_at"] = None
            if reading.get(window + "_pct") is not None and reading.get(window + "_window_state") != "ready":
                reading[window + "_window_state"] = "active"
                if window == "5h" or reading.get("5h_pct") is None:
                    reading["window_state"] = "active"
        except ValueError:
            continue


def early_resets(previous, current, now):
    """Compare official remaining percentages, never synthetic ready values."""
    for window in ("5h", "weekly"):
        key = window + "_pct"
        reset = previous.get(window + "_reset_at")
        if not reset or previous.get(key) is None or current.get(key) is None:
            continue
        if current.get(window + "_window_state") == "ready":
            continue
        try:
            at = timestamp(current["updated_at"]) if current.get("updated_at") else now
            if previous.get("updated_at") and at <= timestamp(previous["updated_at"]):
                continue
            if at < timestamp(reset) and round(current[key] - previous[key], 6) >= 5:
                yield window
        except ValueError:
            continue


def grok_weekly(root, now):
    """Read only weekly usage payloads from the desktop client's keyed blobs."""
    newest, result = -1, {}
    try:
        paths = list(root.glob("*.kblob"))
    except OSError:
        return {}
    for path in paths:
        try:
            with path.open("rb") as stream:
                if not stream.readline(1024).rstrip().endswith(b'weekly-usage.cache"'):
                    continue
                value = json.loads(stream.read(65536))["value"]
            if value["kind"] != "present":
                continue
            reading = value["reading"]
            usage = reading["usage"]
            used, reset = usage["percentUsed"], usage["nextResetMs"]
            at, expires = reading["readAtMs"], value["expiresAtMs"]
            if not (type(used) in (int, float) and 0 <= used <= 100
                    and all(type(x) is int for x in (at, expires, reset))
                    and newest < at <= now * 1000 and at < reset and at <= expires):
                continue
            estimated = now * 1000 >= min(expires, reset)
            result = dict(weekly_pct=round(100-used, 2),
                          weekly_reset_at=datetime.fromtimestamp(reset / 1000, UTC).isoformat(),
                          reset_sec=int(reset / 1000 - now), source="estimated" if estimated else "live",
                          updated_at=datetime.fromtimestamp(at / 1000, UTC).isoformat())
            if now * 1000 >= reset:
                ready(result, "weekly")
            newest = at
        except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
            continue
    return result


def read_object(path):
    try:
        with path.open("rb") as stream:
            data = json.loads(stream.read(4 * 1024 * 1024))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def limit(value, default):
    return value if type(value) is int and value > 0 else default


def bridge_metrics(root, now):
    info = bridge(root / "state/watcher.json", now)
    config = read_object(root / "config.json")
    sent = read_object(root / "state/sent_ids.json").get("sent", {})
    if isinstance(sent, dict):
        sent = list(sent.values())
    recent = []
    for entry in sent if isinstance(sent, list) else ():
        at = entry.get("at") if isinstance(entry, dict) else entry
        if isinstance(at, str):
            try:
                at = timestamp(at).timestamp()
            except (ValueError, OverflowError, OSError):
                continue
        if type(at) in (float, int) and now - 86400 < at <= now:
            recent.append(at)
    hourly = [at for at in recent if at > now - 3600]
    info.update(configured=info["configured"] or bool(sent) or (root / "config.json").is_file(),
                hourly_limit=limit(config.get("hourly_limit"), 60),
                daily_limit=limit(config.get("daily_limit"), 400),
                weekly_limit=limit(config.get("weekly_limit"), 100),
                used_1h=len(hourly), used_24h=len(recent),
                next_hour=datetime.fromtimestamp(min(hourly, default=now) + 3600, UTC).isoformat())
    return info


def valid_cache(card, now):
    observed = timestamp(card["observed_at"])
    ttl = {"rt": 12, "fc": 72}.get(card["kind"])
    return (observed <= now < timestamp(card["expires_at"])
            and (ttl is None or now - observed < timedelta(hours=ttl)))


def scout_stats(state, now, metrics=None):
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start -= timedelta(days=(now.weekday() - 2) % 7)
    reset = start + timedelta(days=7)
    calibration = state["calibration"].get("scout", {})
    anchor = calibration.get("reset_anchor")
    if calibration.get("reset_at") and timestamp(calibration["reset_at"]) <= now:
        anchor = calibration["reset_at"]
        calibration = {}
    if anchor:
        start = timestamp(anchor)
        start += ((now - start) // timedelta(days=7)) * timedelta(days=7)
        reset = start + timedelta(days=7)
    calls = [c for c in state["calls"] if start <= timestamp(c["at"]) <= now]
    cache = dict(rt=0, fc=0, gate=0)
    for card in state["intel"]:
        if valid_cache(card, now):
            cache[card["kind"]] += 1
    weekly_limit = limit(state.get("weekly_limit"), 100)
    estimate = max(0, round(100 * (1 - len(calls) / weekly_limit))) if calls else None
    fused = calibration.get("fused", any(c["quota_error"] for c in calls))
    stats = {"5h_pct": None, "5h_reset_at": None,
            "source": "estimated" if calls or fused else "fallback",
            "updated_at": max((c["at"] for c in calls), key=timestamp, default=None),
            "weekly_pct": 0 if fused else estimate,
            "weekly_calls": len(calls), "weekly_limit": weekly_limit,
            "weekly_reset_at": reset.isoformat() if calls or fused else None,
            "reset_sec": int((reset-now).total_seconds()) if calls or fused else None,
            "fused": fused, "cache": cache}
    if not calls and not fused and (anchor or state["calls"]):
        ready(stats, "weekly")
        stats["source"] = "estimated"
    return stats


def rollout_limits(root, now=None):
    """Compare the two latest usable rate_limits objects in a bounded tail."""
    now = time.time() if now is None else now
    try:
        path = max(root.rglob("rollout-*.jsonl"), key=lambda p: p.stat().st_mtime_ns)
        with path.open("rb") as stream:
            size = stream.seek(0, 2)
            stream.seek(max(0, size - 1048576))
            lines = stream.read(1048576).splitlines()
    except (OSError, ValueError):
        return {}
    latest = None
    decoder = json.JSONDecoder()
    for line in reversed(lines):
        if b'"rate_limits"' not in line or not line.rstrip().endswith(b"}"):
            continue
        match = re.search(rb'"rate_limits"\s*:\s*(?=\{)', line)
        if not match:
            continue
        try:
            limits, _ = decoder.raw_decode(line[match.end():].decode())
        except (ValueError, RecursionError):
            continue
        result = {}
        estimated = False
        for key, window in (("primary", "5h"), ("secondary", "weekly")):
            item = limits.get(key)
            if not isinstance(item, dict):
                continue
            if item.get("window_minutes") == 10080:
                window = "weekly"
            elif item.get("window_minutes") == 300:
                window = "5h"
            used = item.get("used_percent")
            if type(used) in (int, float) and 0 <= used <= 100:
                result[window + "_pct"] = round(100 - used, 2)
                try:
                    reset = item["resets_at"]
                    if type(reset) not in (int, float) or reset <= 0:
                        continue
                    result[window + "_reset_at"] = datetime.fromtimestamp(reset, UTC).isoformat()
                    estimated |= reset <= now
                except (KeyError, ValueError, TypeError, OverflowError, OSError):
                    pass
        if result:
            match = re.match(rb'\s*\{\s*"timestamp"\s*:\s*"([^"]{1,64})"', line)
            if match:
                try:
                    result["updated_at"] = timestamp(match[1].decode()).isoformat()
                except (ValueError, OverflowError):
                    pass
            result["source"] = "estimated" if estimated else "live"
            if latest is not None:
                resets = list(early_resets(result, latest, datetime.fromtimestamp(now, UTC)))
                if resets:
                    latest["early_resets"] = resets
                break
            latest = result
    if latest:
        sync_windows(latest, datetime.fromtimestamp(now, UTC), ("5h", "weekly"))
    return latest or {}


class CachedProbe:
    """Run at most one refresh at a time, retaining the last good snapshot."""
    def __init__(self, read, ttl):
        self.read, self.ttl = read, ttl
        self.lock = threading.Lock()
        self.expires = -float("inf")
        self.worker = None
        self.value = {}

    def refresh(self):
        try:
            try:
                value = dict(self.read())
            except (OSError, ValueError, subprocess.SubprocessError):
                value = {}
            with self.lock:
                for role, previous in self.value.items():
                    if previous and not value.get(role):
                        value[role] = dict(previous, source="fallback")
                self.value = value
        finally:
            with self.lock:
                self.expires = time.monotonic() + self.ttl
                self.worker = None

    def get(self, wait=False):
        with self.lock:
            if self.worker is None and time.monotonic() >= self.expires:
                worker = threading.Thread(target=self.refresh, daemon=True)
                worker.start()
                self.worker = worker
            worker = self.worker
        if wait and worker:
            worker.join()
        with self.lock:
            return self.value


_quota = CachedProbe(lambda: usage(timeout=20), 60)
_local = CachedProbe(local_metrics, 5)


def probe(wait=False):
    values = {k: dict(v) for k, v in _quota.get(wait).items()}
    local = _local.get(wait)
    if not local:
        # The first HTTP snapshot can precede the background session scan.
        local = {"scout": desktop_weekly(time.time())}
    for role, metrics in local.items():
        values.setdefault(role, {}).update(metrics)
    return values
