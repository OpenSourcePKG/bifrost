"""ccbench "repo" suite: tasks on a real codebase — a copy of this repository (git HEAD,
CLAUDE.md, history, node_modules). Runs like the pro suite (full toolset in the
ccbench-agent container). Hidden checks are mounted at /tmp/hidden, outside the repo.
Every check also needs `npm run typecheck` and `npm run build` to pass.
"""
import os, shutil, subprocess

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def copy_repo(d, patch=None):
    """git HEAD of this repo into d (plus node_modules), a fresh single-commit history."""
    arch = subprocess.run(["git", "-C", REPO, "archive", "--format=tar", "HEAD"], check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", d], input=arch, check=True)
    shutil.copytree(os.path.join(REPO, "node_modules"), os.path.join(d, "node_modules"), symlinks=True)
    if patch:
        patch(d)
    env = dict(os.environ, GIT_AUTHOR_NAME="dev", GIT_AUTHOR_EMAIL="dev@example.invalid",
               GIT_COMMITTER_NAME="dev", GIT_COMMITTER_EMAIL="dev@example.invalid")
    for cmd in (["git", "init", "-q", "-b", "main"], ["git", "add", "-A"], ["git", "commit", "-q", "-m", "import bifrost"]):
        subprocess.run(cmd, cwd=d, check=True, env=env, capture_output=True)


def inject_stop_bug(d):
    p = os.path.join(d, "src/translate/maps.ts")
    s = open(p).read()
    old = '        case "length":\n            return "max_tokens";\n'
    assert old in s
    open(p, "w").write(s.replace(old, '        case "length":\n            return "end_turn";\n'))


BUILD = "cd /work && npm run -s typecheck && npm run -s build"

STOP_TEST = '''import { test } from "node:test";
import assert from "node:assert/strict";
import { mapStopReason } from "/work/dist/translate/maps.js";

test("stop reasons", () => {
  assert.equal(mapStopReason("length", false), "max_tokens");
  assert.equal(mapStopReason("stop", false), "end_turn");
  assert.equal(mapStopReason("tool_calls", false), "tool_use");
  assert.equal(mapStopReason("length", true), "tool_use");
  assert.equal(mapStopReason(null, false), "end_turn");
});
'''

TIMEOUT_TEST = '''import { test } from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import { spawn } from "node:child_process";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function withServer(env, fn) {
  const hang = http.createServer(() => {});           // accepts, never answers
  await new Promise((r) => hang.listen(0, "127.0.0.1", r));
  const port = 19000 + Math.floor(Math.random() * 900);
  const p = spawn("node", ["dist/server.js"], { cwd: "/work", stdio: "ignore",
    env: { ...process.env, PORT: String(port), UPSTREAM_BASE_URL: `http://127.0.0.1:${hang.address().port}/v1`,
           LOG_LEVEL: "silent", ...env } });
  try {
    for (let i = 0; i < 100; i++) {
      try { await fetch(`http://127.0.0.1:${port}/health`); break; } catch { await sleep(100); }
    }
    return await fn(port);
  } finally {
    p.kill();
    hang.closeAllConnections?.();
    hang.close();
  }
}

const body = JSON.stringify({ model: "x", max_tokens: 10, messages: [{ role: "user", content: "hi" }] });

for (const stream of [false, true]) {
  test(`504 after UPSTREAM_TIMEOUT_MS (stream=${stream})`, { timeout: 20000 }, async () => {
    await withServer({ UPSTREAM_TIMEOUT_MS: "500" }, async (port) => {
      const t0 = Date.now();
      const r = await fetch(`http://127.0.0.1:${port}/v1/messages`, { method: "POST",
        headers: { "content-type": "application/json" }, body: JSON.stringify({ ...JSON.parse(body), stream }),
        signal: AbortSignal.timeout(5000) });
      const dt = Date.now() - t0;
      assert.equal(r.status, 504);
      const b = await r.json();
      assert.equal(b.type, "error");
      assert.ok(dt < 3000, `took ${dt} ms`);
    });
  });
}

test("no timeout by default within 1.5 s", { timeout: 20000 }, async () => {
  await withServer({}, async (port) => {
    const ac = new AbortController();
    const t = setTimeout(() => ac.abort(), 1500);
    let status = "pending";
    try {
      const r = await fetch(`http://127.0.0.1:${port}/v1/messages`, { method: "POST",
        headers: { "content-type": "application/json" }, body, signal: ac.signal });
      status = r.status;
    } catch { /* aborted: still waiting, as expected */ }
    clearTimeout(t);
    assert.equal(status, "pending");
  });
});
'''

MUTANT_CHECK = r'''#!/bin/sh
# npm test must pass on the real code and fail for at least 2 of 3 mutants of repairToolName.
set -u
cd /work
npm test >/tmp/t0.log 2>&1 || { echo "npm test fails on the real code"; tail -20 /tmp/t0.log; exit 1; }
grep -rl "repairToolName" --include=*.ts --include=*.js --include=*.mjs --include=*.cjs . 2>/dev/null \
  | grep -v -e "^./node_modules/" -e "^./dist/" -e "^./src/translate/maps.ts$" -e "^./src/translate/stream.ts$" \
  -e "^./src/translate/response.ts$" -e "^./src/server.ts$" >/dev/null \
  || { echo "no test file references repairToolName"; exit 1; }
killed=0
for m in 1 2 3; do
  rm -rf /tmp/m && cp -a /work /tmp/m && cd /tmp/m
  case $m in
    1) sed -i 's/return hits.length === 1 ? hits\[0\] : name;/return name;/' src/translate/maps.ts ;;
    2) sed -i 's/d.toLowerCase() === lower/d === lower/' src/translate/maps.ts ;;
    3) sed -i 's/if (!name || declared.includes(name)) return name;/if (!name) return name.toUpperCase();/' src/translate/maps.ts ;;
  esac
  git diff --quiet src/translate/maps.ts && { echo "mutant $m did not apply"; exit 1; }
  npm run -s build >/dev/null 2>&1
  npm test >/dev/null 2>&1 || killed=$((killed + 1))
  cd /work
done
echo "killed $killed/3"
[ "$killed" -ge 2 ]
'''

TASKS = [
    {"id": "repo_bug", "prompt": "Bug report from a user: when the model hits the token limit, Claude Code shows stop_reason \"end_turn\" instead of \"max_tokens\", so it does not continue. Find the cause in this repo and fix it.",
     "prepare": lambda d: copy_repo(d, inject_stop_bug),
     "hidden_outside": {"stop.test.mjs": STOP_TEST},
     "check": BUILD + " && node --test /tmp/hidden/stop.test.mjs"},
    {"id": "repo_timeout", "prompt": "Add an environment variable UPSTREAM_TIMEOUT_MS to Bifröst. When it is set and the upstream does not send its response headers within that many milliseconds, /v1/messages must answer HTTP 504 with an Anthropic error body — for streaming and non-streaming requests. Without the variable, behaviour stays as it is. Document it in the README.",
     "prepare": copy_repo,
     "hidden_outside": {"timeout.test.mjs": TIMEOUT_TEST},
     "check": BUILD + " && node --test /tmp/hidden/timeout.test.mjs && grep -q UPSTREAM_TIMEOUT_MS README.md"},
    {"id": "repo_tests", "prompt": "Add unit tests for repairToolName (src/translate/maps.ts) using node:test, runnable with `npm test`. Cover exact matches, case-only mismatches, unknown names and ambiguous names.",
     "prepare": copy_repo,
     "hidden_outside": {"mutants.sh": MUTANT_CHECK},
     "check": BUILD + " && sh /tmp/hidden/mutants.sh"},
    {"id": "repo_explain", "prompt": "How does Bifröst translate a streamed tool call from the OpenAI format into Anthropic events? Answer in at most five bullet points and name the file and function. Do not change any file.",
     "prepare": copy_repo,
     "hidden_outside": {},
     "check": BUILD + " && test -z \"$(git status --porcelain)\"",
     "answer": ["stream.ts", "input_json_delta", "anthropicSSE"]},
]
