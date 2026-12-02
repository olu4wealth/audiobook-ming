"""CLI seam: one command renders with Ming, then assembles at the requested reading speed."""

from __future__ import annotations

import subprocess

import pytest

from folivox_ming import cli


@pytest.fixture
def book_file(tmp_path):
    path = tmp_path / "book.txt"
    path.write_text("Chapter One\n\nA short book about nothing much.\n", encoding="utf-8")
    return path


@pytest.fixture
def stub_render(monkeypatch):
    """Replace synthesis: no GPU, no checkpoint, no model — but the work folder is real."""
    calls: list = []

    def fake(book, opts, events=None):
        calls.append((book.title, opts.tts, opts.speed))
        return opts.output

    monkeypatch.setattr(cli, "render", fake)
    return calls


def _run(argv: list[str]) -> int:
    return cli.main(argv)


def test_help_documents_the_flags_and_where_speed_applies(capsys):
    with pytest.raises(SystemExit):
        _run(["render", "--help"])
    text = capsys.readouterr().out
    for flag in ("--out", "--work-dir", "--speed", "--device", "--voice"):
        assert flag in text
    assert "assembly" in text.lower()


def test_renders_once_then_writes_a_chaptered_book(tmp_path, book_file, work_folder, stub_render):
    out = tmp_path / "book.m4b"

    code = _run(["render", str(book_file), "--out", str(out), "--work-dir", str(work_folder.dir)])

    assert code == 0
    assert len(stub_render) == 1
    assert stub_render[0][1] == "ming"
    assert stub_render[0][2] == 1.0  # speed never reaches the render, per ADR 0002
    marks = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_entries",
                            "chapter", str(out)], capture_output=True, text=True, encoding="utf-8")
    assert marks.returncode == 0
    assert marks.stdout.count('"id"') == len(work_folder.chapters)


def test_a_second_speed_reuses_the_takes(tmp_path, book_file, work_folder, stub_render):
    def mtimes():
        return {p.name: p.stat().st_mtime_ns for p in sorted(work_folder.takes_dir.glob("*.flac"))}

    before = mtimes()
    _run(["render", str(book_file), "--out", str(tmp_path / "a.m4b"), "--work-dir", str(work_folder.dir),
          "--speed", "1.15"])
    _run(["render", str(book_file), "--out", str(tmp_path / "b.m4b"), "--work-dir", str(work_folder.dir),
          "--speed", "0.9"])

    assert mtimes() == before
    assert (tmp_path / "a.chapters" / "speed-1.15").is_dir()
    assert (tmp_path / "b.chapters" / "speed-0.9").is_dir()


def _recording(tmp_path, name="mine.wav", seconds=3.5):
    import numpy as np
    import soundfile as sf

    path = tmp_path / name
    # Long enough to pass Folivox's own sample-length floor (3 s), which now governs a supplied recording.
    sf.write(str(path), np.zeros(int(44100 * seconds), dtype=np.float32), 44100, subtype="PCM_16")
    return path


def test_your_own_recording_is_accepted_with_a_transcript(tmp_path, book_file, work_folder):
    """Story 8: supply your own recording and transcript as the Narrator voice."""
    mine = _recording(tmp_path)

    code, seen = _opts_for(tmp_path, book_file, work_folder,
                           ["--voice", str(mine), "--voice-text", "These are the words I said."])

    assert code == 0
    assert seen["voice_wav"] == mine
    assert seen["voice_text"] == "These are the words I said."


def test_a_transcript_beside_the_recording_is_used(tmp_path, book_file, work_folder):
    mine = _recording(tmp_path)
    (tmp_path / "mine.txt").write_text("words from the sidecar\n", encoding="utf-8")

    code, seen = _opts_for(tmp_path, book_file, work_folder, ["--voice", str(mine)])

    assert code == 0
    assert seen["voice_text"] == "words from the sidecar"


def test_a_recording_without_a_transcript_is_refused(tmp_path, book_file, work_folder, capsys):
    """Guessing the transcript would silently clone the wrong voice; Ming needs the real words.

    The refusal comes from Folivox's own ``load_voice``, so it names the same remedies ``folivox render`` does
    rather than a second edition of the message.
    """
    mine = _recording(tmp_path)

    code, _ = _opts_for(tmp_path, book_file, work_folder, ["--voice", str(mine)])

    assert code != 0
    err = capsys.readouterr().err
    assert "transcript" in err.lower()
    assert "--voice-text" in err


def test_an_unknown_voice_name_names_the_catalog(tmp_path, book_file, work_folder, capsys):
    code, _ = _opts_for(tmp_path, book_file, work_folder, ["--voice", "no-such-voice"])

    assert code != 0
    assert "en-kalynda" in capsys.readouterr().err


def test_the_narrator_transcript_reaches_the_render(tmp_path, book_file, work_folder, stub_render):
    """Ming clones a voice from a sample *and its transcript*; without it Folivox refuses to start.

    The catalog carries the transcript, so the CLI must hand it on — the GPU run failed on exactly this.
    """
    opts_seen = {}
    original = cli.render

    def capture(book, opts, events=None):
        opts_seen.update(vars(opts))
        return original(book, opts, events)

    cli.render = capture  # type: ignore[assignment]
    try:
        code = _run(["render", str(book_file), "--out", str(tmp_path / "book.m4b"),
                     "--work-dir", str(work_folder.dir), "--voice", "en-kalynda"])
    finally:
        cli.render = original  # type: ignore[assignment]

    assert code == 0
    assert opts_seen["voice_text"], "the voice sample's transcript was not passed to the render"


def _opts_for(tmp_path, book_file, work_folder, argv_extra=()):
    """Run the CLI and return the RenderOptions it handed to render(), without rendering anything."""
    seen = {}

    def capture(book, opts, events=None):
        seen.update(vars(opts))
        return opts.output  # no synthesis: the work folder is already a finished render

    original = cli.render
    cli.render = capture  # type: ignore[assignment]
    try:
        code = cli.main(["render", str(book_file), "--out", str(tmp_path / "book.m4b"),
                         "--work-dir", str(work_folder.dir), "--voice", "en-kalynda", *argv_extra])
    finally:
        cli.render = original  # type: ignore[assignment]
    return code, seen


def test_markup_beside_the_book_is_picked_up(tmp_path, book_file, work_folder):
    """Folivox binds a Cast only when opts.markup is set; passing None reads a novel as one flat narrator.

    Folivox's own CLI discovers <book>.markup.json itself, so a plugin that forgets loses the Cast silently.
    """
    markup = book_file.with_name(book_file.stem + ".markup.json")
    markup.write_text("{}", encoding="utf-8")

    code, seen = _opts_for(tmp_path, book_file, work_folder)

    assert code == 0
    assert seen["markup"] == markup, "the markup beside the book was not passed to the render"


def test_no_markup_opts_out(tmp_path, book_file, work_folder):
    book_file.with_name(book_file.stem + ".markup.json").write_text("{}", encoding="utf-8")

    code, seen = _opts_for(tmp_path, book_file, work_folder, ["--no-markup"])

    assert code == 0
    assert seen["markup"] is None


def test_a_named_markup_that_does_not_exist_is_refused(tmp_path, book_file, work_folder, capsys):
    code, seen = _opts_for(tmp_path, book_file, work_folder, ["--markup", str(tmp_path / "missing.json")])

    assert code != 0
    assert "markup" in capsys.readouterr().err.lower()


def test_a_book_without_markup_still_renders(tmp_path, book_file, work_folder):
    code, seen = _opts_for(tmp_path, book_file, work_folder)

    assert code == 0
    assert seen["markup"] is None


def test_impossible_speed_fails_before_rendering(tmp_path, book_file, work_folder, stub_render, capsys):
    code = _run(["render", str(book_file), "--out", str(tmp_path / "book.m4b"),
                 "--work-dir", str(work_folder.dir), "--speed", "0"])

    assert code != 0
    assert stub_render == []
    assert "speed" in capsys.readouterr().err.lower()
