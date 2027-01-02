"""Exercise the live HTTP boundary with an isolated store and headless Chromium."""
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from cube.server import Handler, make_server
from cube.store import Store


@unittest.skipUnless(shutil.which("node"), "Browser test requires Node.js")
class Studio(unittest.TestCase):
    def test_dispatch_and_reset(self):
        script = Path(__file__).with_name("studio.cjs")
        check = subprocess.run(
            ["node", "-e", "require.resolve('playwright-core')"], cwd=script.parent,
            capture_output=True, timeout=5)
        if check.returncode:
            self.skipTest("Install playwright-core and Chromium for browser tests")
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, CUBE_SHAREDBRAIN_DIR=root))
        self.enterContext(patch.object(Handler, "log_message"))
        store = Store(root)
        store.post("polling", {"enabled": False})
        store.live = {"scout": dict(weekly_pct=39, bridge=dict(status="online", used_1h=2,
                                  hourly_limit=60, used_24h=15, daily_limit=400))}
        store.post("calibrate", {"core": "scout", "weekly_pct": 2, "fused": True})
        server = self.enterContext(make_server(port=0, store=store))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        with patch("cube.cli.web_dispatch", side_effect=AssertionError("unexpected run")) as run:
            subprocess.run(["node", str(script), f"http://127.0.0.1:{server.server_port}"],
                           timeout=35, check=True)
            run.assert_not_called()
        state = store.snapshot()
        self.assertEqual(len(state["tasks"]), 1)
        self.assertEqual(state["tasks"][0]["status"], "awaiting_confirm")
        self.assertEqual(state["cores"]["scout"]["window_state"], "ready")
