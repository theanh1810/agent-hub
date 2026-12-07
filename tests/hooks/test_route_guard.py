"""Tests for hooks/route_guard.py: PreToolUse(Agent) routes a spawn by the task's Exec key and guards astra-* spawns."""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "hooks" / "route_guard.py"

TASKS = """# Tasks: c

## Wave 1

- [ ] 1.1 logic
  Exec: sonnet
  Files: src/a.py
  Covers: Login works
  Done when: x
  Test: unit
- [ ] 1.2 rename
  Exec: astra
  Files: config.yaml
  Covers: none
  Done when: x
  Test: script
"""


class Health(http.server.BaseHTTPRequestHandler):
    code = 200

    def do_GET(self):
        self.send_response(Health.code)
        self.end_headers()

    def log_message(self, *a):
        pass


class RouteGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.HTTPServer(("127.0.0.1", 0), Health)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d/_astra/health" % cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        Health.code = 200
        self._d = tempfile.TemporaryDirectory()
        self.cwd = self._d.name
        ch = Path(self.cwd) / "openspec" / "changes" / "c"
        ch.mkdir(parents=True)
        (ch / "tasks.md").write_text(TASKS)
        self.lst = Path(self.cwd) / ".cm-tmp" / "astra-files.txt"
        self.lst.parent.mkdir()
        self.lst.write_text("config.yaml\n")

    def tearDown(self):
        self._d.cleanup()

    def spawn(self, subagent, task_id="1.1", model=None, proxy=True, tasks=True, prompt=None, env_extra=None):
        env = {k: v for k, v in os.environ.items()
               if k not in ("ANTHROPIC_BASE_URL", "ASTRA_HEALTH_URL", "ASTRA_PROXY_PORT")}
        if proxy:
            env["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:1"
        env["ASTRA_HEALTH_URL"] = self.url
        if env_extra is not None:
            env.pop("ASTRA_HEALTH_URL")
            env.update(env_extra)
        if not tasks:
            (Path(self.cwd) / "openspec" / "changes" / "c" / "tasks.md").unlink(missing_ok=True)
        ti = {"subagent_type": subagent, "description": "d",
              "prompt": prompt if prompt is not None else ("task_id: %s\nDo it." % task_id if task_id else "Do it.")}
        if model:
            ti["model"] = model
        p = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, cwd=self.cwd, env=env,
                           input=json.dumps({"tool_name": "Agent", "tool_input": ti, "cwd": self.cwd}))
        out = p.stdout.strip()
        res = json.loads(out)["hookSpecificOutput"] if out else None
        return p.returncode, (res["permissionDecision"] if res else None), (res["permissionDecisionReason"] if res else "")

    def test_matching_routes_pass(self):
        self.assertEqual(self.spawn("agent-hub:implement", "1.1")[:2], (0, None))
        self.assertEqual(self.spawn("agent-hub:astra-write", "1.2")[:2], (0, None))

    def test_wrong_agent_denied_with_right_name(self):
        rc, dec, why = self.spawn("agent-hub:implement", "1.2")
        self.assertEqual(dec, "deny")
        self.assertIn("astra-write", why)
        rc, dec, why = self.spawn("agent-hub:astra-write", "1.1")
        self.assertEqual(dec, "deny")
        self.assertIn("implement", why)

    def test_model_override_on_astra_denied(self):
        rc, dec, why = self.spawn("agent-hub:astra-write", "1.2", model="opus")
        self.assertEqual(dec, "deny")
        self.assertIn("model", why)

    def test_model_override_on_other_agent_allowed(self):
        self.assertEqual(self.spawn("agent-hub:implement", "1.1", model="opus")[:2], (0, None))

    def test_proxy_down_denies_with_claude_role(self):
        Health.code = 503
        rc, dec, why = self.spawn("agent-hub:astra-run", None, tasks=False)
        self.assertEqual(dec, "deny")
        self.assertIn("agent-hub:test", why)
        rc, dec, why = self.spawn("agent-hub:astra-write", "1.2")
        self.assertIn("agent-hub:implement", why)

    def test_proxy_port_env_builds_the_health_url(self):
        port = str(self.srv.server_address[1])
        self.assertEqual(self.spawn("agent-hub:astra-write", "1.2", env_extra={"ASTRA_PROXY_PORT": port})[:2], (0, None))
        Health.code = 503
        self.assertEqual(self.spawn("agent-hub:astra-write", "1.2", env_extra={"ASTRA_PROXY_PORT": port})[1], "deny")

    def test_health_url_wins_over_proxy_port(self):
        env = {"ASTRA_HEALTH_URL": self.url, "ASTRA_PROXY_PORT": "1"}
        self.assertEqual(self.spawn("agent-hub:astra-write", "1.2", env_extra=env)[:2], (0, None))

    def test_health_url_default_and_garbage_port_fall_back_to_47821(self):
        sys.path.insert(0, str(SCRIPT.parent))
        try:
            import route_guard
        finally:
            sys.path.remove(str(SCRIPT.parent))
        default = "http://127.0.0.1:47821/_astra/health"
        for env in ({}, {"ASTRA_PROXY_PORT": ""}, {"ASTRA_PROXY_PORT": "abc"}, {"ASTRA_PROXY_PORT": "48 000"}):
            self.assertEqual(route_guard.health_url(env), default, env)
        self.assertEqual(route_guard.health_url({"ASTRA_PROXY_PORT": "48000"}), "http://127.0.0.1:48000/_astra/health")
        self.assertEqual(route_guard.health_url({"ASTRA_PROXY_PORT": "48000", "ASTRA_HEALTH_URL": "http://h/x"}), "http://h/x")

    def test_env_absent_denies_astra(self):
        rc, dec, why = self.spawn("agent-hub:astra-write", "1.2", proxy=False)
        self.assertEqual(dec, "deny")
        self.assertIn("agent-hub:implement", why)

    def test_no_tasks_md_is_prose_only(self):
        self.assertEqual(self.spawn("agent-hub:implement", "1.2", tasks=False)[:2], (0, None))
        self.assertEqual(self.spawn("agent-hub:astra-run", "9.9", tasks=False)[:2], (0, None))

    def test_no_task_id_or_unknown_task_passes(self):
        self.assertEqual(self.spawn("agent-hub:implement", None)[:2], (0, None))
        self.assertEqual(self.spawn("agent-hub:implement", "7.7")[:2], (0, None))

    def test_astra_spawn_uses_the_per_task_list_when_present(self):
        per = self.lst.with_name("astra-files-1.2.txt")
        per.write_text("config.yaml\n")
        os.utime(self.lst, (time.time() - 660, time.time() - 660))   # the shared list is stale, the task's own is fresh
        self.assertEqual(self.spawn("agent-hub:astra-write", "1.2")[:2], (0, None))
        os.utime(per, (time.time() - 660, time.time() - 660))
        self.assertEqual(self.spawn("agent-hub:astra-write", "1.2")[1], "deny")

    def test_astra_spawn_needs_a_fresh_files_list(self):
        self.lst.unlink()
        rc, dec, why = self.spawn("agent-hub:astra-write", "1.2")
        self.assertEqual(dec, "deny")
        self.assertIn("astra-files.txt", why)
        self.lst.write_text("config.yaml\n")
        os.utime(self.lst, (time.time() - 660, time.time() - 660))
        rc, dec, why = self.spawn("agent-hub:astra-run", None)
        self.assertEqual(dec, "deny")
        self.assertIn("older than 10 minutes", why)
        os.utime(self.lst, None)
        self.assertEqual(self.spawn("agent-hub:astra-write", "1.2")[:2], (0, None))

    def test_files_list_not_needed_for_claude_agents(self):
        self.lst.unlink()
        self.assertEqual(self.spawn("agent-hub:implement", "1.1")[:2], (0, None))

    def test_non_agent_tool_and_garbage_ignored(self):
        p = subprocess.run([sys.executable, str(SCRIPT)], input="garbage", capture_output=True, text=True, cwd=self.cwd)
        self.assertEqual((p.returncode, p.stdout.strip()), (0, ""))


if __name__ == "__main__":
    unittest.main()
