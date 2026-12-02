"""Seam 2: Assembly's other half — the chaptered M4B, whose marks follow the stretched audio.

These go through ``assemble()``, the same interface the render uses: the marks must be right in the file the
operator actually gets, not only in a helper the tests call.
"""

from __future__ import annotations

import json
import subprocess

import pytest
import soundfile as sf
from folivox.audio.assemble import BookMeta

from folivox_ming.assemble import assemble, folder_for

META = BookMeta(title="Fixture Book", author="A. Writer", narrator="en-kalynda")


def _probe(path, entries: str = "chapter") -> dict:
    proc = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_entries", entries,
                           str(path)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_one_chapter_mark_per_chapter_in_order_with_titles(tmp_path, work_folder):
    out = tmp_path / "book.m4b"

    assemble(work_folder.dir, out, speed=1.0, meta=META)

    marks = _probe(out)["chapters"]
    assert [m["tags"]["title"] for m in marks] == work_folder.chapters
    assert out.stat().st_size > 0


def test_marks_follow_the_stretched_durations(tmp_path, work_folder):
    out = tmp_path / "book.m4b"

    assemble(work_folder.dir, out, speed=1.15, meta=META)

    marks = _probe(out)["chapters"]
    starts = [float(m["start_time"]) for m in marks]
    assert starts[0] == pytest.approx(0.0, abs=0.1)
    # The second mark sits at the first Chapter's post-stretch duration, not its original one.
    first = sf.info(str(folder_for(out, 1.15) / "001.flac")).duration
    assert starts[-1] == pytest.approx(first, abs=0.15)


def test_book_metadata_reaches_the_file(tmp_path, work_folder):
    out = tmp_path / "book.m4b"

    assemble(work_folder.dir, out, speed=1.0, meta=META)

    tags = _probe(out, "format_tags")["format"]["tags"]
    assert tags["title"].lower() == "fixture book"
    assert tags["artist"].lower() == "a. writer"


def test_cover_is_optional_and_attached_when_given(tmp_path, work_folder):
    plain = tmp_path / "plain.m4b"
    assemble(work_folder.dir, plain, speed=1.0, meta=META)
    assert not [s for s in _probe(plain, "stream")["streams"] if s["codec_type"] == "video"]

    cover = tmp_path / "cover.jpg"
    _write_cover(cover)
    with_art = tmp_path / "art.m4b"
    assemble(work_folder.dir, with_art, speed=1.0, meta=META, cover=cover.read_bytes())

    streams = _probe(with_art, "stream")["streams"]
    assert sum(1 for s in streams if s["codec_type"] == "video") == 1


def test_unrendered_chapter_never_becomes_a_mark(tmp_path, work_folder_factory):
    partial = work_folder_factory(["Opening", "The Long Road"], rendered=1)
    out = tmp_path / "partial.m4b"

    assemble(partial.dir, out, speed=1.0, meta=META)

    assert [m["tags"]["title"] for m in _probe(out)["chapters"]] == ["Opening"]


def test_mp3_writes_one_file_per_chapter_into_the_out_folder(tmp_path, work_folder):
    """`--mp3` fills a folder instead of writing one M4B; the folder is what `--out` names."""
    out = tmp_path / "book-mp3"

    assemble(work_folder.dir, out, speed=1.0, meta=META, mp3=True)

    files = sorted(p.name for p in out.glob("*.mp3"))
    assert len(files) == len(work_folder.chapters)
    assert all(name.endswith(".mp3") for name in files)
    assert not (tmp_path / "book-mp3.m4b").exists()


def test_mp3_chapters_are_stretched_at_the_requested_speed(tmp_path, work_folder):
    """MP3 goes through the same speed step as the M4B: the Takes are still never touched."""
    plain = tmp_path / "plain"
    fast = tmp_path / "fast"

    assemble(work_folder.dir, plain, speed=1.0, meta=META, mp3=True)
    assemble(work_folder.dir, fast, speed=1.15, meta=META, mp3=True)

    plain_first = sf.info(str(next(iter(sorted(plain.glob("*.mp3")))))).duration
    fast_first = sf.info(str(next(iter(sorted(fast.glob("*.mp3")))))).duration
    assert fast_first == pytest.approx(plain_first / 1.15, rel=0.02)


def _write_cover(path) -> None:
    """A square cover, produced with the same ffmpeg the assembly uses."""
    proc = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                           "color=c=teal:s=256x256", "-frames:v", "1", str(path)],
                          capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
