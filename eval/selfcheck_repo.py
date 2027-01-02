#!/usr/bin/env python3
"""Validates the repo suite's hidden checks: each task must FAIL on its prepared copy and
PASS after a reference solution (repo_explain: the file-state check must pass unchanged)."""
import json, os, shutil, sys
import ccbench, tasks_repo

MAPS_TEST = '''import { test } from "node:test";
import assert from "node:assert/strict";
import { repairToolName } from "../dist/translate/maps.js";

test("repairToolName", () => {
  assert.equal(repairToolName("Bash", ["Bash", "Read"]), "Bash");
  assert.equal(repairToolName("bash", ["Bash", "Read"]), "Bash");
  assert.equal(repairToolName("grep", ["Bash"]), "grep");
  assert.equal(repairToolName("x", ["X", "x2", "Y"]), "X");
  assert.equal(repairToolName("read", ["Read", "READ"]), "read");
});
'''


def edit(d, name, old, new):
    p = os.path.join(d, name)
    s = open(p).read()
    assert old in s, (name, old)
    open(p, "w").write(s.replace(old, new, 1))


def ref(tid, d):
    if tid == "repo_bug":
        edit(d, "src/translate/maps.ts", 'case "length":\n            return "end_turn";', 'case "length":\n            return "max_tokens";')
    elif tid == "repo_timeout":
        edit(d, "src/config.ts", "    defaultMaxTokens: number;", "    defaultMaxTokens: number;\n    upstreamTimeoutMs?: number;")
        edit(d, "src/config.ts", '        defaultMaxTokens: Number(env("DEFAULT_MAX_TOKENS", "1024")),',
             '        defaultMaxTokens: Number(env("DEFAULT_MAX_TOKENS", "1024")),\n'
             '        upstreamTimeoutMs: env("UPSTREAM_TIMEOUT_MS") ? Number(env("UPSTREAM_TIMEOUT_MS")) : undefined,')
        edit(d, "src/server.ts", "            body: JSON.stringify(oreq),\n        });",
             "            body: JSON.stringify(oreq),\n"
             "            signal: cfg.upstreamTimeoutMs ? AbortSignal.timeout(cfg.upstreamTimeoutMs) : undefined,\n        });")
        edit(d, "src/server.ts", "        const err = e as Error & { cause?: unknown };",
             "        const err = e as Error & { cause?: unknown };\n"
             '        if (err.name === "TimeoutError") return c.json(anthErr("api_error", "upstream timeout"), 504);')
        with open(os.path.join(d, "README.md"), "a") as fh:
            fh.write("\n`UPSTREAM_TIMEOUT_MS`: answer 504 when the upstream sends no headers in time.\n")
    elif tid == "repo_tests":
        os.makedirs(os.path.join(d, "test"), exist_ok=True)
        open(os.path.join(d, "test/maps.test.mjs"), "w").write(MAPS_TEST)
        p = os.path.join(d, "package.json")
        pkg = json.load(open(p))
        pkg["scripts"]["test"] = "npm run -s build && node --test test/*.test.mjs"
        json.dump(pkg, open(p, "w"), indent=2)
    elif tid == "repo_explain":
        pass
    else:
        raise KeyError(tid)


def prepare(t, d):
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    t["prepare"](d)


def main():
    root = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/ccbench-runs/selfcheck-repo")
    ok_all = True
    for t in tasks_repo.TASKS:
        d = os.path.join(root, t["id"], "seed")
        prepare(t, d)
        seed_ok, _ = ccbench.run_check(t, d)
        d2 = os.path.join(root, t["id"], "ref")
        prepare(t, d2)
        ref(t["id"], d2)
        ref_ok, msg = ccbench.run_check(t, d2)
        want_seed = t["id"] == "repo_explain"          # file check only; the answer decides
        good = (seed_ok == want_seed) and ref_ok
        ok_all &= good
        print(f"{t['id']:14s} seed={'pass' if seed_ok else 'fail'} ref={'pass' if ref_ok else 'fail'} {'OK' if good else 'BAD'}"
              + ("" if ref_ok else "  " + msg.strip()[-300:]))
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
