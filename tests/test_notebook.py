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


def test_the_studio_starts_on_both_platforms_but_only_colab_relaxes_the_host_guard():
    """The studio is reachable everywhere now (ADR 0004); only Colab's cross-site proxy needs the workaround.

    On Kaggle the server must stay loopback-bound with Folivox's Host guard on, because the tunnel rewrites
    `Host` rather than the guard being switched off.
    """
    serving = [src for src in _code_cells() if "folivox_ming.serve" in src]

    assert serving, "the notebook no longer starts the studio"
    cell = serving[0]
    assert "IS_COLAB" in cell, "the Colab-only flags must be conditional, not unconditional"
    assert '"--notebook-proxy"' in cell, "Colab's cross-site iframe needs the adapter"
    assert '"--host"' in cell and '"0.0.0.0"' in cell, (
        "the Colab branch must ask for 0.0.0.0 explicitly; serve.py now defaults to loopback")


def test_the_tunnel_is_on_demand_and_safe():
    """ADR 0004 allows a tunnel, under constraints that this pins.

    It is its own cell (never part of the top-to-bottom run), it forwards to loopback, and it offers
    Cloudflare's email gate. It must NOT rewrite `Host`: the studio's CSRF guard compares the browser's Origin
    with Host, and a rewrite makes every upload after the page load a cross-site request.
    """
    text = NB.read_text(encoding="utf-8").lower()

    assert "cloudflared" in text, "the tunnel cell is how Kaggle reaches the studio"
    assert "127.0.0.1" in text, "the tunnel must forward to loopback, not to a public interface"
    assert "--allowed-mail" in text, "a published tunnel URL needs a visitor gate Cloudflare understands"
    assert "--http-host-header" not in text, (
        "rewriting Host makes Origin and Host disagree, and the studio refuses every upload as cross-site")


def test_the_book_control_is_an_upload_button():
    """A dropdown of files that happen to be on disk is not a way to start; an upload button is.

    The dropdown stays underneath, for a Book already there (a restored session, a re-render).
    """
    cell = next(src for src in _code_cells() if "Render an audiobook" in src)

    assert "FileUpload" in cell, "the Book must be uploadable from the panel"
    assert "save_upload" in cell, "the upload has to be written to disk and selected"
    assert "uploader" in cell
    assert "book = w.Dropdown" in cell, "the dropdown is the fallback for a Book already on disk"


def test_the_upload_uses_the_real_fileupload_shape():
    """In ipywidgets 8, `value` is a list of {name, size, content} and `accept` is a comma string.

    Both were wrong first time: `accept` as a tuple raises TraitError on construction, and `value.items()`
    does not exist. This pins the shape against the installed widget, not against memory.
    """
    pytest.importorskip("ipywidgets")
    import ipywidgets as widgets

    cell = next(src for src in _code_cells() if "Render an audiobook" in src)

    assert 'accept=",".join(BOOKS)' in cell, (
        "accept is an HTML accept string; a tuple raises TraitError")
    assert ".items()" not in cell, "value is a list, not a mapping"
    # The saved file must come from the upload's bytes and be reported with its size, whatever the quoting.
    assert "write_bytes" in cell, "the uploaded bytes have to reach disk"
    assert "1e6" in cell, "the upload reports its size"

    # And the widget really does behave that way: a tuple raises at construction, and value is a sequence.
    upload = widgets.FileUpload(accept=".epub,.txt")
    assert isinstance(upload.value, tuple), "the value is a sequence, which is why .items() was wrong"
    from traitlets import TraitError

    with pytest.raises(TraitError):
        widgets.FileUpload(accept=(".epub",))


def test_the_panel_is_offered_before_the_studio():
    """Section 4 is the panel: it needs no server, so nothing about it can expire. The studio is the
    alternative, for what the panel does not do."""
    cells = _code_cells()
    panel = next((i for i, src in enumerate(cells) if "Render an audiobook" in src), None)
    studio = next((i for i, src in enumerate(cells) if "folivox_ming.serve" in src), None)

    assert panel is not None, "the notebook no longer offers the in-notebook panel"
    assert studio is not None, "the studio path must stay: it is what has the span editor"
    assert panel < studio, "the panel comes first; the tunnel is the fallback path"


def test_the_panel_cell_imports_nothing_from_this_package():
    """The kernel's Python is not the Engine environment: `from folivox_ming.widgets import studio` failed with
    ModuleNotFoundError. The panel drives `python -m folivox_ming` instead, and imports only ipywidgets."""
    cell = next(src for src in _code_cells() if "Render an audiobook" in src)
    tree = ast.parse(_as_python(cell))

    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])

    assert "folivox_ming" not in imported, "the kernel cannot import this package"
    assert "folivox" not in imported, "the kernel cannot import Folivox either"
    assert "ipywidgets" in imported, "the panel is drawn with widgets"


def test_the_panel_asks_the_engine_interpreter():
    """Every question — Books, Chapters, voices, the render — goes through the venv, as the rest of the notebook
    does, because that is where Folivox is installed."""
    cell = next(src for src in _code_cells() if "Render an audiobook" in src)

    assert "PY" in cell, "the panel must use the Engine interpreter"
    assert '"folivox_ming"' in cell and "subprocess" in cell, "it calls the CLI as a subprocess"
    assert "token" not in cell.lower(), "the panel has no token: that is the point"
    assert "cloudflared" not in cell, "no tunnel"


def test_the_panel_offers_the_same_choices_as_the_cli():
    """A control that does not reach the command would be a lie, so the panel's flags are the CLI's."""
    cell = next(src for src in _code_cells() if "Render an audiobook" in src)

    for flag in ("--voice", "--depth", "--chapters", "--speed", "--qa-level", "--preview"):
        assert flag in cell, f"the panel cannot set {flag}"
    assert '"--mp3"' in cell and '"--no-qa"' in cell


def test_uploading_is_part_of_the_panel_not_a_separate_cell():
    """A separate upload cell made the reader do the wiring; the panel now owns it.

    `colab_files` still appears for *downloading* finished audio, which is a different job.
    """
    cells = _code_cells()

    assert any("FileUpload" in src for src in cells), "uploading lives in the panel"
    for src in cells:
        assert not ("colab_files" in src and ".upload()" in src), (
            "the panel's Upload button replaced the old Colab upload cell")


def test_the_upload_section_says_where_books_go():
    text = NB.read_text(encoding="utf-8")

    assert "books/" in text, "the section must say where an uploaded Book lands"
    assert "Rescan" in text or "dropdown" in text, "and that existing Books are still offered"


def test_the_panel_shows_a_progress_bar_fed_by_the_cli():
    """The panel parses the CLI's own "N/M Fragments" line, so the two cannot drift apart."""
    import io
    import re as _re

    from folivox_ming.cli import ConsoleEvents

    cell = next(src for src in _code_cells() if "Render an audiobook" in src)

    assert "IntProgress" in cell, "a long render must show movement"
    assert "Fragments" in cell, "the bar is driven by the Fragments line"

    # Produce the line the panel looks for, from the real events, and match it with the panel's pattern.
    stream = io.StringIO()
    events = ConsoleEvents(stream=stream, every=1)
    events.plan(total_chars=100, done_chars=0, total_chunks=4, pending_chunks=4)
    for _ in range(2):
        events.chunk_done(chunk=None, take=None, attempts=[])
    line = [ln for ln in stream.getvalue().splitlines() if "2/4" in ln][0]

    pattern = _re.compile(r"(\d+)/(\d+) Fragments")
    assert pattern.search(line), f"the panel's pattern does not match {line!r}"


def test_a_finished_render_is_handed_over_where_the_host_allows():
    """Colab can push a file into the browser's downloads; Kaggle cannot, so it says where the file is.

    Either way the audiobook is on disk first: delivery is a convenience, never the result.
    """
    cell = next(src for src in _code_cells() if "Render an audiobook" in src)

    assert "def deliver(" in cell, "one place decides how a finished render is handed over"
    assert "colab_files.download" in cell, "Colab can download automatically"
    assert "Output tab" in cell, "Kaggle's only way out is the Output tab; say so"
    assert "MB" in cell, "a size is what makes the file findable"


def test_delivery_is_not_conditional_on_a_download_succeeding():
    """`download` may be blocked; the file must still be reported, and a missing file reported as missing."""
    cell = next(src for src in _code_cells() if "Render an audiobook" in src)

    assert "not there" in cell, "a missing output must say so rather than silently do nothing"
    assert "exists()" in cell


def test_a_kgout_cell_exists_and_is_off_by_default():
    """Automatic Drive sync needs a one-time OAuth setup, so it must be opt-in and cost nothing if skipped.

    It must also not sync the Takes: `book.folivox/audio/` is hundreds of MB of intermediate audio.
    """
    cell = next(src for src in _code_cells() if "kgout" in src)

    assert 'KGOUT_FOLDER_ID = ""' in cell, "unset by default"
    assert "if KGOUT_FOLDER_ID and KGOUT_TOKEN" in cell, "skipped unless configured"
    assert "*.folivox/**" in cell, "the Takes must never be uploaded"
    assert ".start()" in cell, "the sync has to outlive the render, not a `with` block"


def test_a_headless_cell_lets_a_commit_run_finish_unattended():
    """An interactive session is ended when the browser goes quiet, so a panel render needs someone watching.

    `Save & Run All (Commit)` replays the notebook in a background container and saves /kaggle/working with the
    version, which is the only way to get the file without sitting there.
    """
    cell = next((src for src in _code_cells() if "HEADLESS_BOOK" in src), None)

    assert cell is not None, "no headless path: a Commit run would render nothing"
    assert 'HEADLESS_BOOK = ""' in cell, "inert unless configured: a Commit starts with no uploaded file"
    assert "job.start()" in cell and "wait()" in cell, "the render must block until it finishes"


def test_the_headless_cell_says_an_upload_does_not_survive():
    """A Book uploaded with the button lives in this container only; a Commit run starts a fresh one."""
    text = NB.read_text(encoding="utf-8")

    assert "does **not** survive" in text, "the notebook must not imply an uploaded Book carries over"


def test_one_cell_starts_the_tunnel_and_the_studio():
    """They belong together: a tunnel without a studio, or a studio started with an expired URL, is a studio
    that looks healthy and cannot be reached. One cell starts both, tunnel first, in that order."""
    cells = _code_cells()
    both = [i for i, src in enumerate(cells) if "cloudflared" in src and "folivox_ming.serve" in src]

    assert len(both) == 1, f"the tunnel and the studio must start in one cell, found {both}"
    cell = cells[both[0]]
    assert cell.index("def open_tunnel") < cell.index("def start_studio"), "tunnel first: the studio needs its URL"
    assert "stop_all()" in cell, "re-running must replace both processes, not leak the old ones"


def test_the_studio_is_told_the_tunnels_address():
    """The fix for the cross-site refusal: the studio accepts the public name, so Origin and Host agree."""
    cell = next(src for src in _code_cells() if "cloudflared" in src)

    assert "open_tunnel()" in cell, "the tunnel's URL must be captured"
    assert 'start_studio(url)' in cell, "the studio must be started with that URL"
    assert "--public-url" in cell, "the studio must be told the address the browser will use"


def test_a_re_run_replaces_rather_than_duplicates():
    """Running the cell again is how a dead URL is replaced, so it must not leave the old tunnel or studio."""
    cell = next(src for src in _code_cells() if "cloudflared" in src)

    assert cell.count("stop_all()") >= 2, "stop_all must be defined and called before starting again"


def test_the_tunnel_cell_says_the_url_expires():
    """A quick tunnel dies with the session; a reader who reuses an old URL gets 'site cannot be reached'.

    The markdown cell carries the warning, because that is what a reader sees before running anything.
    """
    text = NB.read_text(encoding="utf-8")

    assert "dies when the session idles" in text or "dies with the session" in text, (
        "the notebook must not read as though the tunnel URL is durable")


def test_the_studio_writes_to_a_file_not_an_undrained_pipe():
    """A render prints progress for hours; a pipe nobody drains fills, then blocks the server mid-render.

    The browser's "the server stopped responding mid-job" is a client-side guess at exactly that symptom. The
    studio's output goes to a file, which also makes the guess checkable after the fact.
    """
    cell = next(src for src in _code_cells() if "def start_studio" in src)
    studio_fn = cell[cell.index("def start_studio"):]
    studio_fn = studio_fn[:studio_fn.index("\n\n\n")] if "\n\n\n" in studio_fn else studio_fn

    assert "studio.log" in cell, "the studio's output must land in a file"
    assert "stdout=log" in studio_fn, "the studio must write to the log file handle"
    assert "stdout=subprocess.PIPE" not in studio_fn, "an undrained pipe deadlocks a long render"


def test_a_failed_tunnel_says_why():
    """QUIC is UDP. A host that drops UDP leaves cloudflared alive with no URL, which is silent; HTTP/2 is TCP.

    Both are tried, and the failure carries both attempts' output.
    """
    cell = next(src for src in _code_cells() if "cloudflared" in src)

    assert '"quic"' in cell and '"http2"' in cell, "both protocols must be tried"
    assert "--protocol" in cell, "cloudflared needs telling which protocol to use"


def test_the_tunnel_cell_owns_its_process():
    """A branch-local `tunnel = subprocess.Popen(...)` was unreachable from the stop cell and leaked on re-run.

    The handle is a module global (TUNNEL) so stop_all() can find it, and re-running reaps it first.
    """
    cells = _code_cells()
    cell = next(src for src in cells if "cloudflared" in src)
    stop = next(src for src in cells if "stop_all()" in src and "def stop_all" not in src)

    assert "global TUNNEL" in cell, "the tunnel must be a module-level handle, not a branch local"
    assert 'globals().get("TUNNEL")' in cell, "re-running must find the previous tunnel"
    stop_def = next(src for src in cells if "def stop_all" in src)
    assert 'globals().get("TUNNEL")' in stop_def, "the stop helper has to find the process it is stopping"
    assert stop, "a cell must call the stop helper"


def test_the_tunnel_is_never_part_of_the_render_path():
    """A render must work with no tunnel: no other cell mentions it."""
    cells = _code_cells()
    owners = [i for i, src in enumerate(cells) if "cloudflared" in src or "stop_all" in src]

    assert owners, "no cell creates or stops the tunnel"
    for index, src in enumerate(cells):
        if index in owners:
            continue
        assert "TUNNEL" not in src, (
            f"cell {index} uses the tunnel handle; the render path must not depend on it")


def test_the_tunnel_can_be_stopped():
    """A quick tunnel outlives the tab; the notebook must offer a way to close it."""
    sources = "\n".join(_code_cells())

    assert "tunnel.terminate()" in sources, "no cell stops the tunnel"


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
