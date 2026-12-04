"""The in-notebook panel: it must build, offer what the render needs, and not depend on a server.

It exists because the studio is an HTTP server, and on Kaggle a server has to be tunnelled out and dies with the
session. These tests build the real widgets, so a wiring mistake fails here instead of in a notebook.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytest.importorskip("ipywidgets", reason="the panel ships behind the `widgets` extra")

from folivox_ming import widgets  # noqa: E402

SRC = Path(__file__).resolve().parent.parent / "src" / "folivox_ming" / "widgets.py"


@pytest.fixture
def shown(monkeypatch):
    """Capture what ``display`` was given, without a notebook front end."""
    calls: list = []
    monkeypatch.setattr(widgets, "display", lambda *a, **k: calls.append(a))
    return calls


def test_the_panel_builds_and_lists_the_books_on_disk(tmp_path, shown):
    (tmp_path / "pride.epub").write_bytes(b"")
    (tmp_path / "notes.md").write_text("not a book", encoding="utf-8")

    widgets.studio(root=tmp_path)

    assert shown, "the panel was never displayed"


def test_books_are_found_recursively_and_unreadable_files_are_ignored(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "restored.fb2").write_bytes(b"")
    (tmp_path / "cover.jpg").write_bytes(b"")

    found = widgets._books(tmp_path)

    assert any(p.endswith("restored.fb2") for p in found), "a restored session's Book must be offered"
    assert not any(p.endswith(".jpg") for p in found), "only Book formats are listed"


def test_the_narrator_list_offers_an_id_per_label():
    options = widgets._voice_options()

    assert options, "the dropdown would be empty"
    labels, values = zip(*options, strict=True)
    assert all(isinstance(v, str) for v in values), "a voice id, never the entry object"


def test_a_chapter_picker_shows_titles_not_just_numbers(tmp_path):
    book = tmp_path / "b.txt"
    book.write_text("Chapter One\n\nSome text.\n\nChapter Two\n\nMore text.\n", encoding="utf-8")

    labels = widgets._chapter_labels(str(book), depth=1)

    assert labels and all(isinstance(index, int) for _, index in labels)
    assert any("Chapter" in label for label, _ in labels)


def test_a_broken_book_does_not_break_the_panel(tmp_path):
    bad = tmp_path / "broken.epub"
    bad.write_bytes(b"not an epub")

    labels = widgets._chapter_labels(str(bad), depth=2)

    assert labels and labels[0][1] == -1, "the picker must say why, not raise"
    assert "cannot read" in labels[0][0]


def test_progress_is_reported_through_a_queue_not_a_callback():
    """The render runs on a worker thread; a widget touched from there is a notebook bug, not a UI update."""
    events = widgets.WidgetEvents()

    events.stage("model", "loading")
    events.warning("careful")
    events.progress(3, 10)

    assert events.lines.get_nowait() == ("stage", "loading")
    assert events.lines.get_nowait() == ("warning", "careful")
    assert events.lines.get_nowait() == ("progress", "3/10 fragments")


def test_the_panel_never_starts_a_server():
    """No uvicorn, no port, no subprocess: that is the whole point of the panel (ADR 0004)."""
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }
    imported |= {node.module.split(".")[0] for node in ast.walk(tree)
                 if isinstance(node, ast.ImportFrom) and node.module}

    assert "uvicorn" not in imported
    assert "subprocess" not in imported
    assert "serve" not in imported
