"""The panel's core: it drives the Engine environment through subprocess, and never imports it.

That last part is not a style choice. The kernel's Python is often newer than Folivox supports, and Folivox lives
in the Engine interpreter — importing it in a cell is exactly how the notebook broke before.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from folivox_ming import widgets

SRC = Path(__file__).resolve().parent.parent / "src" / "folivox_ming" / "widgets.py"


def test_books_are_found_recursively_and_only_book_formats(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "restored.fb2").write_bytes(b"")
    (tmp_path / "cover.jpg").write_bytes(b"")

    found = widgets.books(tmp_path)

    assert any(p.endswith("restored.fb2") for p in found), "a restored session's Book must be offered"
    assert not any(p.endswith(".jpg") for p in found)


def test_the_newest_book_comes_first(tmp_path):
    old = tmp_path / "old.epub"
    new = tmp_path / "new.epub"
    old.write_bytes(b"")
    new.write_bytes(b"")
    import os
    os.utime(old, (1, 1))

    assert widgets.books(tmp_path)[0].endswith("new.epub")


@pytest.mark.parametrize(("picked", "spec"), [
    ([], ""),
    ([0], "1"),
    ([0, 1, 2], "1-3"),
    ([0, 1, 2, 4], "1-3,5"),
    ([4, 0, 1], "1-2,5"),
    ([2, 0], "1,3"),
])
def test_chapters_become_one_range_spec(picked, spec):
    """Folivox renders a range in one job; one job per Chapter would re-plan the Book each time."""
    assert widgets.closed_range(picked) == spec


def test_the_command_is_a_render_the_cli_would_accept(tmp_path):
    from folivox_ming import cli

    argv = widgets.render_argv("/venv/bin/python", "book.epub", tmp_path / "book.m4b", "en-kalynda",
                               depth=2, chapters=[0, 1], mp3=True, speed=1.1, qa=False,
                               qa_level="high", title="T", author="A")
    render_args = argv[3:]          # drop python -m folivox_ming

    parsed = cli.build_parser().parse_args(render_args)

    assert parsed.command == "render"
    assert parsed.chapters == "1-2"
    assert parsed.mp3 is True and parsed.qa is False
    assert parsed.qa_level == "high"
    assert parsed.speed == 1.1
    assert parsed.title == "T" and parsed.author == "A"


def test_preview_is_a_render_of_a_few_characters(tmp_path):
    argv = widgets.render_argv("python", "b.epub", tmp_path / "x.m4b", "v", 2, [], False, 1.0, True,
                               "standard", preview=600)

    assert argv[-2:] == ["--preview", "600"]


def test_a_failing_subprocess_reads_as_none(monkeypatch):
    def fails(*a, **k):
        return subprocess.CompletedProcess(a, 1, "", "boom")

    monkeypatch.setattr(widgets.subprocess, "run", fails)
    assert widgets.ask("python", "inspect", "x.epub") is None


def test_a_successful_subprocess_reads_the_json(monkeypatch):
    def ok(*a, **k):
        return subprocess.CompletedProcess(a, 0, json.dumps({"title": "T"}) + "\n", "")

    monkeypatch.setattr(widgets.subprocess, "run", ok)
    assert widgets.ask("python", "inspect", "x.epub") == {"title": "T"}


def test_the_panel_core_imports_neither_folivox_nor_the_package_itself():
    """The kernel runs this code; it must not need anything installed in that interpreter."""
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module.split(".")[0])

    assert "folivox" not in modules, "importing Folivox in the kernel is what broke the notebook"
    assert "folivox_ming" not in modules
    assert "ipywidgets" not in modules, "the widgets are drawn by the cell, not by this module"


def test_the_inspect_command_reports_chapters_as_json(tmp_path, capsys):
    """The panel cannot read a Book without Folivox, so the Engine environment answers instead."""
    from folivox_ming import cli

    book = tmp_path / "b.txt"
    book.write_text("Chapter One\n\nSome text.\n\nChapter Two\n\nMore text.\n", encoding="utf-8")

    assert cli.main(["inspect", str(book)]) == 0
    data = json.loads(capsys.readouterr().out)

    assert data["title"]
    assert [c["index"] for c in data["chapters"]] == list(range(len(data["chapters"])))
    assert all(c["title"] for c in data["chapters"])


def test_the_voices_command_reports_the_catalog_as_json(capsys):
    from folivox_ming import cli

    assert cli.main(["voices"]) == 0
    data = json.loads(capsys.readouterr().out)

    assert data and all({"id", "name", "lang"} <= set(v) for v in data)


def test_a_job_reads_its_output_as_it_arrives(tmp_path):
    job = widgets.Job([sys.executable, "-c", "print('one'); print('two')"])
    job.start()
    job.proc.wait(timeout=30)

    lines = []
    while not job.lines.empty():
        lines.append(job.lines.get())
    assert lines == ["one", "two"]
    assert job.printed == ["one", "two"]
    assert job.ok
