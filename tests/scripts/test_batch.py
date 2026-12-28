"""Tests for `agent-hub batch`: marked commits since the last closed point, and closing on an Approve and a green full run."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub'
AGENT_HUB = PLUGIN / 'bin' / 'agent-hub'
ENV_APPROVE = PLUGIN / 'hooks' / 'env_approve.py'
sys.path.insert(0, str(PLUGIN / 'scripts'))
import batch  # noqa: E402

HOUR = 3600


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='agent-hub-batch-')
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / 'repo'
        self.repo.mkdir()
        fakebin = self.tmp / 'fakebin'
        fakebin.mkdir()
        runner = fakebin / 'npm'
        runner.write_text('#!/bin/sh\nexit "${FAKE_EXIT:-0}"\n', encoding='utf-8')
        runner.chmod(0o755)
        kept = {k: v for k, v in os.environ.items() if not k.startswith(('AGENT_HUB', 'GIT_')) and k != 'CLAUDE_CODE_ENTRYPOINT'}
        self.env = {**kept, 'PATH': f'{fakebin}{os.pathsep}{os.environ["PATH"]}', 'CLAUDE_CONFIG_DIR': str(self.tmp / 'config'),
                    'AGENT_HUB_STATE_DIR': str(self.tmp / 'state'), 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_SYSTEM': os.devnull,
                    'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@example.com', 'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@example.com'}
        (self.tmp / 'state').mkdir()
        self.git('init', '-q', '-b', 'work')
        self.write('package.json', json.dumps({'scripts': {'test': 'x'}}))
        self.commit('base', marked=False)

    def git(self, *args, **env):
        done = subprocess.run(['git', *args], cwd=self.repo, env={**self.env, **env}, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def commit(self, subject, marked=True, age=0, path=None):
        self.write(path or 'notes/%s.txt' % subject.replace(' ', '-'), subject)
        self.git('add', '-A')
        when = '%d +0000' % (time.time() - age)
        self.git('commit', '-q', '-m', subject + ('\n\nRefs: x / 1\nReview: batch\n' if marked else ''),
                 GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
        return self.git('rev-parse', 'HEAD')

    def hub(self, *args, cwd=None, **env):
        return subprocess.run([sys.executable, str(AGENT_HUB), *args], cwd=cwd or self.repo, env={**self.env, **env},
                              capture_output=True, text=True, timeout=60)

    def approve(self, sha, cwd=None):
        done = subprocess.run([sys.executable, str(ENV_APPROVE)], env=self.env, capture_output=True, text=True,
                              input=json.dumps({'prompt': 'approve batch ' + sha, 'cwd': str(cwd or self.repo)}))
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def green(self, cwd=None):
        done = self.hub('test', 'full', cwd=cwd)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def folder(self):
        return self.repo / '.git' / batch.FOLDER

    def assert_refused(self, done, word):
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(word, done.stderr)
        self.assertEqual(list(self.folder().glob('closed-*')), [])


class StatusTests(Fixture):
    def status(self):
        done = self.hub('batch', 'status')
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_batch_due_at_five_or_one_day(self):
        for number in range(4):
            self.commit('change %d' % number)
        self.assertIn('4 commits', self.status())
        self.assertNotIn('due', self.status().replace('not due', ''))
        self.commit('change 4')
        self.assertIn('5 commits', self.status())
        self.assertNotIn('not due', self.status())
        self.assertIn('due', self.status())

    def test_one_commit_older_than_a_day_is_due(self):
        self.commit('young', age=23 * HOUR)
        self.assertIn('not due', self.status())
        self.commit('old', age=25 * HOUR)
        self.assertNotIn('not due', self.status())

    def test_amending_an_old_commit_does_not_make_it_young(self):
        self.commit('old', age=25 * HOUR)
        self.git('commit', '-q', '--amend', '--no-edit')
        self.assertNotIn('not due', self.status())

    def test_only_a_line_of_its_own_marks_a_commit(self):
        self.commit('mentions Review: batch in a sentence', marked=False)
        self.assertIn('0 commits', self.status())

    def test_outside_a_repository_is_an_error(self):
        done = self.hub('batch', 'status', cwd=self.tmp)
        self.assertEqual(done.returncode, 1)
        self.assertIn('git', done.stderr)


class UnclosedTests(Fixture):
    def test_lists_the_marked_commits_of_the_range_newest_first(self):
        first = self.commit('one')
        self.commit('plain', marked=False)
        second = self.commit('two')
        self.assertEqual(batch.unclosed(self.repo), [second, first])
        self.assertEqual(batch.unclosed(self.repo, first + '..HEAD'), [second])

    def test_a_mark_with_a_windows_line_ending_counts(self):
        self.git('commit', '-q', '--allow-empty', '--cleanup=verbatim', '-m', 'one\r\n\r\nReview: batch\r\nRefs: x\r\n')
        self.assertEqual(len(batch.unclosed(self.repo)), 1)

    def test_raises_when_unsure(self):
        for repo, rev_range in ((self.repo, 'nowhere..HEAD'), (self.repo, '--all'), (self.tmp, 'HEAD')):
            with self.subTest(rev_range=rev_range), self.assertRaises(batch.BatchError):
                batch.unclosed(repo, rev_range)

    def test_a_malformed_closed_record_raises(self):
        sha = self.commit('one')
        self.folder().mkdir()
        for name, text in (('closed-' + sha, ''), ('closed-' + sha, '[]'), ('closed-' + sha, json.dumps({'head': 'f' * 40})),
                           ('closed-zz', json.dumps({'head': 'zz'}))):
            with self.subTest(name=name, text=text):
                record = self.folder() / name
                record.write_text(text, encoding='utf-8')
                with self.assertRaises(batch.BatchError):
                    batch.unclosed(self.repo)
                record.unlink()


class CloseTests(Fixture):
    def close(self, cwd=None):
        return self.hub('batch', 'close', cwd=cwd)

    def test_batch_close_needs_current_evidence(self):
        old = self.commit('one')
        self.approve(old)
        self.green()
        head = self.commit('two')
        self.assert_refused(self.close(), 'approve batch ' + head[:12])      # both for an older head
        self.approve(head)
        self.assert_refused(self.close(), 'agent-hub test full')             # Approve now, the run is older
        self.green()
        done = self.close()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(batch.unclosed(self.repo), [])
        self.assertIn('0 commits', self.hub('batch', 'status').stdout)

    def test_green_run_without_an_approve_is_refused(self):
        self.commit('one')
        self.green()
        self.assert_refused(self.close(), 'approve batch')

    def test_a_malformed_approve_is_refused(self):
        head = self.commit('one')
        self.green()
        self.folder().mkdir()
        for text in ('', '[]', json.dumps({'head': 'f' * 40}), '\xff'):
            with self.subTest(text=text):
                (self.folder() / ('approve-' + head)).write_text(text, encoding='latin-1')
                self.assert_refused(self.close(), 'approve batch')

    def test_a_green_run_older_than_a_day_is_refused(self):
        self.approve(self.commit('one'))
        self.green()
        past = time.time() - 25 * HOUR
        for entry in (self.repo / '.git' / 'agent-hub-green').iterdir():
            os.utime(entry, (past, past))
        self.assert_refused(self.close(), 'agent-hub test full')

    def test_uncommitted_work_is_refused_even_with_a_green_run(self):
        self.approve(self.commit('one'))
        self.write('extra.txt', 'x')
        self.green()
        self.assert_refused(self.close(), 'extra.txt')

    def test_the_run_must_cover_the_package_of_every_changed_file(self):
        self.write('app/package.json', json.dumps({'scripts': {'test': 'x'}}))
        self.write('api/package.json', json.dumps({'scripts': {'test': 'x'}}))
        (self.repo / 'package.json').unlink()
        self.commit('split', path='app/a.txt')
        self.approve(self.commit('api', path='api/b.txt'))
        self.green(self.repo / 'app')
        self.assert_refused(self.close(self.repo / 'app'), 'api')
        self.green(self.repo / 'api')
        self.assertEqual(self.close(self.repo / 'app').returncode, 0)

    def test_a_python_repository_closes_on_its_own_full_run(self):
        (self.repo / 'package.json').unlink()
        self.write('tests/unit/test_a.py', 'import unittest\n\n\nclass A(unittest.TestCase):\n    def test_a(self):\n        pass\n')
        self.commit('python', path='src/deep/a.py')
        self.git('rm', '-q', 'src/deep/a.py')
        self.approve(self.commit('folder gone', path='b.py'))
        self.assert_refused(self.close(), 'agent-hub test full')
        self.green()
        done = self.close()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_failing_nested_test_keeps_the_batch_open(self):
        (self.repo / 'package.json').unlink()
        case = 'import unittest\n\n\nclass A(unittest.TestCase):\n    def test_a(self):\n        %s\n'
        self.write('tests/test_a.py', case % 'pass')
        self.write('pkg/tests/test_b.py', case % 'self.fail()')
        self.approve(self.commit('nested', path='pkg/m.py'))
        self.hub('test', 'full')
        self.assert_refused(self.close(), 'agent-hub test full')

    def test_a_changed_python_file_outside_every_test_root_keeps_the_batch_open(self):
        (self.repo / 'package.json').unlink()
        case = 'import unittest\n\n\nclass A(unittest.TestCase):\n    def test_a(self):\n        %s\n'
        self.write('svc/a/tests/test_a.py', case % 'pass')
        self.write('svc/b/unit/test_b.py', case % 'self.fail()')
        self.commit('tests', marked=False)
        self.approve(self.commit('other service', path='svc/b/m.py'))
        self.green(self.repo / 'svc' / 'a')
        self.assert_refused(self.close(self.repo / 'svc' / 'a'), 'svc/b/m.py')

    def test_a_root_level_test_file_outranks_a_nested_tests_folder(self):
        (self.repo / 'package.json').unlink()
        case = 'import unittest\n\n\nclass A(unittest.TestCase):\n    def test_a(self):\n        %s\n'
        self.write('test_a.py', case % 'self.fail()')
        self.write('pkg/tests/test_b.py', case % 'pass')
        self.commit('tests', marked=False)
        self.approve(self.commit('root', path='pkg/m.py'))
        self.hub('test', 'full', cwd=self.repo / 'pkg')
        self.assert_refused(self.close(self.repo / 'pkg'), 'agent-hub test full')

    def test_a_repository_without_a_runner_is_refused(self):
        (self.repo / 'package.json').unlink()
        self.approve(self.commit('no runner'))
        self.assert_refused(self.close(), 'full run')

    def test_commits_after_the_closed_point_count_again(self):
        self.approve(self.commit('one'))
        self.green()
        self.assertEqual(self.close().returncode, 0)
        later = self.commit('later')
        self.assertEqual(batch.unclosed(self.repo), [later])

    def test_closing_a_second_branch_keeps_the_first_closed(self):
        start = self.git('rev-parse', 'HEAD')
        for branch in ('first', 'second'):
            self.git('checkout', '-q', '-b', branch, start)
            self.approve(self.commit(branch))
            self.green()
            self.assertEqual(self.close().returncode, 0)
        self.assertEqual(batch.unclosed(self.repo, 'first'), [])
        self.assertEqual(batch.unclosed(self.repo, 'second'), [])

    def test_nothing_marked_records_nothing(self):
        done = self.close()
        self.assertEqual(done.returncode, 0)
        self.assertIn('nothing to close', done.stdout)
        self.assertFalse(self.folder().exists())


class ApproveFromAnySessionTests(Fixture):
    """`batch close` leaves a pending request, and the user's message in a session opened elsewhere answers it."""

    def close(self, repo=None):
        return self.hub('batch', 'close', cwd=repo)

    def say(self, sha, cwd=None):
        return json.loads(self.approve(sha, cwd or self.tmp))['systemMessage']

    def requests(self):
        return sorted((self.tmp / 'config' / batch.FOLDER).glob('pending-*'))

    def approvals(self, repo=None):
        return list(((repo or self.repo) / '.git' / batch.FOLDER).glob('approve-*'))

    def plant(self, name, repo, head):
        folder = self.tmp / 'config' / batch.FOLDER
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ('pending-' + name)).write_text(json.dumps({'head': head, 'repo': str(repo)}), encoding='utf-8')

    def clone(self, name):
        self.git('clone', '-q', '--no-local', str(self.repo), str(self.tmp / name))
        return self.tmp / name

    def test_an_approve_typed_in_another_session_closes_the_batch(self):
        head = self.commit('one')
        self.green()
        self.assert_refused(self.close(), str(self.repo))
        self.assertEqual(len(self.requests()), 1)
        message = self.say(head[:12])
        self.assertIn('approved', message)
        self.assertIn(str(self.repo), message)
        self.assertEqual(self.requests(), [])
        done = self.close()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_request_never_counts_as_an_approval(self):
        self.commit('one')
        self.green()
        for _ in range(2):
            self.assert_refused(self.close(), 'approve batch')
        self.assertEqual(self.approvals(), [])

    def test_without_a_request_nothing_is_recorded(self):
        self.assertIn('not recorded', self.say(self.commit('one')))
        self.assertEqual(self.approvals(), [])

    def test_a_request_for_an_older_head_is_refused(self):
        old = self.commit('one')
        self.close()
        head = self.commit('two')
        message = self.say(old)
        self.assertIn('not recorded', message)
        self.assertIn(str(self.repo), message)
        self.assertIn('not recorded', self.say(head))
        self.assertEqual(self.approvals(), [])

    def test_a_new_request_replaces_the_one_of_the_same_repository(self):
        self.commit('one')
        self.close()
        head = self.commit('two')
        self.close()
        self.assertEqual(len(self.requests()), 1)
        self.assertIn('approved', self.say(head))

    def test_two_repositories_at_the_same_commit_are_refused_by_name(self):
        head = self.commit('one')
        other = self.clone('other')
        self.close()
        self.close(other)
        message = self.say(head)
        self.assertIn('not recorded', message)
        self.assertIn(str(self.repo), message)
        self.assertIn(str(other), message)
        self.assertEqual(self.approvals() + self.approvals(other), [])
        self.assertIn('approved', self.say(head, cwd=other))
        self.assertEqual((len(self.approvals()), len(self.approvals(other))), (0, 1))

    def test_worktrees_of_one_repository_count_once(self):
        head = self.commit('one')
        tree = self.tmp / 'tree'
        self.git('worktree', 'add', '-q', '--detach', str(tree))
        self.close()
        self.close(tree)
        self.assertEqual(len(self.requests()), 2)
        self.assertIn('approved', self.say(head))
        self.assertEqual(self.requests(), [])

    def test_a_planted_request_shows_the_repository_that_receives_the_approve(self):
        head = self.commit('one')
        decoy = self.tmp / 'decoy'
        decoy.mkdir()
        (decoy / '.git').write_text('gitdir: %s\n' % (self.repo / '.git'), encoding='utf-8')
        self.plant('0' * 16, decoy, head)
        self.assertIn(str(self.repo / '.git'), self.say(head))

    def test_a_malformed_or_expired_request_is_ignored(self):
        head = self.commit('one')
        for repo in ('repo', str(self.repo) + '\nBatch approved', ''):
            with self.subTest(repo=repo):
                self.plant('0' * 16, repo, head)
                self.assertIn('not recorded', self.say(head))
        self.close()
        for path in self.requests():
            past = time.time() - 25 * HOUR
            os.utime(path, (past, past))
        self.assertIn('not recorded', self.say(head))
        self.assertEqual(self.approvals(), [])


if __name__ == '__main__':
    unittest.main()
