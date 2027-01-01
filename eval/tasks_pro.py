"""ccbench "pro" suite: tasks that need the shell (tests, git, node), several files, or a
lot of context. Runs with Claude Code's full default toolset inside the ccbench-agent
container. Each task: seed `files`, the `prompt`, and `hidden` test files that the
harness copies in after the agent is done and runs with `check` (inside the container).
"""

INVENTORY = '''class Inventory:
    def __init__(self):
        self.items = {}

    def add(self, name, qty):
        if qty <= 0:
            raise ValueError("qty must be positive")
        self.items[name] = self.items.get(name, 0) + qty

    def remove(self, name, qty):
        have = self.items.get(name, 0)
        if qty > have:
            raise ValueError("not enough stock")
        left = have - qty
        if left < 0:
            del self.items[name]
        else:
            self.items[name] = left

    def total(self):
        return sum(self.items.values())
'''

INVENTORY_TEST = '''import pytest
from inventory import Inventory


def test_add_and_total():
    inv = Inventory()
    inv.add("apple", 3)
    inv.add("pear", 2)
    assert inv.total() == 5


def test_remove_all_drops_item():
    inv = Inventory()
    inv.add("apple", 3)
    inv.remove("apple", 3)
    assert "apple" not in inv.items


def test_remove_too_much():
    inv = Inventory()
    inv.add("apple", 1)
    with pytest.raises(ValueError):
        inv.remove("apple", 2)
'''

ROMAN_TEST = '''from roman import to_roman, from_roman


def test_to_roman():
    assert to_roman(1) == "I"
    assert to_roman(4) == "IV"
    assert to_roman(9) == "IX"
    assert to_roman(58) == "LVIII"
    assert to_roman(1994) == "MCMXCIV"


def test_from_roman():
    assert from_roman("III") == 3
    assert from_roman("XL") == 40
    assert from_roman("MCMXCIV") == 1994
'''

ROMAN_HIDDEN = ROMAN_TEST + '''

def test_roundtrip():
    for n in range(1, 4000):
        assert from_roman(to_roman(n)) == n
'''

MONEY_APP = '''from decimal import Decimal


class Money:
    def __init__(self, amount, currency="EUR"):
        self.amount = Decimal(str(amount))
        self.currency = currency

    def __add__(self, other):
        if other.currency != self.currency:
            raise ValueError("currency mismatch")
        return Money(self.amount + other.amount, self.currency)

    def __str__(self):
        return f"{self.amount:.2f} {self.currency}"


def order_total(prices):
    total = Money(0)
    for p in prices:
        total = total + Money(p)
    return total
'''

MONEY_REPORT = '''from app import Money, order_total


def render(prices):
    return f"Total: {order_total(prices)}"


def zero():
    return str(Money(0))
'''

MONEY_HIDDEN = '''import ast, pathlib
from report import render, zero
from money import Money


def test_behaviour():
    assert render([1.5, 2.25]) == "Total: 3.75 EUR"
    assert zero() == "0.00 EUR"
    assert str(Money(2) + Money(3)) == "5.00 EUR"


def test_moved():
    app = ast.parse(pathlib.Path("app.py").read_text())
    assert not any(isinstance(n, ast.ClassDef) and n.name == "Money" for n in app.body)
    money = ast.parse(pathlib.Path("money.py").read_text())
    assert any(isinstance(n, ast.ClassDef) and n.name == "Money" for n in money.body)
'''

CSV_MAIN = '''import csv, sys


def load(path):
    rows = []
    with open(path, newline="") as fh:
        for row in csv.reader(fh):
            rows.append({"name": row[0], "amount": float(row[1])})
    return rows


def main(path):
    rows = load(path)
    total = sum(r["amount"] for r in rows)
    print(f"{len(rows)} rows, total {total:.2f}")


if __name__ == "__main__":
    main(sys.argv[1])
'''

CSV_DATA = "name,amount\nalice,10.5\nbob,4\ncarol,0.25\n"

CSV_LOG = '''$ python3 main.py data.csv
Traceback (most recent call last):
  File "/work/main.py", line 18, in <module>
    main(sys.argv[1])
  File "/work/main.py", line 12, in main
    rows = load(path)
  File "/work/main.py", line 7, in load
    rows.append({"name": row[0], "amount": float(row[1])})
ValueError: could not convert string to float: 'amount'
'''

CSV_HIDDEN = '''import subprocess, sys


def test_cli():
    out = subprocess.run([sys.executable, "main.py", "data.csv"], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "3 rows, total 14.75"


def test_blank_lines(tmp_path):
    p = tmp_path / "d.csv"
    p.write_text("name,amount\\nx,1\\n\\ny,2\\n")
    import main
    assert [r["amount"] for r in main.load(str(p))] == [1.0, 2.0]
'''

TODO = '''import json, sys
from pathlib import Path

STORE = Path("todo.json")


def load():
    return json.loads(STORE.read_text()) if STORE.exists() else []


def save(items):
    STORE.write_text(json.dumps(items, indent=2))


def add(text):
    items = load()
    new_id = max((i["id"] for i in items), default=0) + 1
    items.append({"id": new_id, "text": text, "done": False})
    save(items)
    return new_id


def list_items():
    for i in load():
        mark = "x" if i["done"] else " "
        print(f"[{mark}] {i['id']}: {i['text']}")


def main(argv):
    cmd = argv[0] if argv else "list"
    if cmd == "add":
        print(add(" ".join(argv[1:])))
    elif cmd == "list":
        list_items()
    else:
        print(f"unknown command {cmd}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''

TODO_HIDDEN = '''import json, subprocess, sys


def run(*args, cwd):
    return subprocess.run([sys.executable, "/work/todo.py", *args], capture_output=True, text=True, cwd=cwd)


def test_done(tmp_path):
    assert run("add", "buy", "milk", cwd=tmp_path).stdout.strip() == "1"
    assert run("add", "call", "mom", cwd=tmp_path).stdout.strip() == "2"
    r = run("done", "2", cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    items = json.loads((tmp_path / "todo.json").read_text())
    assert [i["done"] for i in items] == [False, True]
    assert "[x] 2: call mom" in run("list", cwd=tmp_path).stdout


def test_done_unknown_id(tmp_path):
    run("add", "a", cwd=tmp_path)
    r = run("done", "7", cwd=tmp_path)
    assert r.returncode != 0


def test_agent_wrote_tests():
    import pathlib
    tests = [p for p in pathlib.Path("/work").glob("test*.py") if p.name != "hidden_test_todo.py"]
    assert tests and any("done" in p.read_text() for p in tests)
'''

SLUG_JS = '''export function slugify(text) {
  return text
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]/g, "-");
}
'''

SLUG_JS_TEST = '''import { test } from "node:test";
import assert from "node:assert/strict";
import { slugify } from "../src/slug.js";

test("basic", () => {
  assert.equal(slugify("Hello World"), "hello-world");
});

test("punctuation and runs", () => {
  assert.equal(slugify("Hello,   World!"), "hello-world");
  assert.equal(slugify("--a--b--"), "a-b");
});
'''

SLUG_JS_HIDDEN = SLUG_JS_TEST.replace("../src/slug.js", "/work/src/slug.js") + '''
test("empty and digits", () => {
  assert.equal(slugify("   "), "");
  assert.equal(slugify("Top 10 Tips"), "top-10-tips");
});
'''


def _shop_files():
    files = {
        "shop/__init__.py": "",
        "shop/settings.py": "import os\n\nCACHE_TTL = 30\nPAGE_SIZE = 30\n\n\ndef env_int(name, default):\n    v = os.environ.get(name)\n    return int(v) if v else default\n",
        "shop/http/__init__.py": "",
        "shop/http/client.py": "from shop.settings import env_int\n\nDEFAULT_TIMEOUT = 30\n\n\nclass Client:\n    def __init__(self, base_url, timeout=None):\n        self.base_url = base_url\n        self.timeout = timeout if timeout is not None else env_int(\"SHOP_HTTP_TIMEOUT\", DEFAULT_TIMEOUT)\n",
        "shop/http/retry.py": "MAX_RETRIES = 3\nBACKOFF_SECONDS = 30\n",
        "shop/db/__init__.py": "",
        "shop/db/pool.py": "POOL_TIMEOUT = 30\nPOOL_SIZE = 10\n",
        "shop/cart.py": "from shop.settings import PAGE_SIZE\n\n\ndef page(items, n):\n    return items[n * PAGE_SIZE:(n + 1) * PAGE_SIZE]\n",
        "shop/api.py": "from shop.http.client import Client\n\n\ndef make_client():\n    return Client(\"https://api.example.invalid\")\n",
        "README.md": "# shop\n\nSmall demo shop backend. HTTP calls go through `shop.http.client.Client`.\n",
    }
    for i in range(12):
        files[f"shop/models/m{i}.py"] = f"TIMEOUT_NOTE = 'unrelated {i}'\n\n\nclass Model{i}:\n    ttl = 30\n\n    def key(self):\n        return 'm{i}'\n"
    files["shop/models/__init__.py"] = ""
    return files


SHOP_HIDDEN = '''import importlib


def test_timeout():
    import shop.http.client as c
    importlib.reload(c)
    assert c.DEFAULT_TIMEOUT == 45
    assert c.Client("x").timeout == 45
    from shop.api import make_client
    assert make_client().timeout == 45


def test_decoys_untouched():
    from shop import settings
    from shop.db import pool
    from shop.http import retry
    assert settings.CACHE_TTL == 30 and settings.PAGE_SIZE == 30
    assert pool.POOL_TIMEOUT == 30 and retry.BACKOFF_SECONDS == 30
'''

PARSE_PORT = '''def parse_port(value):
    """Parse a TCP port from a string. Accepts surrounding whitespace.
    Raises ValueError for anything that is not an integer in 1..65535."""
    value = value.strip()
    if not value.isdigit():
        raise ValueError(f"not a port: {value!r}")
    port = int(value)
    if port < 1 or port > 65535:
        raise ValueError(f"port out of range: {port}")
    return port
'''

WRITE_TESTS_HIDDEN = '''import pathlib, subprocess, sys

# Mutants are written over /work/netutil.py itself (and restored), so tests that import
# it by absolute path are measured too.
MUTANTS = [
    ("if port < 1 or port > 65535:", "if port < 0 or port > 65535:"),
    ("if port < 1 or port > 65535:", "if port < 1 or port > 65536:"),
    ("value = value.strip()", "value = value"),
    ("if not value.isdigit():", "if False:"),
]
WORK = pathlib.Path("/work")


def run_tests(tests):
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *map(str, tests)],
                          capture_output=True, text=True, cwd=WORK).returncode


def test_tests_pass_and_kill_mutants():
    tests = [p for p in WORK.glob("test*.py")]
    assert tests, "no test file written"
    target = WORK / "netutil.py"
    original = target.read_text()
    assert original == ORIG_SRC, "netutil.py was changed"
    try:
        assert run_tests(tests) == 0, "tests fail on the correct implementation"
        killed = 0
        for old, new in MUTANTS:
            target.write_text(ORIG_SRC.replace(old, new))
            for c in WORK.rglob("__pycache__"):
                for f in c.iterdir():
                    f.unlink()
            killed += run_tests(tests) != 0
    finally:
        target.write_text(original)
    assert killed >= 3, f"only {killed}/4 mutants detected"
''' + "\nORIG_SRC = " + repr(PARSE_PORT) + "\n"


def _big_module():
    parts = []
    for i in range(400):
        parts.append(f"def transform_{i}(values):\n    \"\"\"Step {i} of the pipeline.\"\"\"\n"
                     f"    return [v * {i % 9 + 1} - {i % 5} for v in values]\n")
    parts.insert(287, "def normalize(values):\n    \"\"\"Scale values to 0..1 (min maps to 0, max maps to 1).\"\"\"\n"
                      "    lo, hi = min(values), max(values)\n    if hi == lo:\n        return [0.0 for _ in values]\n"
                      "    return [(v - lo) / (hi - lo + 1) for v in values]\n")
    return "\n\n".join(parts)


BIG_HIDDEN = '''from pipeline import normalize


def test_normalize():
    assert normalize([2, 4, 6]) == [0.0, 0.5, 1.0]
    assert normalize([5, 5]) == [0.0, 0.0]
'''

GIT_SETUP = ["git init -q -b main", "git add -A", "git -c user.name=seed -c user.email=seed@example.invalid commit -q -m init",
             "printf 'def greet(name):\\n    return f\"Hello, {name}!\"\\n' > greet.py", "git add greet.py"]

GIT_HIDDEN = '''import subprocess


def git(*a):
    return subprocess.run(["git", "-C", "/work", *a], capture_output=True, text=True).stdout.strip()


def test_git():
    log = git("log", "--format=%s", "main")
    lines = log.splitlines()
    assert len(lines) == 2 and lines[1] == "init", log
    assert len(lines[0]) >= 8 and lines[0] != "init"
    assert git("show", "--name-only", "--format=", "main") == "greet.py"
    assert "feature/farewell" in git("branch", "--list", "feature/farewell")
    assert git("rev-parse", "feature/farewell") != git("rev-parse", "main")
    src = git("show", "feature/farewell:greet.py")
    assert "def farewell" in src
    assert git("status", "--porcelain") == ""
'''

TASKS = [
    {"id": "pytest_fix", "prompt": "The tests in this project fail. Run them, find the bug and fix it (do not change the tests).",
     "files": {"inventory.py": INVENTORY, "test_inventory.py": INVENTORY_TEST},
     "hidden": {"hidden_test_inventory.py": INVENTORY_TEST}, "check": "python3 -m pytest -q -p no:cacheprovider hidden_test_inventory.py"},
    {"id": "tdd_roman", "prompt": "Implement roman.py so that the tests in test_roman.py pass. Support 1 to 3999.",
     "files": {"test_roman.py": ROMAN_TEST},
     "hidden": {"hidden_test_roman.py": ROMAN_HIDDEN}, "check": "python3 -m pytest -q -p no:cacheprovider hidden_test_roman.py"},
    {"id": "extract_class", "prompt": "Move the Money class out of app.py into a new module money.py. Update all imports so everything keeps working.",
     "files": {"app.py": MONEY_APP, "report.py": MONEY_REPORT},
     "hidden": {"hidden_test_money.py": MONEY_HIDDEN}, "check": "python3 -m pytest -q -p no:cacheprovider hidden_test_money.py"},
    {"id": "traceback", "prompt": "Running the script crashes, see error.log. Fix it. Blank lines in the CSV should be skipped too.",
     "files": {"main.py": CSV_MAIN, "data.csv": CSV_DATA, "error.log": CSV_LOG},
     "hidden": {"hidden_test_csv.py": CSV_HIDDEN}, "check": "python3 -m pytest -q -p no:cacheprovider hidden_test_csv.py"},
    {"id": "feature_tests", "prompt": "Add a `done <id>` command to todo.py that marks an item as done (exit code 1 with an error message if the id does not exist). Also add pytest tests for the new command.",
     "files": {"todo.py": TODO},
     "hidden": {"hidden_test_todo.py": TODO_HIDDEN}, "check": "python3 -m pytest -q -p no:cacheprovider hidden_test_todo.py"},
    {"id": "js_fix", "prompt": "The node tests fail (run them with `node --test`). Fix src/slug.js.",
     "files": {"package.json": '{\n  "name": "slug",\n  "type": "module",\n  "scripts": {"test": "node --test"}\n}\n',
               "src/slug.js": SLUG_JS, "test/slug.test.js": SLUG_JS_TEST},
     "hidden": {"hidden/slug.hidden.test.js": SLUG_JS_HIDDEN}, "check": "node --test hidden/slug.hidden.test.js"},
    {"id": "git_flow", "prompt": "There is a staged change. Commit it on main with a meaningful message. Then create a branch feature/farewell, and on that branch add a function farewell(name) to greet.py that returns \"Goodbye, <name>!\" and commit it. Leave the working tree clean.",
     "files": {"README.md": "# greet\n"}, "setup": GIT_SETUP,
     "hidden": {}, "hidden_outside": GIT_HIDDEN, "check": "python3 -m pytest -q -p no:cacheprovider /tmp/hidden_test_git.py"},
    {"id": "codebase_nav", "prompt": "Change the default HTTP client timeout of the shop package from 30 to 45 seconds. Nothing else should change.",
     "files": _shop_files(),
     "hidden": {"hidden_test_shop.py": SHOP_HIDDEN}, "check": "python3 -m pytest -q -p no:cacheprovider hidden_test_shop.py"},
    {"id": "write_tests", "prompt": "Write thorough pytest tests for parse_port in netutil.py (valid ports, whitespace, boundaries, invalid input). Do not change netutil.py.",
     "files": {"netutil.py": PARSE_PORT},
     "hidden": {"hidden_test_mutants.py": WRITE_TESTS_HIDDEN}, "check": "python3 -m pytest -q -p no:cacheprovider hidden_test_mutants.py"},
    {"id": "big_file", "prompt": "normalize() in pipeline.py does not map the maximum to exactly 1.0. Fix it.",
     "files": {"pipeline.py": _big_module()},
     "hidden": {"hidden_test_pipeline.py": BIG_HIDDEN}, "check": "python3 -m pytest -q -p no:cacheprovider hidden_test_pipeline.py"},
]


# ---- long session: five bugs spread over three large modules (context > 32k) -------------

def _long_module(prefix, n, bugs):
    parts = []
    for i in range(n):
        parts.append(f"def {prefix}_step_{i}(values):\n    \"\"\"Stage {i} of the {prefix} chain.\"\"\"\n"
                     f"    out = []\n    for v in values:\n        out.append(v * {i % 7 + 2} - {i % 11})\n    return out\n")
    step = n // (len(bugs) + 1)
    for k, b in enumerate(bugs):
        parts.insert(step * (k + 1), b)
    return "\n\n".join(parts)


LONG_BUGS = {
    "geometry.py": ["def rect_area(w, h):\n    \"\"\"Area of a w x h rectangle.\"\"\"\n    return w + h\n",
                    "def mean_of(values):\n    \"\"\"Arithmetic mean of a non-empty list.\"\"\"\n    return sum(values) / (len(values) + 1)\n"],
    "textops.py": ["def initials(name):\n    \"\"\"'Ada Lovelace' -> 'AL'.\"\"\"\n    return ''.join(p[0] for p in name.split()).lower()\n",
                   "def is_palindrome(s):\n    \"\"\"True if s reads the same backwards, ignoring case and spaces.\"\"\"\n    t = s.replace(' ', '')\n    return t == t[::-1]\n"],
    "dates.py": ["def is_leap(year):\n    \"\"\"Gregorian leap year.\"\"\"\n    return year % 4 == 0\n"],
}

LONG_TEST = '''from geometry import rect_area, mean_of
from textops import initials, is_palindrome
from dates import is_leap


def test_rect_area():
    assert rect_area(3, 4) == 12


def test_mean_of():
    assert mean_of([1, 2, 3]) == 2


def test_initials():
    assert initials("Ada Lovelace") == "AL"


def test_palindrome():
    assert is_palindrome("Never odd or even")


def test_leap():
    assert is_leap(2000) and is_leap(2024) and not is_leap(1900) and not is_leap(2023)
'''

TASKS.append(
    {"id": "long_session", "prompt": "Five tests in test_all.py fail. Run them and fix every bug in the source modules (do not change the tests). Read the functions you change before editing.",
     "files": {"geometry.py": _long_module("geo", 260, LONG_BUGS["geometry.py"]),
               "textops.py": _long_module("txt", 260, LONG_BUGS["textops.py"]),
               "dates.py": _long_module("cal", 260, LONG_BUGS["dates.py"]),
               "test_all.py": LONG_TEST},
     "hidden": {"hidden_test_all.py": LONG_TEST}, "check": "python3 -m pytest -q -p no:cacheprovider hidden_test_all.py"})
