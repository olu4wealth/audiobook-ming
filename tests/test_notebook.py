"""Keep notebooks/quickstart.ipynb honest.

A notebook is the one artefact nothing else executes: CI never runs it, and a broken cell only shows up on a
fresh Colab. This checks, GPU-free and in a few seconds:

- valid nbformat, and every code cell parses as Python,
- the things that actually broke on Colab once: the Folivox pin, the lxml constraint, the `[ui]` extra,
  and the 3.11 venv that exists because Colab's kernel is 3.13,
- that no cell imports Folivox **into the kernel** — the kernel cannot, so that is an import-time failure.

The last one is the regression this file exists for: the first version did `from folivox.ui import ui_token`
at cell level and died with `requires a different Python: 3.13.16 not in '<3.13,>=3.10'`.
"""

from __future__ import annotations

import ast
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
NB = ROOT / "notebooks" / "quickstart.ipynb"

pytestmark = pytest.mark.skipif(not NB.is_file(), reason="no notebook")


def _cells() -> list[dict]:
    return json.loads(NB.read_text(encoding="utf-8"))["cells"]


def _code_cells() -> list[str]:
    return ["".join(c["source"]) for c in _cells() if c["cell_type"] == "code"]


def _as_python(src: str) -> str:
    """Magics and `!cmd` are not Python; blank them, keeping indentation so `if:` bodies stay valid."""
    out = []
    for line in src.splitlines():
        stripped = line.lstrip()
        if stripped[:1] in ("%", "!", "?"):
            indent = line[: len(line) - len(stripped)]
            out.append(indent + "pass")
        else:
            out.append(line)
    return "\n".join(out)


def test_it_is_valid_nbformat():
    data = json.loads(NB.read_text(encoding="utf-8"))
    assert data["nbformat"] == 4
    assert data["cells"], "the notebook is empty"


def test_every_code_cell_parses():
    broken = []
    for i, src in enumerate(_code_cells()):
        try:
            ast.parse(_as_python(src))
        except SyntaxError as e:
            broken.append(f"cell {i}: {e.msg} at line {e.lineno}")
    assert not broken, "a cell does not parse: " + "; ".join(broken)


def test_the_install_pins_and_extras_survive():
    text = NB.read_text(encoding="utf-8")
    assert "943bd20966da015c7b16f51eabe137c39af3fd86" in text, "Folivox is no longer pinned"
    assert "lxml<6" in text, "the lxml constraint the CI job needs is missing"
    assert "folivox[ui]" in text, "the studio's extra is not installed"


def test_it_builds_its_own_python_311():
    """Colab's kernel is 3.13; Folivox declares <3.13. Everything Folivox must run through a 3.11 venv."""
    text = NB.read_text(encoding="utf-8")
    assert "--python 3.11" in text, "the notebook no longer builds a 3.11 interpreter"
    assert "PY = VENV" in text or '{PY}' in text, "commands no longer go through the venv interpreter"


def test_pip_is_seeded_into_the_uv_venv():
    """`uv venv` makes a venv with no pip, and every later cell runs `python -m pip`.

    Without this line the notebook fails on Colab with `No module named pip` three times over, which is exactly
    what it did. Seeded the way Folivox's own installer seeds it.
    """
    text = NB.read_text(encoding="utf-8")
    assert "pip install --python {PY}" in text, (
        "the notebook no longer seeds pip into the uv venv; `python -m pip` will fail with No module named pip")


@pytest.mark.parametrize("index", range(20))
def test_no_cell_imports_folivox_into_the_kernel(index):
    """The exact failure that broke cell 2 on Colab: a Folivox import that the kernel's Python cannot satisfy.

    Every Folivox use must go through the venv interpreter as a subprocess. A cell may *mention* folivox in a
    command string, but it must not import it.
    """
    cells = _code_cells()
    if index >= len(cells):
        pytest.skip("past the last cell")
    tree = ast.parse(_as_python(cells[index]))

    offenders = []
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module]
        if any(n == "folivox" or n.startswith("folivox.") for n in names):
            offenders.append(names)

    assert not offenders, (
        f"cell {index} imports {offenders} into the kernel. Colab's kernel is 3.13 and Folivox needs <3.13, so "
        f"use the venv: subprocess [str(PY), '-m', 'folivox_ming...'].")
