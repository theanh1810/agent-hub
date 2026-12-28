"""Tests for plugins/agent-hub/hooks/keep_awake.py and its hooks.json wiring (unittest and pytest).

No case starts a real caffeinate: the process start, the ps lookup and the kill are replaced.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HOOKS = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "hooks"
SCRIPT = HOOKS / "keep_awake.py"
_spec = importlib.util.spec_from_file_location("keep_awake", SCRIPT)
ka = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ka)


class KeepAwake(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.alive = {}  # pid -> identity, what ps would answer
        self.started = []  # (argv, kwargs)
        self.killed = []
        self.which = "/usr/bin/caffeinate"
        for patcher in (mock.patch.dict(os.environ, {"AGENT_HUB_STATE_DIR": str(self.tmp)}),
                        mock.patch.object(ka.shutil, "which", lambda name: self.which),
                        mock.patch.object(ka.subprocess, "Popen", self.popen),
                        mock.patch.object(ka, "identity", lambda pid: self.alive.get(pid, "")),
                        mock.patch.object(ka.os, "kill", self.kill)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def popen(self, argv, **kwargs):
        pid = 1000 + len(self.started)
        self.started.append((argv, kwargs))
        self.alive[pid] = "start-%d caffeinate" % pid
        return mock.Mock(pid=pid)

    def kill(self, pid, _signal):
        self.killed.append(pid)
        del self.alive[pid]

    def test_one_process_per_session(self):
        ka.main()
        ka.main()
        self.assertEqual(list(self.alive), [1001])
        self.assertEqual(self.killed, [1000])

    def test_starts_on_mains_power_only_with_a_time_limit(self):
        ka.main()
        self.assertEqual(self.started[0][0], ["/usr/bin/caffeinate", "-s", "-t", str(ka.LIMIT_S)])

    def test_the_process_is_detached_from_the_hook(self):
        ka.main()
        kwargs = self.started[0][1]
        self.assertTrue(kwargs["start_new_session"])
        for stream in ("stdin", "stdout", "stderr"):
            self.assertEqual(kwargs[stream], subprocess.DEVNULL)

    def test_nothing_starts_without_caffeinate(self):
        self.which = None
        ka.main()
        self.assertEqual(self.started, [])
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_a_reused_pid_is_not_killed(self):
        ka.main()
        self.alive[1000] = "later caffeinate"  # same pid, another process
        ka.main()
        self.assertEqual(self.killed, [])

    def test_an_expired_process_is_replaced_without_a_kill(self):
        ka.main()
        del self.alive[1000]
        ka.main()
        self.assertEqual(self.killed, [])
        self.assertEqual(list(self.alive), [1001])

    def test_a_process_it_did_not_start_is_left_alone(self):
        self.alive[55] = "other caffeinate"
        ka.main()
        ka.main()
        self.assertIn(55, self.alive)

    def test_an_unusable_state_file_is_ignored(self):
        for text in ("{", "[]", '{"pid": -1, "identity": ""}', '{"pid": "1", "identity": "x"}', '{"pid": true, "identity": "x"}'):
            ka.main()
            next(self.tmp.rglob("keep-awake.json")).write_text(text, encoding="utf-8")
            self.killed.clear()
            ka.main()
            self.assertEqual(self.killed, [], text)

    def test_a_concurrent_renewal_starts_nothing(self):
        busy = mock.Mock(LOCK_EX=2, LOCK_NB=4)
        busy.flock.side_effect = BlockingIOError()
        with mock.patch.object(ka, "fcntl", busy):
            ka.main()
        self.assertEqual(self.started, [])

    def test_a_process_that_cannot_be_recorded_is_ended(self):
        for target, name in ((ka._state, "save"), (ka, "identity")):
            with self.subTest(failing=name):
                stub = mock.Mock(pid=2000)
                with mock.patch.object(ka.subprocess, "Popen", return_value=stub), \
                        mock.patch.object(target, name, side_effect=OSError("boom")):
                    ka.main()
                stub.terminate.assert_called_once_with()

    def test_a_process_ps_cannot_show_is_ended(self):
        def popen(argv, **kwargs):
            self.alive[3000] = "caffeinate"
            return mock.Mock(pid=3000, terminate=lambda: self.alive.pop(3000))
        with mock.patch.object(ka.subprocess, "Popen", popen), mock.patch.object(ka, "identity", lambda pid: ""):
            ka.main()
        self.assertEqual(self.alive, {})

    def test_a_hanging_lookup_of_the_old_process_leaves_only_the_recorded_one(self):
        ka.main()

        def identity(pid):
            if pid == 1000:
                raise subprocess.TimeoutExpired("ps", ka.PS_TIMEOUT_S)
            return self.alive.get(pid, "")

        with mock.patch.object(ka, "identity", identity):
            ka.main()
        record = json.loads(next(self.tmp.rglob("keep-awake.json")).read_text(encoding="utf-8"))
        self.assertEqual(list(self.alive), [record["pid"]])

    def test_a_fault_is_silent(self):
        with mock.patch.object(ka.subprocess, "Popen", side_effect=OSError("boom")), \
                mock.patch.object(ka.sys, "stdout") as out, mock.patch.object(ka.sys, "stderr") as err:
            self.assertIsNone(ka.main())
        out.write.assert_not_called()
        err.write.assert_not_called()


class Identity(unittest.TestCase):
    def test_identity_is_the_ps_start_time_and_command(self):
        done = subprocess.CompletedProcess([], 0, stdout="Mon Dec 28 01:00:00 2026 caffeinate -s -t 3600\n")
        with mock.patch.object(ka.subprocess, "run", return_value=done) as run:
            self.assertEqual(ka.identity(7), "Mon Dec 28 01:00:00 2026 caffeinate -s -t 3600")
        self.assertEqual(run.call_args.args[0], ["ps", "-o", "lstart=,command=", "-p", "7"])
        self.assertIn("timeout", run.call_args.kwargs)


class Wiring(unittest.TestCase):
    def test_hub_agent_spawns_run_it(self):
        groups = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]["SubagentStart"]
        matchers = [g["matcher"] for g in groups for h in g["hooks"] if "/hooks/keep_awake.py" in h["command"]]
        self.assertEqual(matchers, ["^agent-hub:"])

    def test_the_script_is_a_silent_allow_where_caffeinate_is_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, PATH=tmp, AGENT_HUB_STATE_DIR=tmp)
            proc = subprocess.run([sys.executable, str(SCRIPT)], input='{"agent_type":"agent-hub:test"}', capture_output=True,
                                  text=True, env=env, cwd=tmp, timeout=30)
            self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))
            self.assertEqual(os.listdir(tmp), [])


if __name__ == "__main__":
    unittest.main()
