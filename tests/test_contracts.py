"""Regression tests for dispatch, file handoffs and quota synchronization."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from cube import cli, runners, telemetry
from cube.store import Store, contract_for


class Backend(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.brain = self.root / "brain"
        self.bridge = self.root / "bridge"
        self.enterContext(patch.dict(os.environ, CUBE_DATA=str(self.root),
                                     CUBE_SHAREDBRAIN_DIR=str(self.brain),
                                     CUBE_BRIDGE_DIR=str(self.bridge), XAI_API_KEY="test-key"))
        self.store = Store()
        self.probe = self.enterContext(patch.object(telemetry, "probe", return_value={}))

    def invoke(self, *args, code=0):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(cli.main(args), code)
        return json.loads(output.getvalue())

    def test_sources(self):
        path = self.root / "brief.md"
        path.write_text("界"*2048, encoding="utf-8-sig")
        for flag in ("--brief-file", "--spec"):
            task = self.invoke("dispatch", "--exec", "codex", flag, str(path))
            self.assertEqual(task["brief"], "界"*2048)
        with patch("sys.stdin", io.StringIO("test")):
            task = self.invoke("dispatch", "--exec", "codex", "--stdin", "--spec", "plan.md")
        self.assertEqual(task["brief"], "test\n\nSpec: plan.md")

    def test_invalid_dispatch(self):
        for args in (["--stdin", "two"], ["--brief-file", "one", "--stdin"],
                     ["--timeout", "0", "x"], ["--tier", "t1", "x"], ["test-key"], []):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                cli.main(["dispatch", "--exec", "codex", *args])
        self.assertEqual(self.store.snapshot()["tasks"], [])

    def test_all_sections(self):
        template = (Path(__file__).parents[1] / "templates/TASK_BRIEF.md").read_text("utf8")
        self.assertEqual(contract_for(template), template)
        self.assertEqual(contract_for(contract_for("brief")), contract_for("brief"))
        for number in range(1, 5):
            broken = template.replace(f"## {number}.", "## X.")
            self.assertNotEqual(contract_for(broken), broken)
        self.assertNotEqual(contract_for("1. A\n2. B\n3. C\n4. D"), "1. A\n2. B\n3. C\n4. D")

    def test_gate_prompt_bytes(self):
        request = dict(event_id="界", gate="event_plan", reason="文", override=True)
        with self.assertRaises(ValueError):
            self.store.post("gates", dict(request, gate="invalid"))
        prompt = self.store.post("gates", request)["prompt"]
        request["reason"] += "x" * (3072 - len(prompt.encode()))
        self.assertEqual(len(self.store.post("gates", request)["prompt"].encode()), 3072)
        with self.assertRaises(ValueError):
            self.store.post("gates", dict(request, reason=request["reason"]+"x"))

    def test_rework_limit_and_evidence(self):
        task = self.store.post("tasks", dict(brief="test"))
        route = f"tasks/{task['id']}/action"
        for i in range(3):
            task = self.store.post(route, dict(action="rework"))
            self.assertEqual(task["rework_rounds"], i+1)
            self.store.post(route, dict(action="complete", receipt="checked", log_file=__file__))
        for flag in (False, 1, "yes"):
            with self.assertRaises(ValueError):
                self.store.post(route, dict(action="rework", override=flag))
        self.store.post(route, dict(action="rework", override=True))
        self.store.post(route, dict(action="complete"))
        for data in ({}, dict(receipt=" "), dict(log_file=__file__), dict(receipt="ok"),
                     dict(receipt="ok", log_file=str(self.root)),
                     dict(receipt="ok", log_file=str(self.root / "missing"))):
            with self.assertRaises(ValueError):
                self.store.post(route, dict(action="verify", **data))
        self.assertEqual(self.store.post(route, dict(action="verify", receipt="ok",
                                                    log_file=__file__))["status"], "verified")

    def test_custom_timeout_and_redaction(self):
        with patch("cube.cli.codex_path", return_value="codex"), patch(
                "subprocess.run", side_effect=subprocess.TimeoutExpired(
                    "codex", 7, output=b"test-key", stderr=b"partial")) as run:
            result = self.invoke("dispatch", "--exec", "codex", "--run", "--wait",
                                 "--timeout", "7", "check", code=1)
        self.assertEqual(run.call_args.kwargs["timeout"], 7)
        self.assertEqual(result["state"], "rework")
        log = Path(result["log_file"]).read_bytes()
        self.assertIn(b"timed out", log)
        self.assertNotIn(b"test-key", log)

    def test_registry(self):
        reg = MagicMock()
        reg.QueryValueEx.return_value = ("registry-value", 1)
        with patch.dict(sys.modules, winreg=reg), patch.object(os, "name", "nt"):
            self.assertEqual(runners.xai_key(), "test-key")
            reg.OpenKey.assert_not_called()
            del os.environ["XAI_API_KEY"]
            self.assertEqual(runners.xai_key(), "registry-value")
            reg.OpenKey.assert_called_once_with(reg.HKEY_CURRENT_USER, "Environment")
            reg.QueryValueEx.side_effect = OSError
            self.assertIsNone(runners.xai_key())

    def test_bot_paths(self):
        del os.environ["CUBE_SHAREDBRAIN_DIR"], os.environ["CUBE_BRIDGE_DIR"]
        os.environ["LOCALAPPDATA"] = str(self.root)
        self.assertEqual(telemetry.sharedbrain_dir(), (Path.home() / "SharedBrain").resolve())
        self.assertEqual(telemetry.bridge_dir(), self.root / "AgyGrokBridge")

    def test_invalid_tiers(self):
        for args in ([], ["--tier", "t3"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                cli.main(["dispatch", "--exec", "grok-bot", *args, "check"])
        with self.assertRaises(ValueError):
            self.store.post("tasks", {"exec": "grok-bot", "tier": "t3", "brief": "check"})
        self.assertEqual(self.store.snapshot()["tasks"], [])

    def test_bot_wait_with_temporary_helpers(self):
        (self.brain / "_tools").mkdir(parents=True)
        self.bridge.mkdir()
        (self.brain / "_tools/write_helper.py").write_text(
            "import sys, pathlib\nassert sys.argv[2:] == ['--writer','agy']\n"
            "p=pathlib.Path(sys.argv[1]); p.parent.mkdir(parents=True,exist_ok=True)\n"
            "p.write_bytes(sys.stdin.buffer.read())\n")
        (self.bridge / "bridge_send.py").write_text(
            "import os,sys,pathlib,re\nassert sys.argv[1:] == ['--stdin']\n"
            "text=sys.stdin.buffer.read().decode(); assert 'XAI_API_KEY' not in os.environ\n"
            "m=re.match(r'\\[CUBE-TASK id=(\\w+) tier=(T[12])\\] ',text)\n"
            "p=pathlib.Path(os.environ['CUBE_SHAREDBRAIN_DIR'])/'handoff/to-agy'/('task-'+m[1]+'.md')\n"
            "p.parent.mkdir(parents=True,exist_ok=True)\n"
            "p.write_text('writer: grok\\nstatus: '+('done' if m[2]=='T1' else 'draft'))\n")
        self.store.scout_call(True)
        for tier, expected in (("t1", "completed"), ("t2", "awaiting_confirm")):
            result = self.invoke("dispatch", "--exec", "grok-bot", "--tier", tier,
                                 "--run", "--wait", "--timeout", "5", "research 界")
            self.assertEqual(result["state"], expected)
            path = self.brain / "handoff/to-grok" / f"task-{result['task_id']}.md"
            header, body = path.read_text("utf8").split("\n\n", 1)
            self.assertIn("status: ready", header)
            self.assertEqual("action: human_confirm" in header.splitlines(), tier == "t2")
            self.assertIn("research 界", body)
        self.assertEqual(len(self.store.snapshot()["calls"]), 1)

    def test_bot_snapshot_idempotent(self):
        task = self.store.post("tasks", {"exec": "grok-bot", "tier": "t2", "brief": "test"})
        reply = self.brain / "handoff/to-agy" / f"task-{task['id']}.md"
        reply.parent.mkdir(parents=True)
        for invalid in ("status: ready\n\nstatus: done", "writer: agy\nstatus: done",
                        "task_id: other\nstatus: done", "status: draft\nstatus: done"):
            reply.write_text(invalid)
            self.assertEqual(self.store.snapshot()["tasks"][0]["status"], "dispatched")
        for status, expected in (("draft", "awaiting_confirm"), ("done", "completed")):
            reply.write_text(f"---\nstatus: {status}\n---\n\nreport")
            snapshot = self.store.snapshot()
            self.assertEqual(snapshot["tasks"][0]["status"], expected)
            self.assertEqual(Store().snapshot()["links"], snapshot["links"])
        self.store.post(f"tasks/{task['id']}/action", dict(action="verify"))
        self.assertEqual(self.store.snapshot()["tasks"][0]["status"], "verified")

    def test_bot_error_and_late_reply(self):
        args = ("dispatch", "--exec", "grok-bot", "--tier", "t1", "--run", "--wait", "check")
        with patch("subprocess.run", side_effect=OSError) as run:
            self.assertEqual(self.invoke(*args, code=1)["state"], "rework")
            run.assert_called_once()
        with patch("subprocess.run"), patch("cube.runners.time.monotonic", side_effect=[0, 0, 0, 601]):
            result = self.invoke(*args, code=1)
        self.assertEqual(result["state"], "dispatched")
        self.store.post(f"tasks/{result['task_id']}/action", dict(action="cancel"))
        reply = self.brain / "handoff/to-agy" / f"task-{result['task_id']}.md"
        reply.parent.mkdir(parents=True)
        reply.write_text("status: done")
        self.assertEqual(self.store.snapshot()["tasks"][-1]["status"], "cancelled")

    def test_manual_api_reset(self):
        self.probe.return_value = {"scout": dict(weekly_pct=20, bridge=dict(weekly_limit=3))}
        with patch("cube.store.datetime") as clock:
            # Keep the reset strictly between calls even on a coarse system clock.
            clock.now.return_value = datetime.now(UTC) - timedelta(seconds=2)
            self.store.scout_call(True)
            clock.now.return_value += timedelta(seconds=1)
            self.invoke("calibrate", "--core", "scout", "--reset-now")
        scout = self.store.snapshot()["cores"]["scout"]
        self.assertEqual((scout["weekly_pct"], scout["weekly_calls"], scout["fused"]), (100, 0, False))
        self.assertEqual(scout["desktop_bot"]["weekly_pct"], 20)
        self.assertIsNone(scout["weekly_reset_at"])
        self.store.scout_call()
        self.assertEqual(self.store.snapshot()["cores"]["scout"]["weekly_pct"], 99)
        self.store.scout_call(True)
        self.assertTrue(self.store.snapshot()["cores"]["scout"]["fused"])

    def test_manual_anchor_and_new_activity(self):
        self.probe.return_value = {"executor": {"5h_pct": 2, "updated_at": datetime.now(UTC).isoformat()}}
        reset = self.invoke("calibrate", "--core", "executor", "--reset-now")
        self.assertEqual(self.store.snapshot()["cores"]["executor"]["window_state"], "ready")
        # Two consecutive reads of the system clock can have the same timestamp.
        newer = datetime.fromisoformat(reset["reset_anchor"]) + timedelta(microseconds=1)
        self.probe.return_value = {"executor": {"5h_pct": 96, "updated_at": newer.isoformat()}}
        self.assertEqual(self.store.snapshot(wait=True)["cores"]["executor"]["5h_pct"], 96)

    def test_early_reset_threshold(self):
        future = datetime.now(UTC)+timedelta(hours=1)
        def read(pct):
            self.probe.return_value = {"executor": {"5h_pct": pct, "5h_reset_at": future.isoformat()}}
            return self.store.snapshot(wait=True)["cores"]["executor"]
        self.store.post("calibrate", dict(core="executor", pct=1, fused=True))
        self.assertTrue(read(2)["fused"])
        self.assertTrue(read(6.99)["fused"])
        core = read(11.99)
        self.assertFalse(core["fused"])
        self.assertEqual(core["5h_pct"], 11.99)
        self.assertEqual(core["early_resets"], ["5h"])
        self.assertFalse(Store().snapshot()["cores"]["executor"]["fused"])

    def test_rollout_early_reset(self):
        now = datetime.now(UTC)
        path = self.root / "rollout-new.jsonl"
        records = [dict(timestamp=(now-timedelta(seconds=i)).isoformat(), rate_limits=dict(
            primary=dict(used_percent=used, resets_at=now.timestamp()+3600))) for i, used in ((1, 82), (0, 77))]
        path.write_text("\n".join(map(json.dumps, records)))
        self.assertEqual(telemetry.rollout_limits(self.root)["early_resets"], ["5h"])
        records[0]["rate_limits"]["primary"]["resets_at"] = now.timestamp()
        path.write_text("\n".join(map(json.dumps, records)))
        self.assertNotIn("early_resets", telemetry.rollout_limits(self.root))

    def test_expired_manual_timer_yields_to_activity(self):
        reset = self.store.post("calibrate", dict(core="hub", pct=4, reset_hours=0, fused=True))
        hub = self.store.snapshot()["cores"]["hub"]
        self.assertEqual((hub["window_state"], hub["5h_pct"], hub["fused"]), ("ready", 100, False))
        newer = datetime.fromisoformat(reset["reset_at"]) + timedelta(microseconds=1)
        self.probe.return_value = {"hub": {"5h_pct": 91, "updated_at": newer.isoformat()}}
        self.assertEqual(self.store.snapshot(wait=True)["cores"]["hub"]["5h_pct"], 91)
        self.store.post("calibrate", dict(core="scout", reset_hours=0, fused=True))
        self.assertFalse(self.store.snapshot()["cores"]["scout"]["fused"])
        self.store.scout_call(True)
        self.assertTrue(self.store.snapshot()["cores"]["scout"]["fused"])
