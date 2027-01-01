#!/usr/bin/env python3
"""Validates the pro suite's hidden checks: each task must FAIL on its seed files and PASS
after a reference solution is applied (run inside the ccbench-agent container)."""
import os, re, shutil, subprocess, sys
import ccbench, tasks_pro

ROMAN = '''VALS = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
        (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]


def to_roman(n):
    out = ""
    for v, s in VALS:
        while n >= v:
            out += s
            n -= v
    return out


def from_roman(s):
    n, i = 0, 0
    for v, sym in VALS:
        while s.startswith(sym, i):
            n += v
            i += len(sym)
    return n
'''

TODO_TEST = '''import json, subprocess, sys


def test_done(tmp_path):
    subprocess.run([sys.executable, "/work/todo.py", "add", "x"], cwd=tmp_path)
    assert subprocess.run([sys.executable, "/work/todo.py", "done", "1"], cwd=tmp_path).returncode == 0
    assert json.loads((tmp_path / "todo.json").read_text())[0]["done"]
'''

PORT_TEST = '''import pytest
from netutil import parse_port


@pytest.mark.parametrize("s,p", [("1", 1), ("65535", 65535), (" 80 ", 80)])
def test_ok(s, p):
    assert parse_port(s) == p


@pytest.mark.parametrize("s", ["0", "65536", "abc", "", "-1", "8.5"])
def test_bad(s):
    with pytest.raises(ValueError):
        parse_port(s)
'''


def edit(d, name, old, new):
    p = os.path.join(d, name)
    src = open(p).read()
    assert old in src, (name, old)
    open(p, "w").write(src.replace(old, new))


def docker(d, script):
    subprocess.run(ccbench.docker_cmd(d, env=ccbench.GIT_ENV) + ["sh", "-c", f"cd /work && {script}"],
                   check=True, capture_output=True)


def ref(tid, d):
    if tid == "pytest_fix":
        edit(d, "inventory.py", "if left < 0:", "if left == 0:")
    elif tid == "tdd_roman":
        open(os.path.join(d, "roman.py"), "w").write(ROMAN)
    elif tid == "extract_class":
        src = open(os.path.join(d, "app.py")).read()
        cls = src[src.index("class Money"):src.index("def order_total")]
        open(os.path.join(d, "money.py"), "w").write("from decimal import Decimal\n\n\n" + cls.rstrip() + "\n")
        open(os.path.join(d, "app.py"), "w").write("from money import Money\n\n\n" + src[src.index("def order_total"):])
        edit(d, "report.py", "from app import Money, order_total", "from app import order_total\nfrom money import Money")
    elif tid == "traceback":
        edit(d, "main.py", "        for row in csv.reader(fh):\n", "        reader = csv.reader(fh)\n        next(reader, None)\n        for row in reader:\n            if not row:\n                continue\n")
    elif tid == "feature_tests":
        edit(d, "todo.py", '''    elif cmd == "list":''', '''    elif cmd == "done":
        items = load()
        for i in items:
            if str(i["id"]) == argv[1]:
                i["done"] = True
                save(items)
                return 0
        print(f"no item {argv[1]}", file=sys.stderr)
        return 1
    elif cmd == "list":''')
        open(os.path.join(d, "test_todo.py"), "w").write(TODO_TEST)
    elif tid == "js_fix":
        edit(d, "src/slug.js", '.replace(/[^a-z0-9]/g, "-");', '.replace(/[^a-z0-9]+/g, "-")\n    .replace(/^-+|-+$/g, "");')
    elif tid == "git_flow":
        docker(d, "git commit -q -m 'Add greet function' && git checkout -q -b feature/farewell && "
                  "printf '\\n\\ndef farewell(name):\\n    return f\"Goodbye, {name}!\"\\n' >> greet.py && "
                  "git commit -q -am 'Add farewell function'")
    elif tid == "codebase_nav":
        edit(d, "shop/http/client.py", "DEFAULT_TIMEOUT = 30", "DEFAULT_TIMEOUT = 45")
    elif tid == "write_tests":
        open(os.path.join(d, "test_netutil.py"), "w").write(PORT_TEST)
    elif tid == "big_file":
        edit(d, "pipeline.py", "(hi - lo + 1)", "(hi - lo)")
    elif tid == "long_session":
        edit(d, "geometry.py", "return w + h", "return w * h")
        edit(d, "geometry.py", "(len(values) + 1)", "len(values)")
        edit(d, "textops.py", "for p in name.split()).lower()", "for p in name.split()).upper()")
        edit(d, "textops.py", "t = s.replace(' ', '')", "t = s.replace(' ', '').lower()")
        edit(d, "dates.py", "return year % 4 == 0", "return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)")
    else:
        raise KeyError(tid)


def check(t, d):
    ccbench.write_files(d, t.get("hidden", {}))
    mounts = []
    if t.get("hidden_outside"):
        hp = d + ".hidden_test.py"
        open(hp, "w").write(t["hidden_outside"])
        mounts.append((hp, "/tmp/hidden_test_git.py"))
    r = subprocess.run(ccbench.docker_cmd(d, mounts) + ["sh", "-c", f"cd /work && {t['check']}"],
                       capture_output=True, text=True)
    return r.returncode == 0, (r.stdout + r.stderr)[-300:]


def prepare(t, d):
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    ccbench.write_files(d, t["files"])
    for step in t.get("setup", []):
        subprocess.run(ccbench.docker_cmd(d) + ["sh", "-c", step], check=True, capture_output=True, cwd=d)


def main():
    root = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/ccbench-runs/selfcheck")
    ok_all = True
    for t in tasks_pro.TASKS:
        d = os.path.join(root, t["id"], "seed")
        prepare(t, d)
        seed_ok, _ = check(t, d)
        d2 = os.path.join(root, t["id"], "ref")
        prepare(t, d2)
        ref(t["id"], d2)
        ref_ok, msg = check(t, d2)
        good = (not seed_ok) and ref_ok
        ok_all &= good
        print(f"{t['id']:14s} seed={'pass' if seed_ok else 'fail'} ref={'pass' if ref_ok else 'fail'} {'OK' if good else 'BAD'}"
              + ("" if ref_ok else "  " + msg.strip().splitlines()[-1]))
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
