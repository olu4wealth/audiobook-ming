"""One command: render a Book with the Ming engine, then assemble it at the chosen reading speed.

Everything the render does is Folivox's own — plan, journal, Takes, resume — so this module only chooses the
engine, resolves the Narrator voice, and hands the work folder to Assembly afterwards (ADR 0002).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from folivox.audio.assemble import BookMeta
from folivox.pipeline import Events, RenderOptions, render
from folivox.readers import read_book

from .assemble import assemble, check_speed

ENGINE = "ming"


class ConsoleEvents(Events):
    """Folivox's progress, minus the styling: enough for a terminal run and for a log file."""

    def stage(self, stage: str, message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    def warning(self, message: str) -> None:
        print(f"warning: {message}", file=sys.stderr, flush=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="folivox_ming",
        description="Render an audiobook with the Ming engine and write the chaptered M4B. "
                    "Reading speed is applied at Assembly, so changing it never re-synthesises a Take.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    cmd = subcommands.add_parser("render", help="render a Book with Ming, then assemble it")
    cmd.add_argument("book", type=Path, help="the Book to read (EPUB, digitally created PDF, or TXT)")
    cmd.add_argument("--out", type=Path, required=True, help="the chaptered M4B to write")
    cmd.add_argument("--work-dir", type=Path, default=None,
                     help="Folivox work folder holding the journal and Takes (default: beside --out)")
    cmd.add_argument("--speed", type=float, default=1.0,
                     help="reading speed, applied at Assembly (default 1.0)")
    cmd.add_argument("--device", default="auto", help="auto, cuda or cpu")
    cmd.add_argument("--voice", default="russlib",
                     help="Narrator voice: a catalog id, or your own WAV/FLAC recording")
    cmd.add_argument("--voice-text", default=None,
                     help="what the voice recording says (needed when --voice is a file)")
    cmd.add_argument("--markup", type=Path, default=None,
                     help="speakers and expression tags (default: <book>.markup.json beside the book)")
    cmd.add_argument("--no-markup", action="store_true", help="ignore the book's markup")
    cmd.add_argument("--bitrate", default="64k", help="M4B audio bitrate (default 64k)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    events = ConsoleEvents()
    try:
        check_speed(args.speed)  # fail before rendering; Assembly emits the out-of-range warning once
        path = render_and_assemble(args, events)
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(path)
    return 0


def render_and_assemble(args: argparse.Namespace, events: Events) -> Path:
    book = read_book(args.book)
    for note in getattr(book, "warnings", []):
        events.warning(note)
    wav, transcript, narrator_name = _voice(args.voice, args.voice_text, book.lang)
    opts = RenderOptions(output=args.out, work_dir=args.work_dir, tts=ENGINE, device=args.device,
                         voice_wav=wav, voice_text=transcript,
                         markup=_markup(args), bitrate=args.bitrate)
    render(book, opts, events)
    meta = BookMeta(title=book.title or args.book.stem, author=book.author, year=book.year,
                    comment=book.annotation, narrator=narrator_name)
    return assemble(opts.resolved_work_dir(), args.out, speed=args.speed, meta=meta, cover=book.cover,
                    events=events, bitrate=args.bitrate)


def _markup(args: argparse.Namespace) -> Path | None:
    """The book's markup: the named file, or ``<book>.markup.json`` beside it.

    Folivox does this discovery in its own CLI (`markup or markups.find(book_path)`), and the pipeline only binds
    a Cast when ``opts.markup`` is set — so passing None, which is RenderOptions' default, silently reads a
    multi-speaker book as one flat narrator.
    """
    if args.no_markup:
        return None
    if args.markup is not None:
        if not args.markup.is_file():
            raise ValueError(f"markup file not found: {args.markup}")
        return args.markup
    from folivox import markup as markups

    return markups.find(args.book)


def _voice(voice: str, voice_text: str | None = None, book_lang: str = "") -> tuple[Path, str | None, str]:
    """The Narrator as ``(recording, transcript, name)``: a catalog id, or your own WAV/FLAC.

    Ming clones a voice from a sample *and its transcript*, so a file needs the words it says. Mirrors Folivox's
    own resolver: a catalog id brings its transcript, a path brings none unless ``--voice-text`` names one (or a
    ``.txt`` sits beside it).
    """
    from folivox import voices

    entry = voices.find(voice) if voice else voices.default_for(book_lang or "ru")
    if entry is not None:
        return Path(entry.path), voice_text or entry.transcript, entry.name

    path = Path(voice).expanduser()
    if not path.is_file():
        known = ", ".join(v.id for v in voices.all_voices())
        raise ValueError(f"unknown Narrator voice {voice!r} (catalog: {known}) — or give a WAV/FLAC path")

    if voice_text:
        text = voice_text
    else:
        beside = path.with_suffix(".txt")
        text = beside.read_text(encoding="utf-8").strip() if beside.is_file() else None
    if not text:
        raise ValueError(
            f"{path.name} needs its transcript: pass --voice-text \"the words the sample says\", or write them "
            f"to {beside.name} beside it. Ming clones a voice from the recording and the text together.")
    return path, text, path.stem
