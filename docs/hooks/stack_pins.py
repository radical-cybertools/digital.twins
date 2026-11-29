"""MkDocs hook: render the pre-release dependency pins from deploy/install.sh.

Until rhapsody, asyncflow and ROSE are released together with this
package, a working install needs the exact dependency versions and
commits `deploy/install.sh` pins.  A page carries the marker
`<!-- stack-pins -->` (install commands) or `<!-- stack-table -->` (a
component / pin / note table); this hook replaces it with those pins, so
the docs and the installer cannot disagree on the dependencies.  The pins
are the last tested set; `devel` can move ahead of them.  The package
itself comes from the `devel` branch: the installer's own `REF` pins a
deployment commit, not what a new user should start from.  Remove the
hook and the markers once the stack installs from PyPI.
"""

import re

from pathlib import Path

INSTALLER = Path(__file__).resolve().parents[2] / "deploy" / "install.sh"
MARKER = "<!-- stack-pins -->"
TABLE_MARKER = "<!-- stack-table -->"

# installer variable -> what the docs call it
PINS = {"PYTHON": "Python", "ASYNCFLOW": "radical.asyncflow",
        "RHAPSODY": "rhapsody", "ORBIT": "radical.orbit", "ROSE": "ROSE"}


# installer variable -> why it is pinned the way it is (the table's
# notes; whether a pin is a release or a commit is read off the pin)
NOTES = {
    "PYTHON": "same minor on every host; override with `DT_PYTHON`",
    "ASYNCFLOW": "",
    "RHAPSODY": "PyPI's `rhapsody-py` 0.4.0 lacks the ORBIT execution"
                " backend; `[telemetry]` is required",
    "ORBIT": "",
    "ROSE": "PyPI's `rose` is an unrelated package",
}

# the line that installs the package itself:
#   "$VENV/bin/pip" install --quiet "digitaltwin[service,learn] @ git+$REPO@$REF"
PACKAGE_LINE = re.compile(
    r'pip"? install [^\n]*"([A-Za-z0-9._-]+)(\[[^\]]*\]) @ git\+\$REPO@\$REF"')
CURRENT_NAME = "radical.doppelganger"


def kind(pin: str) -> str:
    if "git+" in pin:
        return "git commit"
    if "==" in pin:
        return "PyPI release"
    return ""


def read_var(text: str, var: str) -> str:
    match = re.search(rf'^{var}="([^"]+)"', text, re.MULTILINE)
    if not match:
        raise ValueError(f"{INSTALLER}: no {var}= pin found")
    return match.group(1)


def read_pins(text: str) -> dict:
    pins = {var: read_var(text, var) for var in PINS}

    # PYTHON="${DT_PYTHON:-python3.12}" -> python3.12
    pins["PYTHON"] = re.sub(r"^\$\{[A-Z_]+:-(.*)\}$", r"\1", pins["PYTHON"])

    return pins


def render(pins: dict) -> str:
    deps = " \\\n    ".join(f'"{pins[v]}"' for v in PINS if v != "PYTHON")

    return (
        f"```sh\n"
        f"{pins['PYTHON']} -m venv ve && . ve/bin/activate\n"
        f"pip install \\\n    {deps}\n"
        f'pip install "radical.doppelganger[service,learn] @ '
        f'git+https://github.com/radical-cybertools/digital.twins@devel"\n'
        f"```\n"
    )


def read_package(text: str) -> tuple:
    """(name, extras, repo, ref) of the package the installer deploys."""

    match = PACKAGE_LINE.search(text)
    if not match:
        raise ValueError(f"{INSTALLER}: no package install line found")

    return (match.group(1), match.group(2),
            read_var(text, "REPO"), read_var(text, "REF"))


def render_table(pins: dict, package: tuple) -> str:
    name, extras, repo, ref = package
    note = ("" if name == CURRENT_NAME
            else f"the package under its pre-rename name; the docs"
                 f" install {CURRENT_NAME} instead")

    rows = [(PINS[var], pins[var], NOTES[var]) for var in PINS]
    rows.append((name, f"{name}{extras} @ git+{repo}@{ref}", note))

    lines = ["| Component | Pin | Note |", "|---|---|---|"]
    for name, pin, note in rows:
        note = "; ".join(n for n in (kind(pin), note) if n)
        lines.append(f"| {name} | `{pin}` | {note} |")

    return "\n".join(lines) + "\n"


def on_page_markdown(markdown, page, **kwargs):
    if MARKER not in markdown and TABLE_MARKER not in markdown:
        return markdown

    text = INSTALLER.read_text()
    pins = read_pins(text)

    markdown = markdown.replace(MARKER, render(pins))
    if TABLE_MARKER in markdown:
        markdown = markdown.replace(TABLE_MARKER,
                                    render_table(pins, read_package(text)))

    return markdown
