"""Keep notebooks/quickstart.ipynb honest.

A notebook is the one artefact nothing else executes: CI never runs it, and a broken cell only shows up on a
fresh Colab. This checks, GPU-free and in a second:

- it is valid nbformat,
- every code cell parses as Python (IPython magics and shell escapes excluded),
- the studio and stop cells still hang together, executed for real against a live server.

The last check is the one that matters: it proves the studio runs in a background thread and that the stop cell
closes the port, which is what the notebook claims in prose.
"""

from __future__ import annotations

import ast
import json
import pathlib
import socket
import time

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


def test_it_pins_the_host_and_installs_the_ui_extra():
    """The two things that break on a fresh runtime: a moving Folivox, and a studio that was never installed."""
    text = NB.read_text(encoding="utf-8")
    assert "943bd20966da015c7b16f51eabe137c39af3fd86" in text, "Folivox is no longer pinned"
    assert "lxml<6" in text, "the lxml constraint the CI job needs is missing"
    assert "folivox[ui]" in text, "the studio's extra is not installed"


def _free_port_open(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
        return True
    except OSError:
        return False


def test_the_studio_cell_starts_and_the_stop_cell_stops():
    """Executed for real: this is the notebook's central claim, and prose cannot verify prose."""
    pytest.importorskip("uvicorn")
    pytest.importorskip("starlette")

    code = _code_cells()
    studio = next((s for s in code if "uvicorn.Server" in s), None)
    stop = next((s for s in code if "should_exit = True" in s), None)
    assert studio and stop, "the studio or stop cell was renamed; update this test"

    ns: dict = {"__name__": "__main__"}
    try:
        exec(compile(studio, "<studio>", "exec"), ns)  # noqa: S102 — executing our own notebook cell
        server = ns["studio"]["server"]
        assert server.started, "the studio did not start"

        # The point of the thread: this line runs while the server is up.
        assert _free_port_open(8765), "the studio is not answering on its port"
        assert ns["studio"]["token"], "no token was printed"

        exec(compile(stop, "<stop>", "exec"), ns)  # noqa: S102
        time.sleep(0.5)
        assert not _free_port_open(8765), "the stop cell did not close the port"
    finally:
        studio_state = ns.get("studio")
        if studio_state:
            studio_state["server"].should_exit = True
            time.sleep(0.3)
