"""The environment-variable reference cannot drift from the code.

Every `DT_*` variable named as a string literal in `src/` -- an `ENV_*`
constant or an `os.environ` key -- must appear on
`docs/reference/env-vars.md`.  A name built by an f-string or a
concatenation is not seen: spell variable names out.
"""

import re

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
PAGE = ROOT / "docs" / "reference" / "env-vars.md"

# a whole string literal that is a DT_ name: what the code passes to
# os.environ, and nothing a docstring merely mentions
LITERAL = re.compile(r"""["'](DT_[A-Z0-9_]+)["']""")


def _variables_in_src() -> set[str]:
    names: set[str] = set()
    for path in SRC.rglob("*.py"):
        names.update(LITERAL.findall(path.read_text(encoding="utf-8")))
    return names


def test_the_scan_finds_the_known_variables():
    """Guard the guard: a broken scan would pass vacuously."""

    assert {"DT_STREAM_BACKEND", "DT_DEFAULT_ENGINE"} <= _variables_in_src()


def test_every_variable_is_documented():
    page = PAGE.read_text(encoding="utf-8")
    missing = sorted(v for v in _variables_in_src() if f"`{v}`" not in page)

    assert not missing, f"add to {PAGE.relative_to(ROOT)}: {', '.join(missing)}"
