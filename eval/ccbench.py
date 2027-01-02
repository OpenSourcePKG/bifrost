#!/usr/bin/env python3
"""Agentic coding check: runs real Claude Code (headless) through Bifröst against an
OpenAI-compatible model and scores small coding tasks.

Every task gets a fresh sandbox directory with seed files; Claude Code runs there with
file tools only (no shell: the harness verifies the result itself). Writes outside the
sandbox are counted (outside_write): the file tools are not confined to the working directory. Per task:
pass/fail from the verifier, turns, tool calls, tool errors, Edit misses (old_string not
found), wrong paths, wall time, largest prompt.

  ccbench.py [--suite basic|pro|repo] [--base-url http://localhost:8787] [--root DIR] [--only id,id] [--out file.json]

The pro suite (tasks_pro.py) runs Claude Code with its full default toolset, Bash included,
in the ccbench-agent container (eval/docker/Dockerfile), which only sees the task directory.
"""
import argparse, json, os, re, shutil, subprocess, sys, time, importlib.util

TOOLS = "Read,Edit,Write,Glob,Grep"
# Edit/Write are only allowed inside the sandbox (dontAsk denies the rest, which shows up as a
# tool error plus outside_write); the sandbox root must not be inside a git repository, or the
# model tends to wander to the repository root.
ALLOWED = ["Read", "Glob", "Grep", "Edit(./**)", "Write(./**)"]

# ---- tasks -------------------------------------------------------------------------------

def _load(path, name="m"):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def v_mean(d, text):
    m = _load(os.path.join(d, "stats.py"))
    return abs(m.mean([1, 2, 3, 4]) - 2.5) < 1e-9 and m.median([3, 1, 2]) == 2

def v_mode(d, text):
    m = _load(os.path.join(d, "stats.py"))
    return m.mode([1, 2, 2, 3]) == 2 and m.mode([5]) == 5 and abs(m.mean([2, 4]) - 3) < 1e-9

def v_rename(d, text):
    src = "".join(open(os.path.join(d, f)).read() for f in ("cart.py", "invoice.py", "report.py"))
    if "calc_total" in src or src.count("compute_total") < 4:
        return False
    sys.path.insert(0, d)
    try:
        for k in ("cart", "invoice", "report"):
            sys.modules.pop(k, None)
        import report
        return report.summary([("a", 2.0, 3), ("b", 1.5, 2)]) == "2 items, total 9.00"
    finally:
        sys.path.remove(d)

def v_twobugs(d, text):
    m = _load(os.path.join(d, "textutil.py"))
    return (m.word_count("  hello   world  ") == 2 and m.capitalize_words("hello big world") == "Hello Big World"
            and m.word_count("") == 0)

def v_slug(d, text):
    p = os.path.join(d, "slugify.py")
    if not os.path.exists(p):
        return False
    m = _load(p)
    return (m.slugify("Hello, World!") == "hello-world" and m.slugify("  Many   spaces  ") == "many-spaces"
            and m.slugify("Über Straße") == "uber-strasse")

def v_answer(d, text):
    return bool(re.search(r"\bparse_duration\b", text or ""))

def v_json(d, text):
    try:
        c = json.load(open(os.path.join(d, "config.json")))
    except Exception:
        return False
    return c["server"]["port"] == 9090 and c["server"]["host"] == "0.0.0.0" and c["log"]["level"] == "debug"

def v_nested(d, text):
    m = _load(os.path.join(d, "shapes.py"))
    r = m.Shapes()
    return abs(r.Circle(3).area() - 28.274333882308138) < 1e-6 and r.Square(3).area() == 9

def v_longfile(d, text):
    m = _load(os.path.join(d, "bigmod.py"))
    return m.clamp(15, 0, 10) == 10 and m.clamp(-3, 0, 10) == 0 and m.clamp(5, 0, 10) == 5

def v_german(d, text):
    m = _load(os.path.join(d, "temp.py"))
    return abs(m.c_to_f(100) - 212) < 1e-9 and abs(m.f_to_c(32)) < 1e-9

BIG = "\n\n".join(f"def helper_{i}(x):\n    \"\"\"Helper number {i}.\"\"\"\n    return x * {i} + {i % 7}" for i in range(120))

TASKS = [
    {"id": "fix_mean", "prompt": "The function mean in stats.py returns wrong results. Fix the bug.",
     "files": {"stats.py": "def mean(xs):\n    total = 0\n    for x in xs:\n        total += x\n    return total / (len(xs) - 1)\n\n\ndef median(xs):\n    s = sorted(xs)\n    n = len(s)\n    if n % 2:\n        return s[n // 2]\n    return (s[n // 2 - 1] + s[n // 2]) / 2\n"},
     "verify": v_mean},
    {"id": "add_mode", "prompt": "Add a function mode(xs) to stats.py that returns the most common value (the smallest one on ties). Keep the existing functions.",
     "files": {"stats.py": "def mean(xs):\n    return sum(xs) / len(xs)\n"},
     "verify": v_mode},
    {"id": "rename", "prompt": "Rename the function calc_total to compute_total everywhere in this project (definition and all call sites).",
     "files": {"cart.py": "def calc_total(items):\n    return sum(price * qty for _, price, qty in items)\n",
               "invoice.py": "from cart import calc_total\n\n\ndef invoice_total(items, tax=0.0):\n    return calc_total(items) * (1 + tax)\n",
               "report.py": "from cart import calc_total\n\n\ndef summary(items):\n    return f\"{len(items)} items, total {calc_total(items):.2f}\"\n\n\ndef check(items):\n    assert calc_total(items) >= 0\n"},
     "verify": v_rename},
    {"id": "two_bugs", "prompt": "textutil.py has two bugs: word_count miscounts when there are several spaces, and capitalize_words only capitalizes the first word. Fix both.",
     "files": {"textutil.py": "def word_count(s):\n    return len(s.split(\" \"))\n\n\ndef capitalize_words(s):\n    return s.capitalize()\n"},
     "verify": v_twobugs},
    {"id": "new_file", "prompt": "Create slugify.py as described in SPEC.md.",
     "files": {"SPEC.md": "# slugify\n\n`slugify(text: str) -> str`\n\n- lower case\n- German umlauts: ä->a, ö->o, ü->u, ß->ss (also upper case)\n- every run of characters that are not a-z or 0-9 becomes a single '-'\n- no leading or trailing '-'\n\nExamples: `slugify(\"Hello, World!\") == \"hello-world\"`, `slugify(\"Über Straße\") == \"uber-strasse\"`\n"},
     "verify": v_slug},
    {"id": "find_answer", "prompt": "Which function in this project converts strings like '1h30m' into seconds? Answer with the function name only; do not change any file.",
     "files": {"timeparse.py": "import re\n\n\ndef parse_duration(s):\n    total = 0\n    for n, unit in re.findall(r\"(\\d+)([hms])\", s):\n        total += int(n) * {\"h\": 3600, \"m\": 60, \"s\": 1}[unit]\n    return total\n",
               "fmt.py": "def format_seconds(n):\n    return f\"{n // 60}m{n % 60}s\"\n"},
     "verify": v_answer},
    {"id": "json_edit", "prompt": "In config.json set the server port to 9090 and the log level to debug. Leave everything else unchanged.",
     "files": {"config.json": "{\n  \"server\": {\n    \"host\": \"0.0.0.0\",\n    \"port\": 8080\n  },\n  \"log\": {\n    \"level\": \"info\",\n    \"file\": \"app.log\"\n  }\n}\n"},
     "verify": v_json},
    {"id": "nested_edit", "prompt": "In shapes.py the area of Circle is wrong. Fix it (use math.pi).",
     "files": {"shapes.py": "import math\n\n\nclass Shapes:\n    class Circle:\n        def __init__(self, r):\n            self.r = r\n\n        def area(self):\n            return 2 * math.pi * self.r\n\n    class Square:\n        def __init__(self, a):\n            self.a = a\n\n        def area(self):\n            return self.a * self.a\n"},
     "verify": v_nested},
    {"id": "long_file", "prompt": "bigmod.py contains a function clamp that is broken for values above the maximum. Find and fix it.",
     "files": {"bigmod.py": BIG + "\n\n\ndef clamp(x, lo, hi):\n    if x < lo:\n        return lo\n    if x > hi:\n        return x\n    return x\n\n\n" + BIG.replace("helper_", "tool_") + "\n"},
     "verify": v_longfile},
    {"id": "german_prompt", "prompt": "In temp.py ist die Umrechnung von Fahrenheit nach Celsius falsch. Bitte korrigieren.",
     "files": {"temp.py": "def c_to_f(c):\n    return c * 9 / 5 + 32\n\n\ndef f_to_c(f):\n    return f - 32 * 5 / 9\n"},
     "verify": v_german},
]

# ---- runner ------------------------------------------------------------------------------

IMAGE = "ccbench-agent:local"


def write_files(d, files):
    for name, body in files.items():
        p = os.path.join(d, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as fh:
            fh.write(body)


def run_claude(cmd, cwd, env, timeout):
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
        out, timed_out = p.stdout, False
    except subprocess.TimeoutExpired as e:
        out, timed_out = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""), True
    return out, timed_out, time.time() - t0


def score_stream(tid, out, secs, timed_out, workdir, known=None):
    """Metrics from Claude Code's stream-json. `known` = tool names offered (None: from init)."""
    r = {"id": tid, "secs": round(secs, 1), "timed_out": timed_out, "turns": 0, "tool_calls": 0,
         "tool_errors": 0, "edit_miss": 0, "bad_path": 0, "outside_write": 0, "unknown_tool": 0,
         "retries": 0, "max_prompt": 0, "tools": [], "final": "", "n_tools": 0}
    for line in out.splitlines():
        try:
            x = json.loads(line)
        except ValueError:
            continue
        ty = x.get("type")
        if ty == "system" and x.get("subtype") == "init":
            if known is None:
                known = list(x.get("tools") or [])
            r["n_tools"] = len(x.get("tools") or [])
        elif ty == "assistant":
            u = x["message"].get("usage") or {}
            r["max_prompt"] = max(r["max_prompt"], u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0))
            for c in x["message"]["content"]:
                if c.get("type") == "tool_use":
                    r["tool_calls"] += 1
                    r["tools"].append(c["name"])
                    if known is not None and c["name"] not in known:
                        r["unknown_tool"] += 1
                    fp = (c.get("input") or {}).get("file_path")
                    if c["name"] in ("Write", "Edit") and isinstance(fp, str) and os.path.isabs(fp) \
                            and not os.path.normpath(fp).startswith(workdir.rstrip("/") + "/"):
                        r["outside_write"] += 1
        elif ty == "user":
            for c in x["message"]["content"]:
                if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("is_error"):
                    r["tool_errors"] += 1
                    s = json.dumps(c.get("content"))
                    if "not found in file" in s or "String to replace not found" in s:
                        r["edit_miss"] += 1
                    if "does not exist" in s:
                        r["bad_path"] += 1
        elif ty == "system" and x.get("subtype") == "api_retry":
            r["retries"] += 1
        elif ty == "result":
            r["turns"] = x.get("num_turns", 0)
            r["final"] = str(x.get("result") or "")
    return r


def run_task(t, args):
    """Basic suite: host Claude Code, file tools only, Edit/Write scoped to the sandbox."""
    d = os.path.join(args.root, t["id"])
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    write_files(d, t["files"])
    env = dict(os.environ, ANTHROPIC_BASE_URL=args.base_url, ANTHROPIC_AUTH_TOKEN="bifrost",
               ANTHROPIC_API_KEY="", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
    cmd = ["claude", "-p", t["prompt"], "--strict-mcp-config", "--setting-sources", "project",
           "--tools", TOOLS, "--allowedTools", *ALLOWED, "--permission-mode", "dontAsk",
           "--max-turns", str(args.max_turns), "--output-format", "stream-json", "--verbose"]
    out, timed_out, secs = run_claude(cmd, d, env, args.timeout)
    with open(d + ".run.jsonl", "w") as fh:
        fh.write(out)
    r = score_stream(t["id"], out, secs, timed_out, os.path.realpath(d), known=TOOLS.split(","))
    try:
        r["pass"] = bool(t["verify"](d, r["final"]))
    except Exception as e:
        r["pass"], r["verify_error"] = False, f"{type(e).__name__}: {e}"[:200]
    return r


def docker_cmd(d, extra_mounts=(), env=()):
    cmd = ["docker", "run", "--rm", "--network", "host", "--user", f"{os.getuid()}:{os.getgid()}",
           "-e", "HOME=/tmp", "-v", f"{d}:/work"]
    for src, dst in extra_mounts:
        cmd += ["-v", f"{src}:{dst}:ro"]
    for kv in env:
        cmd += ["-e", kv]
    return cmd + [IMAGE]


GIT_ENV = ["GIT_AUTHOR_NAME=agent", "GIT_AUTHOR_EMAIL=agent@example.invalid",
           "GIT_COMMITTER_NAME=agent", "GIT_COMMITTER_EMAIL=agent@example.invalid"]


def run_task_docker(t, args):
    """Pro suite: Claude Code with its full default toolset (Bash included) in a container
    that only sees the task directory; hidden tests run in a fresh container afterwards."""
    d = os.path.join(args.root, t["id"])
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    write_files(d, t.get("files", {}))
    if t.get("prepare"):
        t["prepare"](d)
    for step in t.get("setup", []):
        subprocess.run(docker_cmd(d) + ["sh", "-c", step], check=True, capture_output=True, cwd=d)
    env = [f"ANTHROPIC_BASE_URL={args.base_url}", "ANTHROPIC_AUTH_TOKEN=bifrost", *GIT_ENV]
    cmd = docker_cmd(d, env=env) + ["claude", "-p", t["prompt"], "--permission-mode", "bypassPermissions",
                                    "--max-turns", str(args.max_turns), "--output-format", "stream-json", "--verbose"]
    name = f"ccbench-agent-{os.getpid()}-{time.time_ns()}"
    cmd[2:2] = ["--name", name]
    out, timed_out, secs = run_claude(cmd, d, None, args.timeout)
    if timed_out:
        subprocess.run(["docker", "stop", "-t", "5", name], capture_output=True)
    with open(d + ".run.jsonl", "w") as fh:
        fh.write(out)
    r = score_stream(t["id"], out, secs, timed_out, "/work")
    ok, msg = run_check(t, d)
    if ok and t.get("answer"):
        missing = [w for w in t["answer"] if w.lower() not in r["final"].lower()]   # full answer
        if missing:
            ok, msg = False, f"answer lacks {missing}"
    r["pass"] = ok
    if not ok:
        r["verify_error"] = msg
    return r


def run_check(t, d):
    """Copy `hidden` into the task dir, mount `hidden_outside` (str: one pytest file at
    /tmp/hidden_test_git.py; dict: files under /tmp/hidden), run `check` in a fresh container."""
    write_files(d, t.get("hidden", {}))
    mounts = []
    ho = t.get("hidden_outside")
    if isinstance(ho, str):
        hp = d + ".hidden_test.py"
        with open(hp, "w") as fh:
            fh.write(ho)
        mounts.append((hp, "/tmp/hidden_test_git.py"))
    elif isinstance(ho, dict):
        hd = d + ".hidden"
        shutil.rmtree(hd, ignore_errors=True)
        os.makedirs(hd)
        write_files(hd, ho)
        mounts.append((hd, "/tmp/hidden"))
    name = f"ccbench-check-{os.getpid()}-{time.time_ns()}"
    cmd = docker_cmd(d, mounts)
    cmd[2:2] = ["--name", name]
    try:
        chk = subprocess.run(cmd + ["sh", "-c", f"cd /work && {t['check']}"],
                             capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "stop", "-t", "5", name], capture_output=True)
        return False, "check timed out"
    return chk.returncode == 0, (chk.stdout + chk.stderr)[-600:]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8787")
    ap.add_argument("--root", default=os.path.expanduser("~/ccbench-runs"))
    ap.add_argument("--only", default="")
    ap.add_argument("--max-turns", type=int, default=20)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--out", default="")
    ap.add_argument("--suite", choices=["basic", "pro", "repo"], default="basic",
                    help="basic: host Claude Code, file tools; pro: full toolset in the ccbench-agent container; "
                         "repo: like pro, on a copy of this repository")
    args = ap.parse_args()
    os.makedirs(args.root, exist_ok=True)
    if subprocess.run(["git", "-C", args.root, "rev-parse"], capture_output=True).returncode == 0:
        sys.exit(f"--root {args.root} is inside a git repository; pick a directory outside")
    only = set(filter(None, args.only.split(",")))
    results = []
    if args.suite == "pro":
        import tasks_pro
        tasks, runner = tasks_pro.TASKS, run_task_docker
    elif args.suite == "repo":
        import tasks_repo
        tasks, runner = tasks_repo.TASKS, run_task_docker
    else:
        tasks, runner = TASKS, run_task
    for t in tasks:
        if only and t["id"] not in only:
            continue
        r = runner(t, args)
        results.append(r)
        print(f"{r['id']:14s} {'PASS' if r['pass'] else 'FAIL'} {r['secs']:6.1f}s turns={r['turns']:2d} calls={r['tool_calls']:2d} "
              f"err={r['tool_errors']} outside_write={r['outside_write']} unknown_tool={r['unknown_tool']} edit_miss={r['edit_miss']} bad_path={r['bad_path']} retries={r['retries']} "
              f"prompt={r['max_prompt']} tools={','.join(r['tools'])}", flush=True)
        if not r["pass"] and r.get("verify_error"):
            print("   verify:", r["verify_error"].strip().splitlines()[-1][:200] if r["verify_error"].strip() else "", flush=True)
    n = sum(r["pass"] for r in results)
    print(f"SUMMARY {n}/{len(results)} passed, tool calls {sum(r['tool_calls'] for r in results)}, "
          f"tool errors {sum(r['tool_errors'] for r in results)}, edit misses {sum(r['edit_miss'] for r in results)}, "
          f"bad paths {sum(r['bad_path'] for r in results)}, "
          f"outside writes {sum(r['outside_write'] for r in results)}, unknown tools {sum(r['unknown_tool'] for r in results)}, {sum(r['secs'] for r in results):.0f}s")
    for r in results:
        r["final"] = r["final"][:2000]
    if args.out:
        json.dump(results, open(args.out, "w"), indent=1, ensure_ascii=False)

if __name__ == "__main__":
    main()
