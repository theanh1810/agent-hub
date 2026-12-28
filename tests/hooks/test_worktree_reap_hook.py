"""Tests for hooks/worktree_reap.py: the SessionStart reap runs local checks only and never blocks the session start (unittest and pytest)."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub"
HOOK = PLUGIN / "hooks" / "worktree_reap.py"
SLOTS = PLUGIN / "scripts" / "worktree_slots.py"
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]


def git(cwd, *args):
    return subprocess.run(GIT + list(args), cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class ReapHookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="reap-hook-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.parent = self.root / "proj"
        (self.parent / ".agent-hub" / "worktrees").mkdir(parents=True)

    def run_hook(self, cwd, raw=None):
        env = dict(os.environ, HOME=str(self.root), CLAUDE_CONFIG_DIR=str(self.root / "cfg"))
        payload = {"hook_event_name": "SessionStart", "source": "startup", "cwd": str(cwd)}
        return subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, cwd=str(self.root), env=env,
                              input=raw if raw is not None else json.dumps(payload))

    def project(self):
        (self.parent / ".agent-hub" / "project.json").write_text(json.dumps({"name": "p", "docs": "required", "repos": {}}))

    def test_folder_without_project_json_prints_nothing(self):
        p = self.run_hook(self.parent)
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_kept_worktree_is_reported_as_additional_context(self):
        self.project()
        (self.parent / ".agent-hub" / "worktrees" / "r--w.json").write_text("{}")
        p = self.run_hook(self.parent)
        self.assertEqual(p.returncode, 0)
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "SessionStart")
        self.assertIn("KEEP ", out["additionalContext"])
        self.assertIn("marker-unreadable", out["additionalContext"])

    def test_project_with_no_worktrees_prints_nothing(self):
        self.project()
        p = self.run_hook(self.parent)
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_garbage_stdin_exits_zero(self):
        self.assertEqual(self.run_hook(self.parent, raw="{not json").returncode, 0)

    def test_hook_source_never_passes_force(self):
        self.assertNotIn("--force", HOOK.read_text())


class SlotReleaseAtSessionStartTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="reap-slot-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cfg = self.root / "cfg"
        stubs = self.root / "stubs"
        stubs.mkdir()
        (stubs / "gh").write_text('#!/bin/sh\n[ -n "$STUB_GH_OUT" ] || exit 1\necho "$STUB_GH_OUT"\n')
        (stubs / "gh").chmod(0o755)
        self.env = dict(os.environ, HOME=str(self.root), CLAUDE_CONFIG_DIR=str(self.cfg), GIT_CONFIG_GLOBAL=os.devnull,
                        PATH=str(stubs) + os.pathsep + os.environ["PATH"])
        self.repo = self.root / "app"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "a.txt").write_text("one\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "init")

    def register(self):
        self.hub = self.root / "hub"
        (self.hub / ".agent-hub").mkdir(parents=True)
        (self.hub / ".agent-hub" / "project.json").write_text(
            json.dumps({"repos": {"api": {"path": str(self.repo), "base_branch": "main"}}}))
        (self.cfg / "agent-hub").mkdir(parents=True)
        (self.cfg / "agent-hub" / "projects.json").write_text(json.dumps({"parents": [str(self.hub)]}))

    def take(self, branch, work=True):
        done = subprocess.run([sys.executable, str(SLOTS), "new", branch, "--repo", str(self.repo)],
                              env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        slot = Path(done.stdout.strip())
        if work:
            (slot / (branch + ".txt")).write_text("work\n")
            git(slot, "add", "-A")
            git(slot, "commit", "-qm", "work")
        return slot

    def backdate(self, *slots):
        """as if taken two days ago, so the session start does not keep the slot as fresh"""
        for slot in slots:
            record = next(self.root.rglob(slot.name + ".slot.json"))
            record.write_text(json.dumps(dict(json.loads(record.read_text()), taken=int(time.time()) - 2 * 86400)))

    def process_inside(self, slot):
        inside = subprocess.Popen([sys.executable, "-c", "import sys; print(flush=True); sys.stdin.read()"], cwd=slot,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(inside.communicate)
        inside.stdout.readline()

    def merge(self, branch):
        git(self.repo, "merge", "-q", "--ff-only", branch)

    def start_session(self, cwd, **env):
        done = subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, cwd=str(self.root),
                              env=dict(self.env, **env), input=json.dumps({"cwd": str(cwd)}))
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"] if done.stdout else ""

    def assert_released(self, slot, branch):
        self.assertEqual(git(slot, "branch", "--show-current"), "")
        self.assertTrue(git(self.repo, "branch", "--list", branch))

    def test_merged_slot_of_a_project_is_released_and_nothing_is_removed(self):
        self.register()
        slot = self.take("done")
        self.merge("done")
        self.backdate(slot)
        self.assertIn("released api--1", self.start_session(self.hub))
        self.assert_released(slot, "done")
        self.assertTrue((slot / "done.txt").is_file())

    def test_merged_slot_of_an_unregistered_repo_is_released_from_a_session_in_that_repo(self):
        slot = self.take("done")
        self.merge("done")
        self.backdate(slot)
        self.assertIn("released app-", self.start_session(self.repo))
        self.assert_released(slot, "done")

    def test_squash_merged_slot_seen_by_gh_is_released(self):
        self.register()
        slot = self.take("done")
        head = git(slot, "rev-parse", "HEAD")
        self.backdate(slot)
        self.start_session(self.hub, STUB_GH_OUT=json.dumps([{"headRefName": "done", "headRefOid": head}]))
        self.assert_released(slot, "done")

    def test_unmerged_dirty_and_just_taken_slots_are_kept(self):
        self.register()
        dirty = self.take("dirty")
        self.merge("dirty")
        (dirty / "a.txt").write_text("unsaved\n")
        unmerged = self.take("open")
        fresh = self.take("fresh", work=False)
        self.backdate(dirty, unmerged)
        self.assertEqual(self.start_session(self.hub), "")
        for slot, branch in ((dirty, "dirty"), (unmerged, "open"), (fresh, "fresh")):
            self.assertEqual(git(slot, "branch", "--show-current"), branch)
        self.assertEqual((dirty / "a.txt").read_text(), "unsaved\n")

    def test_merged_slot_with_a_process_inside_is_kept(self):
        self.register()
        slot = self.take("busy")
        self.merge("busy")
        self.backdate(slot)
        self.process_inside(slot)
        self.start_session(self.hub)
        self.assertEqual(git(slot, "branch", "--show-current"), "busy")

    def test_only_marked_merged_slot_released(self):
        self.register()
        idle = self.take("idle")
        self.merge("idle")
        used = self.take("used")
        self.merge("used")
        self.backdate(idle, used)
        self.process_inside(used)
        unmarked = self.hub / ".worktrees" / "api--3"
        git(self.repo, "worktree", "add", "-q", "-b", "older", str(unmarked), "main")
        report = self.start_session(self.hub)
        self.assertEqual([ln for ln in report.splitlines() if ln.startswith("released ")], ["released api--1"])
        self.assert_released(idle, "idle")
        records = self.hub / ".agent-hub" / "slots"
        self.assertEqual(json.loads((records / "api--1.slot.json").read_text())["state"], "free")
        self.assertEqual(git(used, "branch", "--show-current"), "used")
        self.assertEqual(json.loads((records / "api--2.slot.json").read_text())["state"], "taken")
        self.assertEqual(git(unmarked, "branch", "--show-current"), "older")
        self.assertFalse((records / "api--3.slot.json").exists())

    def test_a_worktree_without_a_slot_record_is_untouched(self):
        self.register()
        old = self.hub / ".worktrees" / "api--1"
        git(self.repo, "worktree", "add", "-q", "-b", "older", str(old))
        self.start_session(self.hub)
        self.assertEqual(git(old, "branch", "--show-current"), "older")


if __name__ == "__main__":
    unittest.main()
