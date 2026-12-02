"""Assembly: reading speed applied to Chapter audio, without touching the Takes.

Folivox owns the render; this module owns what happens after it. A finished work folder already holds
every Take and usually every Chapter file, so pacing a book is a stretch of the chapter audio — seconds of
work rather than the hours a re-render would cost (see ADR 0002). The speed itself is
:mod:`folivox_ming.reading_speed`; this module walks the Chapters and writes the book.
"""

from __future__ import annotations

from pathlib import Path

import soundfile as sf
from folivox.audio.assemble import BookMeta, ChapterAudio, build_chapter, write_m4b, write_mp3s
from folivox.journal import Journal

from folivox_ming.reading_speed import ReadingSpeed, warn

__all__ = ["assemble", "chapter_signature", "chapter_source", "folder_for", "journal_meta", "stretch_chapters"]


def folder_for(out: Path, speed: float) -> Path:
    """Where a book's Chapter files for one speed live: ``<book>.chapters/speed-<n>``."""
    return ReadingSpeed.parse(speed).folder_for(out)


def assemble(work_dir: Path, out: Path, speed: float = 1.0, meta: BookMeta | None = None,
             cover: bytes | None = None, events=None, bitrate: str = "64k", mp3: bool = False) -> Path:
    """Stretch every finished Chapter to ``speed``, then write the M4B — or one MP3 per Chapter with ``mp3``.

    Both formats consume the same stretched Chapters, so the speed is applied exactly once and the Takes are
    never touched (ADR 0002). ``out`` is the M4B file, or the folder to fill when ``mp3`` is set.
    """
    pace = ReadingSpeed.parse(speed, events)
    chapters = stretch_chapters(work_dir, out, pace.value, events)
    if not chapters:
        raise ValueError("Nothing to assemble: no Chapter is fully rendered")
    out = Path(out)
    meta = meta or journal_meta(work_dir)
    if mp3:
        write_mp3s(chapters, out, meta, cover, bitrate)
        return out
    # Folivox writes the file next to the target and renames it, so a failed encode cannot damage an earlier
    # good book.
    write_m4b(chapters, out, meta, cover, bitrate)
    return out


def journal_meta(work_dir: Path) -> BookMeta:
    """Metadata for a work folder assembled on its own: only what the render actually recorded."""
    journal = Journal(Path(work_dir))
    try:
        title = journal.meta("book_title") or Path(work_dir).name
    finally:
        journal.close()
    return BookMeta(title=title)


def stretch_chapters(work_dir: Path, out: Path, speed: float, events=None) -> list[ChapterAudio]:
    """Every fully rendered Chapter, stretched to ``speed``, in chapter order.

    Chapters whose render is incomplete are skipped with a warning rather than assembled from half a chapter.
    A chapter already stretched to this speed is reused as it stands.
    """
    work_dir, out = Path(work_dir), Path(out)
    pace = ReadingSpeed.parse(speed)
    target = pace.folder_for(out)
    scratch = out.parent / "_built"
    journal = Journal(work_dir)
    built: list[ChapterAudio] = []
    try:
        for chapter, title in journal.chapters():
            chunks = journal.chunks(chapter)
            if not chunks or not all(journal.is_done(c.key) for c in chunks):
                warn(events, f"Chapter “{title}” is not fully rendered — skipping")
                continue
            dst = target / f"{chapter + 1:03d}.flac"
            signature = chapter_signature(journal, chapter)
            duration = pace.cached(journal, chapter, signature, dst)
            if duration is None:
                src = chapter_source(journal, chapter, work_dir, scratch)
                rate = _sample_rate(journal, src)
                duration = pace.stretch(src, dst, rate)
                pace.remember(journal, chapter, signature, dst)
            built.append(ChapterAudio(title, dst, duration))
    finally:
        journal.close()
    return built


def chapter_source(journal: Journal, chapter: int, work_dir: Path, scratch: Path) -> Path:
    """The Chapter file to stretch: Folivox's own, or one built from the same Takes if the render never got there."""
    existing = work_dir / "chapters" / f"{chapter + 1:03d}.flac"
    if existing.is_file():
        return existing
    parts = [(journal.audio_path(c.key), c.pause) for c in journal.chunks(chapter)]
    built = scratch / f"{chapter + 1:03d}.flac"
    built.parent.mkdir(parents=True, exist_ok=True)
    build_chapter(parts, built, _sample_rate(journal, parts[0][0]))
    return built


def chapter_signature(journal: Journal, chapter: int) -> str | None:
    """The identity Folivox recorded for this Chapter's Takes, or None if it never built the Chapter.

    Folivox writes ``chapter_sig_<n>`` from its own inline formula when it assembles a Chapter. Reading the key
    back rather than recomputing the formula is what keeps this cache honest across a Folivox upgrade: the two
    cannot disagree, because there is only one. A Chapter whose render was interrupted before assembly has no
    key, and an unstretchable identity means our stretched file cannot be validated — rebuild it.
    """
    value = journal.meta(f"chapter_sig_{chapter}")
    return value if isinstance(value, str) else None


def _sample_rate(journal: Journal, audio: Path) -> int:
    """The render's sample rate, from the journal, or read from a Take when the journal has none.

    Folivox records it before assembling, but a work folder handed to Assembly on its own may predate that.
    """
    rate = journal.meta("sample_rate")
    if rate:
        return int(rate)
    return int(sf.info(str(audio)).samplerate)
