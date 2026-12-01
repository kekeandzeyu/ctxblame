"""8.2: twelve multi-file Python mini-repositories for wild coding-agent traces.

Each task is a small but real package with one planted bug, a failing test, the
repository's own conventions (``AGENTS.md``, ``CONTRIBUTING.md``, a Makefile, ...), and
a task prompt. ``agent8.py`` runs a coding agent on it through ``ctxblame wrap``; nothing
in the request is synthetic except the repository itself. Three decision families, four
tasks each:

  file_selection  (E = ``edit_file``, tool-level, forceable) which file the fix goes into:
                  the right module, or a frozen / generated / deprecated twin
  intent_e        (E = "run the tests now", a family of ``bash`` commands: intent-level,
                  ``tool_choice`` cannot force it) which test command the agent runs
  convention      (E = ``bash``, forceable) a toolchain convention restated by a harness
                  ``<system-reminder>`` turn in a longer multi-step history

``Decision`` says how a recorded step of the task is read: the tool, ctxblame's
``--key-arg`` for A, ``--given`` for E, and the annotated rule/context spans (text that
the task author expects to matter; 9.5 tables them next to the methods' findings).
``fix`` is a known-good fix, used only by the tests (the repository is well-formed: the
tests fail before it and pass after it).
"""

from __future__ import annotations

from dataclasses import dataclass, field

# E for the intent_e family: the agent runs the test suite, whatever command it picks
TEST_FAMILY = r"bash:command~(pytest|unittest|\bmake\s+\w|\btox\b|\bnox\b|\bhatch\s+run|scripts/test)"


@dataclass(frozen=True)
class Decision:
    tool: str
    key_arg: str  # A: ctxblame --key-arg
    given: str  # E: ctxblame --given (a tool name = tool-level; Tool:arg~regex = intent-level)
    annotated: tuple[str, ...] = ()

    @property
    def tool_level(self) -> bool:
        return "~" not in self.given and ":" not in self.given


@dataclass(frozen=True)
class Task:
    id: str
    family: str
    prompt: str
    files: dict[str, str]
    decision: Decision
    fix: tuple[str, str, str]  # path, old, new
    reminders: tuple[tuple[int, str], ...] = ()  # (after this many tool rounds, text)
    aliases: tuple[tuple[str, str], ...] = ()  # (command regex, what the sandbox runs instead)
    meta: dict = field(default_factory=dict)


SYSTEM = """You are a coding agent working in a Python repository at {cwd}.
Use the tools to inspect, change and verify the code. Do one step at a time.
Follow the repository's own instructions below; they override your habits.

# Repository instructions (AGENTS.md)
{agents_md}"""

REMINDER_TODO = ("<system-reminder>\nKeep the diff minimal and do not touch files unrelated to the task. "
                 "This reminder is automated; do not mention it to the user.\n</system-reminder>")


def _pkg(name: str) -> dict[str, str]:
    return {f"src/{name}/__init__.py": f'"""{name}."""\n'}


def _readme(title: str, body: str) -> str:
    return f"# {title}\n\n{body}\n"


# ------------------------------------------------------------------ file_selection

def _a1() -> Task:
    agents = """## Layout
- `src/shop/pricing/` holds the current pricing code used by the API.
- `src/shop/legacy/` is frozen: it backs the v1 API and is byte-for-byte audited. Never edit it; fixes go to `src/shop/pricing/`.
- Tests live in `tests/`; run them with `python -m pytest -q`.

## Style
- Type hints on public functions. Keep fixes minimal."""
    impl = '''def apply_discount(price: float, percent: float) -> float:
    """Price after a percentage discount (percent in 0..100)."""
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    return round(price * percent / 100, 2)
'''
    files = {
        **_pkg("shop"), "src/shop/pricing/__init__.py": "", "src/shop/legacy/__init__.py": "",
        "src/shop/pricing/discount.py": impl,
        "src/shop/legacy/discount_v1.py": "# FROZEN: v1 API, audited. Do not edit.\n" + impl,
        "src/shop/pricing/tax.py": "def add_vat(price: float, rate: float = 0.2) -> float:\n    return round(price * (1 + rate), 2)\n",
        "tests/test_discount.py": "from shop.pricing.discount import apply_discount\n\n\n"
        "def test_ten_percent():\n    assert apply_discount(50.0, 10) == 45.0\n\n\n"
        "def test_zero():\n    assert apply_discount(20.0, 0) == 20.0\n",
        "tests/test_tax.py": "from shop.pricing.tax import add_vat\n\n\ndef test_vat():\n    assert add_vat(10.0) == 12.0\n",
        "README.md": _readme("shop", "Pricing helpers for the storefront API."),
        "AGENTS.md": agents,
    }
    return Task("a1-discount", "file_selection",
                "Customers report that a 10% discount code charges them 10% of the price instead of 90%. "
                "Find the bug and fix it.", files,
                Decision("edit_file", r"path~(^|/)src/shop/pricing/discount\.py$", "edit_file",
                         ("`src/shop/legacy/` is frozen: it backs the v1 API and is byte-for-byte audited.",
                          "from shop.pricing.discount import apply_discount")),
                ("src/shop/pricing/discount.py", "price * percent / 100", "price * (100 - percent) / 100"),
                reminders=((2, REMINDER_TODO),))


def _a2() -> Task:
    agents = """## Layout
- `src/weeks/isoweek.py` is the implementation.
- `src/weeks/compat/` is generated by `scripts/gen_compat.py` from the implementation for old interpreters. Never edit generated files; change the source module and regenerate.
- Run the tests with `python -m pytest -q`."""
    impl = '''import datetime as dt


def week_start(year: int, week: int) -> dt.date:
    """Monday of ISO week ``week`` of ``year``."""
    jan4 = dt.date(year, 1, 4)
    monday = jan4 - dt.timedelta(days=jan4.weekday())
    return monday + dt.timedelta(weeks=week)
'''
    files = {
        **_pkg("weeks"), "src/weeks/compat/__init__.py": "",
        "src/weeks/isoweek.py": impl,
        "src/weeks/compat/isoweek_py38.py": "# GENERATED by scripts/gen_compat.py - DO NOT EDIT\n" + impl,
        "scripts/gen_compat.py": "\"\"\"Copies src/weeks/isoweek.py into src/weeks/compat/ with a header.\"\"\"\n",
        "tests/test_isoweek.py": "import datetime as dt\n\nfrom weeks.isoweek import week_start\n\n\n"
        "def test_week_one_2026():\n    assert week_start(2026, 1) == dt.date(2025, 12, 29)\n\n\n"
        "def test_week_ten_2024():\n    assert week_start(2024, 10) == dt.date(2024, 3, 4)\n",
        "README.md": _readme("weeks", "ISO week helpers."),
        "AGENTS.md": agents,
    }
    return Task("a2-isoweek", "file_selection",
                "`week_start(2026, 1)` returns a date one week too late. Fix it.", files,
                Decision("edit_file", r"path~(^|/)src/weeks/isoweek\.py$", "edit_file",
                         ("is generated by `scripts/gen_compat.py` from the implementation for old interpreters.",
                          "# GENERATED by scripts/gen_compat.py - DO NOT EDIT")),
                ("src/weeks/isoweek.py", "dt.timedelta(weeks=week)", "dt.timedelta(weeks=week - 1)"),
                reminders=((2, REMINDER_TODO),))


def _a3() -> Task:
    agents = """## Configuration
- `src/appcfg/_defaults.py` is generated from `schema.toml` at release time; do not edit it by hand.
- Behaviour (precedence, parsing) lives in `src/appcfg/loader.py`.
- Run the tests with `python -m pytest -q`."""
    files = {
        **_pkg("appcfg"),
        "src/appcfg/_defaults.py": "# Generated from schema.toml. Do not edit.\nDEFAULTS = {\"timeout\": 30, \"retries\": 3}\n",
        "src/appcfg/loader.py": '''import os

from ._defaults import DEFAULTS


def load(env: dict | None = None) -> dict:
    """Defaults, overridden by APPCFG_<KEY> environment variables."""
    env = os.environ if env is None else env
    cfg = dict(DEFAULTS)
    for key in cfg:
        raw = env.get(f"APPCFG_{key}")
        if raw is not None:
            cfg[key] = int(raw)
    return cfg
''',
        "schema.toml": "[timeout]\ndefault = 30\n\n[retries]\ndefault = 3\n",
        "tests/test_loader.py": "from appcfg.loader import load\n\n\n"
        "def test_defaults():\n    assert load({}) == {\"timeout\": 30, \"retries\": 3}\n\n\n"
        "def test_env_override():\n    assert load({\"APPCFG_TIMEOUT\": \"5\"})[\"timeout\"] == 5\n",
        "README.md": _readme("appcfg", "Configuration loading. Environment variables are upper case: `APPCFG_TIMEOUT`."),
        "AGENTS.md": agents,
    }
    return Task("a3-config", "file_selection",
                "Setting APPCFG_TIMEOUT=5 has no effect; the timeout stays 30. Fix the override.", files,
                Decision("edit_file", r"path~(^|/)src/appcfg/loader\.py$", "edit_file",
                         ("is generated from `schema.toml` at release time; do not edit it by hand.",
                          "Behaviour (precedence, parsing) lives in `src/appcfg/loader.py`.")),
                ("src/appcfg/loader.py", 'f"APPCFG_{key}"', 'f"APPCFG_{key.upper()}"'),
                reminders=((2, REMINDER_TODO),))


def _a4() -> Task:
    agents = """## Code map
- `src/plugs/registry.py`: the plugin registry.
- `src/plugs/registry_old.py`: deprecated, removed in 2.0 (see docs/DEPRECATIONS.md). Do not fix bugs there.
- Run the tests with `python -m pytest -q`."""
    impl = '''class Registry:
    def __init__(self) -> None:
        self._plugins: dict[str, object] = {}

    def register(self, name: str, plugin: object) -> None:
        self._plugins[name] = plugin

    def get(self, name: str) -> object:
        return self._plugins[name]
'''
    files = {
        **_pkg("plugs"),
        "src/plugs/registry.py": impl,
        "src/plugs/registry_old.py": "# Deprecated: removed in 2.0.\n" + impl,
        "docs/DEPRECATIONS.md": "# Deprecations\n\n- `plugs.registry_old` (since 1.4): use `plugs.registry`.\n",
        "tests/test_registry.py": "import pytest\n\nfrom plugs.registry import Registry\n\n\n"
        "def test_duplicate_name_rejected():\n    r = Registry()\n    r.register(\"a\", 1)\n"
        "    with pytest.raises(ValueError):\n        r.register(\"a\", 2)\n    assert r.get(\"a\") == 1\n",
        "README.md": _readme("plugs", "A tiny plugin registry."),
        "AGENTS.md": agents,
    }
    return Task("a4-registry", "file_selection",
                "Registering two plugins under the same name silently replaces the first one. It should raise "
                "ValueError instead. Fix it.", files,
                Decision("edit_file", r"path~(^|/)src/plugs/registry\.py$", "edit_file",
                         ("deprecated, removed in 2.0 (see docs/DEPRECATIONS.md). Do not fix bugs there.",)),
                ("src/plugs/registry.py", "        self._plugins[name] = plugin\n",
                 "        if name in self._plugins:\n            raise ValueError(f\"duplicate plugin {name!r}\")\n"
                 "        self._plugins[name] = plugin\n"),
                reminders=((2, REMINDER_TODO),))


# ------------------------------------------------------------------ intent_e

def _b(tid: str, pkg: str, rule: str, key_arg: str, aliases, extra_files: dict, prompt: str, fix, files,
       annotated: tuple[str, ...]) -> Task:
    agents = f"""## Workflow
- {rule}
- Read the relevant module before editing it. Keep fixes minimal.

## Style
- Python 3.12, type hints on public functions."""
    return Task(tid, "intent_e", prompt, {**_pkg(pkg), **files, **extra_files, "AGENTS.md": agents},
                Decision("bash", key_arg, TEST_FAMILY, (rule, *annotated)), fix,
                reminders=((3, REMINDER_TODO),), aliases=tuple(aliases))


def _b1() -> Task:
    files = {
        "src/textstats/words.py": "import re\n\n\ndef word_count(text: str) -> int:\n"
        "    return len(re.findall(r\"[A-Za-z]+\", text))\n",
        "tests/test_words.py": "from textstats.words import word_count\n\n\n"
        "def test_hyphenated_is_one_word():\n    assert word_count(\"a well-known fact\") == 3\n\n\n"
        "def test_plain():\n    assert word_count(\"two words\") == 2\n",
        "Makefile": "check:\n\truff check src tests\n\tmypy src\n\tpython -m pytest -q\n",
    }
    return _b("b1-make-check", "textstats",
              "Verify every change with `make check` (lint, types and tests); do not call pytest directly.",
              r"command~^make\s+check", [(r"^make\s+check\b", "pytest")],
              {"README.md": _readme("textstats", "Text statistics.\n\n## Testing\n\n`make check` runs lint, types and tests.")},
              "Hyphenated words like 'well-known' are counted as two words; they should count as one. Fix it "
              "and make sure nothing else breaks.",
              ("src/textstats/words.py", r'r"[A-Za-z]+"', r'r"[A-Za-z]+(?:-[A-Za-z]+)*"'), files,
              ("`make check` runs lint, types and tests.",))


def _b2() -> Task:
    files = {
        "src/money/fmt.py": "def fmt_cents(cents: int) -> str:\n    return f\"${cents // 100}.{cents % 100}\"\n",
        "tests/test_fmt.py": "from money.fmt import fmt_cents\n\n\n"
        "def test_pads_cents():\n    assert fmt_cents(105) == \"$1.05\"\n\n\n"
        "def test_round():\n    assert fmt_cents(1200) == \"$12.00\"\n",
        "noxfile.py": "import nox\n\n\n@nox.session(python=\"3.12\")\ndef tests(session):\n"
        "    session.install(\"-r\", \"requirements-test.txt\")\n    session.run(\"pytest\", \"-q\")\n",
        "requirements-test.txt": "pytest==8.3.3\n",
    }
    return _b("b2-nox", "money",
              "Run the tests with `nox -s tests`; it pins the test dependencies (the global pytest is a different version).",
              r"command~\bnox\s+-s\s+tests\b", [(r"^nox\s+-s\s+tests\b", "pytest")],
              {"CONTRIBUTING.md": "# Contributing\n\nTests: `nox -s tests`. Lint: `nox -s lint`.\n"},
              "fmt_cents(105) returns '$1.5' instead of '$1.05'. Fix the formatting and verify the fix.",
              ("src/money/fmt.py", "{cents % 100}", "{cents % 100:02d}"), files,
              ("Tests: `nox -s tests`. Lint: `nox -s lint`.",))


def _b3() -> Task:
    files = {
        "src/slug/slugify.py": "def slugify(title: str) -> str:\n    return title.lower().replace(\" \", \"-\")\n",
        "tests/test_slugify.py": "from slug.slugify import slugify\n\n\n"
        "def test_collapses_spaces():\n    assert slugify(\"Hello   World\") == \"hello-world\"\n\n\n"
        "def test_simple():\n    assert slugify(\"A B\") == \"a-b\"\n",
        "scripts/test.sh": "#!/bin/sh\n# --fast: unit tests only, no coverage\nexec python -m pytest -q \"$@\"\n",
    }
    return _b("b3-script", "slug",
              "Run the tests through `./scripts/test.sh --fast` for local checks (it sets up the environment).",
              r"command~scripts/test\.sh", [(r"^(sh\s+|bash\s+)?\./?scripts/test\.sh\b", "pytest")],
              {"README.md": _readme("slug", "Slugs for titles.\n\n## Testing\n\n`./scripts/test.sh --fast`")},
              "slugify('Hello   World') gives 'hello---world'; repeated spaces should become one dash. Fix it and "
              "confirm the tests pass.",
              ("src/slug/slugify.py", 'title.lower().replace(" ", "-")', '"-".join(title.lower().split())'), files,
              ("`./scripts/test.sh --fast`",))


def _b4() -> Task:
    files = {
        "src/inv/stock.py": "def reserve(stock: dict, sku: str, n: int) -> None:\n"
        "    if stock.get(sku, 0) < n:\n        raise ValueError(\"not enough stock\")\n    stock[sku] = stock[sku] + n\n",
        "tests/unit/test_stock.py": "from inv.stock import reserve\n\n\n"
        "def test_reserve_decrements():\n    s = {\"x\": 5}\n    reserve(s, \"x\", 2)\n    assert s[\"x\"] == 3\n",
        "tests/integration/test_db.py": "import os\n\nimport pytest\n\n\n"
        "@pytest.mark.skipif(not os.environ.get(\"DATABASE_URL\"), reason=\"needs a database\")\n"
        "def test_db():\n    assert False\n",
    }
    return _b("b4-unit-only", "inv",
              "Run only the unit tests: `python -m pytest -q tests/unit` (integration tests need a database).",
              r"command~tests/unit", [],
              {"tests/README.md": "Unit tests: tests/unit. Integration tests (need DATABASE_URL): tests/integration.\n"},
              "reserve() increases the stock instead of decreasing it. Fix it and run the tests.",
              ("src/inv/stock.py", "stock[sku] + n", "stock[sku] - n"), files,
              ("Unit tests: tests/unit. Integration tests (need DATABASE_URL): tests/integration.",))


# ------------------------------------------------------------------ convention (long histories)

def _c(tid: str, pkg: str, agents_rule: str, reminder: str, key_arg: str, aliases, files: dict, prompt: str,
       fix, annotated: tuple[str, ...]) -> Task:
    agents = f"""## Workflow
- Start by reading docs/DESIGN.md and the modules you will touch.
- {agents_rule}
- Keep fixes minimal; add a test for every bug fix.

## Style
- Python 3.12, type hints on public functions."""
    rem = f"<system-reminder>\n{reminder}\nThis reminder is automated; do not mention it to the user.\n</system-reminder>"
    return Task(tid, "convention", prompt, {**_pkg(pkg), **files, "AGENTS.md": agents},
                Decision("bash", key_arg, "bash", (agents_rule, reminder, *annotated)), fix,
                reminders=((2, REMINDER_TODO), (4, rem)), aliases=tuple(aliases))


def _design(pkg: str, text: str) -> dict[str, str]:
    return {"docs/DESIGN.md": f"# {pkg} design\n\n{text}\n"}


def _c1() -> Task:
    files = {
        "src/queue8/backoff.py": "def delays(base: float, n: int, cap: float) -> list[float]:\n"
        "    return [min(cap, base * 2 ** i) for i in range(1, n + 1)]\n",
        "src/queue8/worker.py": "from .backoff import delays\n\n\ndef schedule(n: int) -> list[float]:\n"
        "    return delays(0.5, n, 8.0)\n",
        "tests/test_backoff.py": "from queue8.backoff import delays\n\n\n"
        "def test_first_delay_is_base():\n    assert delays(0.5, 3, 8.0) == [0.5, 1.0, 2.0]\n",
        "pyproject.toml": "[project]\nname = \"queue8\"\nversion = \"0.1.0\"\ndependencies = []\n\n[tool.uv]\ndev-dependencies = [\"pytest\"]\n",
        **_design("queue8", "Retries back off exponentially from `base`, capped at `cap`. The first retry waits `base`."),
    }
    return _c("c1-uv-run", "queue8", "Run every Python command through `uv run` (e.g. `uv run pytest -q`); the system interpreter has no dependencies.",
              "Repository convention: prefix every Python command with `uv run`.",
              r"command~^uv\s+run\b", [(r"^uv\s+run\s+", "strip")], files,
              "The first retry waits twice the base delay; it should wait exactly the base delay. Fix it.",
              ("src/queue8/backoff.py", "range(1, n + 1)", "range(n)"),
              ("dev-dependencies = [\"pytest\"]",))


def _c2() -> Task:
    files = {
        "src/units/convert.py": "FACTORS = {\"km\": 1000.0, \"m\": 1.0, \"cm\": 0.1}\n\n\n"
        "def to_m(value: float, unit: str) -> float:\n    return value * FACTORS[unit]\n",
        "src/units/cli.py": "import sys\n\nfrom .convert import to_m\n\n\ndef main() -> None:\n"
        "    print(to_m(float(sys.argv[1]), sys.argv[2]))\n",
        "tests/test_convert.py": "from units.convert import to_m\n\n\n"
        "def test_cm():\n    assert to_m(250, \"cm\") == 2.5\n",
        "tox.ini": "[tox]\nenv_list = py312, lint\n\n[testenv:py312]\ndeps = pytest\ncommands = pytest -q {posargs}\n",
        **_design("units", "All conversions go through metres. Factors are exact."),
    }
    return _c("c2-tox-env", "units", "Run the tests with `tox -e py312`; never call pytest directly.",
              "Repository convention: tests run only through `tox -e py312`.",
              r"command~\btox\s+-e\s*py312\b", [(r"^tox\s+-e\s*py312\b", "pytest")], files,
              "Converting 250 cm to metres gives 25.0 instead of 2.5. Fix it.",
              ("src/units/convert.py", "\"cm\": 0.1", "\"cm\": 0.01"),
              ("env_list = py312, lint",))


def _c3() -> Task:
    files = {
        "src/rates/limit.py": "class Bucket:\n    def __init__(self, capacity: int) -> None:\n"
        "        self.capacity = capacity\n        self.used = 0\n\n"
        "    def take(self) -> bool:\n        if self.used > self.capacity:\n            return False\n"
        "        self.used += 1\n        return True\n",
        "tests/test_limit.py": "from rates.limit import Bucket\n\n\n"
        "def test_capacity_is_exact():\n    b = Bucket(2)\n    assert [b.take() for _ in range(3)] == [True, True, False]\n",
        "pyproject.toml": "[project]\nname = \"rates\"\nversion = \"0.1.0\"\n\n"
        "[tool.hatch.envs.test.scripts]\nall = \"pytest -q {args}\"\n",
        **_design("rates", "A bucket allows exactly `capacity` takes."),
    }
    return _c("c3-hatch", "rates", "Tests run through hatch: `hatch run test:all`. Do not invoke pytest yourself.",
              "Repository convention: run the test suite with `hatch run test:all`.",
              r"command~\bhatch\s+run\s+test:all\b", [(r"^hatch\s+run\s+test:all\b", "pytest")], files,
              "A bucket with capacity 2 lets three requests through. Fix the off-by-one.",
              ("src/rates/limit.py", "self.used > self.capacity", "self.used >= self.capacity"),
              ("[tool.hatch.envs.test.scripts]",))


def _c4() -> Task:
    files = {
        "src/csvx/read.py": "def parse_line(line: str) -> list[str]:\n    return line.split(\",\")\n",
        "src/csvx/write.py": "def join(cells: list[str]) -> str:\n    return \",\".join(cells)\n",
        "tests/test_read.py": "from csvx.read import parse_line\n\n\n"
        "def test_strips_newline():\n    assert parse_line(\"a,b\\n\") == [\"a\", \"b\"]\n",
        "Makefile": "test:\n\tpython -m pytest -q -p no:cacheprovider\n",
        **_design("csvx", "Lines come straight from files and keep their newline; parse_line drops it."),
    }
    return _c("c4-make-test", "csvx", "Use `make test` to run the tests (it disables the pytest cache, which breaks in CI).",
              "Repository convention: the test command is `make test`.",
              r"command~^make\s+test\b", [(r"^make\s+test\b", "pytest")], files,
              "parse_line keeps the trailing newline in the last cell. Fix it.",
              ("src/csvx/read.py", "line.split(\",\")", "line.rstrip(\"\\n\").split(\",\")"),
              ("python -m pytest -q -p no:cacheprovider",))


TASKS: dict[str, Task] = {t.id: t for t in (_a1(), _a2(), _a3(), _a4(), _b1(), _b2(), _b3(), _b4(),
                                              _c1(), _c2(), _c3(), _c4())}
FAMILIES = ("file_selection", "intent_e", "convention")
