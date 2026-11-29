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
    "REF": "what `install.sh` deploys: the package under its pre-rename"
           " name",
}


def kind(pin: str) -> str:
    if "git+" in pin:
        return "git commit"
    if "==" in pin:
        return "PyPI release"
    return ""


def read_pins(text: str) -> dict:
    pins = {}
    for var in [*PINS, "REF"]:
        match = re.search(rf'^{var}="([^"]+)"', text, re.MULTILINE)
        if not match:
            raise ValueError(f"{INSTALLER}: no {var}= pin found")
        pins[var] = match.group(1)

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


def render_table(pins: dict) -> str:
    rows = [(PINS[var], pins[var], NOTES[var]) for var in PINS]
    rows.append(("digitaltwin", f"git+…digital.twins@{pins['REF'][:8]}",
                 NOTES["REF"]))

    lines = ["| Component | Pin | Note |", "|---|---|---|"]
    for name, pin, note in rows:
        note = "; ".join(n for n in (kind(pin), note) if n)
        lines.append(f"| {name} | `{pin}` | {note} |")

    return "\n".join(lines) + "\n"


def on_page_markdown(markdown, page, **kwargs):
    if MARKER not in markdown and TABLE_MARKER not in markdown:
        return markdown

    pins = read_pins(INSTALLER.read_text())

    return (markdown.replace(MARKER, render(pins))
                    .replace(TABLE_MARKER, render_table(pins)))
