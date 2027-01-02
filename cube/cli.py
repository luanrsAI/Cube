"""Command line and opt-in local runner."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from .runners import codex_path, execute, scout_cache, xai_key
from .server import serve
from .store import BRIEF_LIMIT, CORES, Store, required


def dispatch(store, args):
    required(vars(args), "brief", BRIEF_LIMIT)
    if type(args.timeout) is not int or args.timeout <= 0:
        raise ValueError("timeout must be positive seconds")
    if args.exec == "grok-bot":
        if args.tier not in ("t1", "t2"):
            raise ValueError("grok-bot requires --tier t1 or t2")
    elif args.tier is not None:
        raise ValueError("--tier requires --exec grok-bot")
    if args.manual_gate and args.kind != "gate":
        raise ValueError("--manual-gate requires --kind gate")
    key = xai_key()
    if key and (key in args.brief or key in (args.event_id or "")):
        raise ValueError("remove credentials from dispatch input")
    if args.wait and not args.run:
        raise ValueError("--wait requires --run")
    if args.run:
        if args.exec == "codex":
            workspace = Path(args.workspace).expanduser().resolve()
            if not workspace.is_dir():
                raise ValueError("workspace must be a directory")
            options = dict(executable=codex_path(), workspace=str(workspace), timeout=args.timeout)
        elif args.exec == "grok-bot":
            options = dict(timeout=args.timeout, wait=args.wait)
        else:
            cached = scout_cache(store, args.kind, args.event_id, args.fresh, args.manual_gate,
                                 args.brief)
            if cached:
                return dict(ok=True, executor="grok", cache_hit=True, card=cached)
            options = dict(kind=args.kind, event_id=args.event_id, fresh=args.fresh)
    task = store.post("tasks", {"exec": args.exec, "brief": args.brief, "tier": args.tier})
    if args.run:
        if args.wait:
            return execute(store, task, options)
        try:
            subprocess.Popen([sys.executable, "-m", "cube.cli", str(store.path.parent),
                              task["id"], json.dumps(options)], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            store.finish_run(task["id"], {"action": "rework", "receipt": "worker failed"})
            raise
    return task


def web_dispatch(store, data):
    target = data.get("role", data.get("exec", "executor"))
    executor = {"executor": "codex", "scout": "grok", "codex": "codex",
                "grok": "grok", "grok-bot": "grok-bot"}.get(str(target))
    if not executor:
        raise ValueError("runner requires Executor or Scout")
    workspace = data.get("workspace", os.getcwd())
    if not isinstance(workspace, str) or not workspace.strip():
        raise ValueError("invalid workspace")
    return dispatch(store, argparse.Namespace(
        exec=executor, brief=required(data, "brief", BRIEF_LIMIT), workspace=workspace,
        tier=data.get("tier"), timeout=data.get("timeout", 600),
        kind="rt", event_id=None, fresh=False, manual_gate=False, run=True, wait=False))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="cube")
    parser.add_argument("--data-dir", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    server = commands.add_parser("serve")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=8765)
    commands.add_parser("status").add_argument("--json", action="store_true")
    task = commands.add_parser("dispatch")
    task.add_argument("--exec", choices=["codex", "grok", "grok-bot"], required=True)
    task.add_argument("--workspace", default=os.getcwd())
    task.add_argument("--kind", choices=["rt", "fc", "gate"], default="rt")
    task.add_argument("--event-id")
    task.add_argument("--fresh", action="store_true")
    task.add_argument("--manual-gate", action="store_true")
    task.add_argument("--run", action="store_true")
    task.add_argument("--wait", action="store_true")
    task.add_argument("--tier", choices=["t1", "t2"])
    task.add_argument("--timeout", type=int, default=600, help="runner timeout in seconds")
    source = task.add_mutually_exclusive_group()
    source.add_argument("brief", nargs="?")
    source.add_argument("--brief-file", type=Path)
    source.add_argument("--stdin", action="store_true")
    task.add_argument("--spec", type=Path, help="reference a workspace spec, or use it as the brief")
    calibrate = commands.add_parser("calibrate")
    calibrate.add_argument("--core", choices=CORES, required=True)
    calibrate.add_argument("--reset-now", action="store_true", required=True)
    gate = commands.add_parser("gate")
    for key in ("event-id", "gate", "reason"):
        gate.add_argument("--" + key, required=True)
    gate.add_argument("--override", action="store_true")
    commands.add_parser("verify").add_argument("--task-id", required=True)
    args = parser.parse_args(argv)
    store = Store(args.data_dir)
    try:
        if args.command == "init":
            store.path.parent.mkdir(parents=True, exist_ok=True)
            print("Read templates/TASK_BRIEF.md. Start with python -m cube serve")
            print("Open http://127.0.0.1:8765/ and press ? for the guide.")
            return
        if args.command == "serve":
            return serve(args.host, args.port, store)
        if args.command == "status":
            result = store.snapshot(wait=True)
            if not args.json:
                for core in result["cores"].values():
                    print(core["name"], core["status"], core["5h_pct"], core["weekly_pct"])
                return
        elif args.command == "dispatch":
            if args.stdin:
                if hasattr(sys.stdin, "buffer"):
                    args.brief = sys.stdin.buffer.read(BRIEF_LIMIT + 4).decode("utf-8-sig")
                else:
                    args.brief = sys.stdin.read(BRIEF_LIMIT + 1)
            if args.spec and not (args.stdin or args.brief_file or args.brief is not None):
                args.brief_file, args.spec = args.spec, None
            if args.brief_file:
                with args.brief_file.expanduser().open(encoding="utf-8-sig") as stream:
                    args.brief = stream.read(BRIEF_LIMIT + 1)
            if args.spec:
                args.brief = required(vars(args), "brief", BRIEF_LIMIT) + f"\n\nSpec: {args.spec}"
            result = dispatch(store, args)
        elif args.command == "calibrate":
            result = store.post("calibrate", dict(core=args.core, reset_now=args.reset_now))
        elif args.command == "gate":
            store.snapshot(wait=True)
            result = store.post("gates", vars(args))
        else:
            result = store.post(f"tasks/{args.task_id}/action", {"action": "verify"})
        print(json.dumps(result))
        return int(result.get("ok") is False)
    except (ValueError, KeyError, OSError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    from .store import lookup
    local = Store(sys.argv[1])
    with local.transaction() as state:
        pending = lookup(state["tasks"], sys.argv[2])
    if pending["status"] == "dispatched":
        execute(local, pending, json.loads(sys.argv[3]))
