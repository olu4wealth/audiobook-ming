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


def test_it_installs_the_revision_it_declares():
    """Opening the notebook from a branch should install *that* branch, not whatever `main` means today."""
    sources = "\n".join(_code_cells())

    assert 'REPO_REF = "main"' in sources, "the notebook no longer declares the revision it installs"
    assert "@{REPO_REF}" in sources, "the install must be built from REPO_REF"
    assert "github.com/olu4wealth/audiobook-ming" in sources, "the repository URL changed or vanished"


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


def test_kaggle_never_starts_a_studio_nobody_can_reach():
    """Kaggle has no port proxy or documented tunnel; a server there just burns the session."""
    serving = [src for src in _code_cells() if "folivox_ming.serve" in src]

    assert serving, "the Colab path should still start the studio"
    for cell in serving:
        tree = ast.parse(_as_python(cell))
        starts = [
            node for stmt in tree.body for node in ast.walk(stmt)
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "Popen"
        ]
        guarded = [
            node for stmt in tree.body
            if isinstance(stmt, ast.If) and isinstance(stmt.test, ast.Name) and stmt.test.id == "IS_COLAB"
            for node in ast.walk(stmt)
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "Popen"
        ]
        assert starts, "no studio process start found"
        assert len(guarded) == len(starts), "the studio may only be started under `if IS_COLAB`"


def test_there_is_no_tunnel_cell():
    """The cloudflared tunnel was Kaggle-only, third-party and undocumented; it also fights the 20-minute idle cap."""
    text = NB.read_text(encoding="utf-8").lower()

    assert "cloudflared" not in text, "the tunnel cell was removed; Kaggle renders to its Output instead"


def test_a_previous_session_can_be_resumed():
    """A 12 h cap can be shorter than a book; the Takes on disk are what a new session resumes from."""
    sources = "\n".join(_code_cells())

    assert 'PREVIOUS_OUTPUT = Path("/kaggle/input/folivox-ming-quickstart-t4")' in sources, (
        "the Kaggle restore cell must name where a previous version's Output is attached")
    assert "copytree" in sources, "the restore must copy Takes onto the writable disk"
    assert '--work-dir "{WORK}"' in sources, "the render must use the same work folder persistence restores"


def test_colab_persists_out_and_work_but_not_the_engine_environment():
    sources = "\n".join(_code_cells())
    drive_cell = next(src for src in _code_cells() if "drive.mount" in src)

    assert 'Path("/content/drive/MyDrive/audiobooks")' in sources, "the Drive copy is missing"
    assert '(("out", OUT), ("work", WORK))' in drive_cell, (
        "only out/ and the work folder go to Drive; the 3 GB Engine environment stays ephemeral")
    assert "venv" not in drive_cell.lower(), "the Engine environment must not be copied to Drive"


def test_colab_uses_the_supported_iframe_and_the_proxy_adapter():
    """The window helper is deprecated (its URL 404s); the iframe is cross-site, so the adapter must be on."""
    sources = "\n".join(_code_cells())

    assert "serve_kernel_port_as_window" not in sources, "the deprecated window helper 404s"
    assert "serve_kernel_port_as_iframe" in sources, "the studio must open in the supported iframe"
    assert '"--notebook-proxy"' in sources, "the iframe is cross-site; the cookie/header adapter must be on"


def test_the_studio_is_told_to_use_ming():
    """Folivox's studio lists engines from a hard-coded table, so FOLIVOX_TTS is what actually selects Ming."""
    cell = next(src for src in _code_cells() if "folivox_ming.serve" in src)

    assert 'FOLIVOX_TTS="ming"' in cell, (
        "the studio renders with Folivox's configured engine; without this it is not Ming")


def test_no_cell_imports_folivox_into_the_kernel():
    """The exact failure that broke cell 2 on Colab: a Folivox import that the kernel's Python cannot satisfy.

    Every Folivox use must go through the venv interpreter as a subprocess. A cell may *mention* folivox in a
    command string, but it must not import it.
    """
    offenders = []
    for index, src in enumerate(_code_cells()):
        tree = ast.parse(_as_python(src))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            found = [n for n in names if n == "folivox" or n.startswith("folivox.")]
            if found:
                offenders.append(f"cell {index}: {found}")

    assert not offenders, (
        "cells import Folivox into the kernel. Colab's kernel is 3.13 and Folivox needs <3.13, so use the venv: "
        "subprocess [str(PY), '-m', 'folivox_ming...']. Offenders: " + "; ".join(offenders))
