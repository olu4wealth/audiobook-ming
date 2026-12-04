"""One command: render a Book with the Ming engine, then assemble it at the chosen reading speed.

Everything the render does is Folivox's own — plan, journal, Takes, resume — so this module only chooses the
engine, resolves the Narrator voice, forwards the render settings Folivox already understands, and hands the
work folder to Assembly afterwards (ADR 0002).

The flags mirror ``folivox render`` rather than a subset of it. Every one of them is a real ``RenderOptions``
field, so a terminal user is not sent to the studio for something the host can already do.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from folivox.audio.assemble import BookMeta
from folivox.pipeline import QA_LEVELS, Events, RenderOptions, render
from folivox.readers import read_book

from .assemble import assemble
from .reading_speed import ReadingSpeed

ENGINE = "ming"


class ConsoleEvents(Events):
    """Folivox's progress, minus the styling: enough for a terminal run, a log file and the notebook panel.

    Every hook that carries progress is implemented. Leaving ``plan`` and ``chunk_done`` out is why a render used
    to print a few stage lines and then go silent for hours: the per-Fragment progress lives in those two, and
    nothing else reports it.
    """

    def __init__(self, stream=None, every: int = 10) -> None:
        self.stream = stream or sys.stderr
        self.every = every          # report every N Fragments; one line each would drown the log
        self.total = 0
        self.done = 0

    def _say(self, message: str) -> None:
        print(message, file=self.stream, flush=True)

    def stage(self, stage: str, message: str) -> None:
        self._say(message)

    def warning(self, message: str) -> None:
        self._say(f"warning: {message}")

    def plan(self, total_chars: int, done_chars: int, total_chunks: int, pending_chunks: int) -> None:
        self.total, self.done = total_chunks, max(0, total_chunks - pending_chunks)
        self._say(f"{pending_chunks} of {total_chunks} Fragments to synthesize"
                  + (f" ({done_chars * 100 // total_chars}% already done)" if total_chars else ""))

    def chunk_done(self, chunk, take, attempts) -> None:
        self.done += 1
        if self.done % self.every == 0 or self.done == self.total:
            share = f" ({self.done * 100 // self.total}%)" if self.total else ""
            self._say(f"{self.done}/{self.total} Fragments{share}")

    def chapter_built(self, index: int, title: str, duration: float) -> None:
        self._say(f"Chapter {index + 1} done: {title} ({duration / 60:.1f} min)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="folivox_ming",
        description="Render an audiobook with the Ming engine and write the chaptered M4B (or one MP3 per "
                    "chapter). Reading speed is applied at Assembly, so changing it never re-synthesises a Take.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    cmd = subcommands.add_parser("render", help="render a Book with Ming, then assemble it")
    _input_flags(cmd)
    _output_flags(cmd)
    _voice_flags(cmd)
    _quality_flags(cmd)
    _meta_flags(cmd)
    _text_flags(cmd)

    # For the notebook panel, which runs in the kernel and must ask this environment rather than import it.
    speak = subcommands.add_parser("inspect", help="print a Book's Chapters as JSON, for a UI to choose from")
    speak.add_argument("book", type=Path, help="the Book to read")
    speak.add_argument("--depth", type=int, default=2, help="how deep to split into Chapters (default 2)")

    cast = subcommands.add_parser("voices", help="print the Narrator catalog as JSON")
    cast.add_argument("--json", action="store_true", help="accepted for symmetry; output is always JSON")
    return parser


def _input_flags(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("book", type=Path, help="the Book to read (EPUB, digitally created PDF, or TXT)")
    cmd.add_argument("--lang", default=None,
                     help="the Book's language (ISO 639-1, e.g. ru en de fr); default: from the Book")
    cmd.add_argument("--chapters", default=None,
                     help="render only these Chapters, e.g. 1-3,5 (1-based); default: all")
    cmd.add_argument("--depth", type=int, default=2,
                     help="how deep to split the Book into Chapters (1 = top level only, default 2)")
    cmd.add_argument("--preview", type=int, default=None,
                     help="render only the first N characters of each selected Chapter (a quick listen)")


def _output_flags(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--out", type=Path, required=True,
                     help="the chaptered M4B to write, or the folder to fill with --mp3")
    cmd.add_argument("--mp3", action="store_true",
                     help="write one MP3 per Chapter into --out instead of a single M4B")
    cmd.add_argument("--work-dir", type=Path, default=None,
                     help="Folivox work folder holding the journal and Takes (default: beside --out)")
    cmd.add_argument("--speed", type=float, default=1.0,
                     help="reading speed, applied at Assembly (default 1.0)")
    cmd.add_argument("--bitrate", default="64k", help="M4B audio bitrate (default 64k)")
    cmd.add_argument("--device", default="auto", help="auto, cuda or cpu")
    cmd.add_argument("--cover", default=None,
                     help="a cover image to use instead of the Book's own, or 'none' for no cover")


def _voice_flags(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--voice", default="russlib",
                     help="Narrator voice: a catalog id (`folivox voices`), or your own WAV/FLAC recording")
    cmd.add_argument("--voice-text", default=None,
                     help="what the voice recording says (needed when --voice is a file)")
    cmd.add_argument("--markup", type=Path, default=None,
                     help="speakers and expression tags (default: <book>.markup.json beside the book)")
    cmd.add_argument("--no-markup", action="store_true", help="ignore the book's markup")


def _quality_flags(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--qa", action=argparse.BooleanOptionalAction, default=True,
                     help="check every Fragment with speech recognition and retake mismatches (default: on)")
    cmd.add_argument("--qa-level", choices=sorted(QA_LEVELS), default="standard",
                     help="how strict QA is; stricter means more retakes (default: standard)")
    cmd.add_argument("--takes", type=int, default=None,
                     help="most Takes per Fragment when QA finds a mismatch (default: Folivox's own)")


def _meta_flags(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--title", default=None, help="title written to the audiobook (default: from the Book)")
    cmd.add_argument("--author", default=None, help="author (default: from the Book)")
    cmd.add_argument("--narrator", default=None, help="Narrator name for the composer tag (default: the voice)")
    cmd.add_argument("--series", default=None, help="series name")
    cmd.add_argument("--series-number", default=None, help="number in the series, e.g. 2")
    cmd.add_argument("--year", default=None, help="year (default: from the Book)")
    cmd.add_argument("--description", default=None, help="description / annotation (default: from the Book)")


def _text_flags(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--pronounce", type=Path, action="append", default=None, metavar="FILE",
                     help="custom pronunciations, 'name = how to read it' (repeatable; default: the Book's own)")
    cmd.add_argument("--max-chars", type=int, default=None,
                     help="longest Fragment sent to the model at once (default: the engine's own)")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "inspect":
        return _inspect(args)
    if args.command == "voices":
        return _voices()
    events = ConsoleEvents()
    try:
        # Fail before rendering; Assembly validates again and emits the out-of-range warning once, at the point
        # it can actually be acted on.
        ReadingSpeed.parse(args.speed)
        path = render_and_assemble(args, events)
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(path)
    return 0


def _inspect(args: argparse.Namespace) -> int:
    """A Book's title, language and Chapters, as JSON: what a UI needs to offer a choice."""
    try:
        book = read_book(args.book)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    chapters = book.chapters(args.depth)
    print(json.dumps({
        "title": book.title or args.book.stem,
        "lang": book.lang,
        "authors": list(getattr(book, "authors", []) or []),
        "chapters": [{"index": i, "title": c.title or f"Chapter {i + 1}"} for i, c in enumerate(chapters)],
    }, ensure_ascii=False))
    return 0


def _voices() -> int:
    """The Narrator catalog, as JSON, so the kernel never has to import Folivox to list it."""
    from folivox import voices

    print(json.dumps([{"id": v.id, "name": v.name, "lang": v.lang} for v in voices.all_voices()],
                     ensure_ascii=False))
    return 0


def render_and_assemble(args: argparse.Namespace, events: Events) -> Path:
    book = read_book(args.book)
    for note in getattr(book, "warnings", []):
        events.warning(note)
    wav, transcript, narrator_name = _voice(args.voice, args.voice_text, book.lang)
    opts = render_options(args, book, wav, transcript, narrator_name)
    render(book, opts, events)
    meta = _book_meta(args, book, narrator_name)
    return assemble(opts.resolved_work_dir(), args.out, speed=args.speed, meta=meta, cover=_cover_bytes(args, book),
                    events=events, bitrate=args.bitrate, mp3=args.mp3)


def render_options(args: argparse.Namespace, book, wav: Path, transcript: str | None,
                   narrator_name: str) -> RenderOptions:
    """The render settings this command forwards: every flag is one ``RenderOptions`` field.

    Speed is deliberately absent: it is applied at Assembly (ADR 0002), never to the Takes.
    """
    return RenderOptions(
        output=args.out, work_dir=args.work_dir, tts=ENGINE, device=args.device,
        voice_wav=wav, voice_text=transcript, markup=_markup(args), bitrate=args.bitrate,
        chapters=args.chapters, depth=args.depth, preview=args.preview,
        lang=args.lang, qa=args.qa, qa_threshold=QA_LEVELS[args.qa_level],
        **({} if args.takes is None else {"max_takes": args.takes}),
        **({} if args.max_chars is None else {"max_chars": args.max_chars}),
        pronounce=tuple(args.pronounce or ()),
        cover=_cover_path(args), no_cover=_no_cover(args),
        meta=_meta_dict(args),
    )


def _meta_dict(args: argparse.Namespace) -> dict[str, str]:
    """Only the details the operator set: Folivox keeps the Book's own value for an absent key."""
    given = {"title": args.title, "author": args.author, "narrator": args.narrator, "series": args.series,
             "series_part": args.series_number, "year": args.year, "description": args.description}
    return {key: value for key, value in given.items() if value is not None}


def _cover_path(args: argparse.Namespace) -> Path | None:
    cover = getattr(args, "cover", None)
    if not cover or cover.lower() == "none":
        return None
    path = Path(cover).expanduser()
    if not path.is_file():
        raise ValueError(f"cover image not found: {path}")
    return path


def _no_cover(args: argparse.Namespace) -> bool:
    return (getattr(args, "cover", None) or "").lower() == "none"


def _cover_bytes(args: argparse.Namespace, book) -> bytes | None:
    """The cover Assembly attaches: the one named on the command line, else the Book's own."""
    path = _cover_path(args)
    if path is not None:
        return path.read_bytes()
    return None if _no_cover(args) else book.cover


def _book_meta(args: argparse.Namespace, book, narrator_name: str) -> BookMeta:
    """The audiobook's tags: the operator's edits, then the Book's own values, then the Narrator."""
    return BookMeta(
        title=args.title or book.title or args.book.stem,
        author=args.author or book.author,
        year=args.year or book.year,
        comment=args.description or book.annotation,
        narrator=args.narrator or narrator_name,
        series=args.series or "",
        series_part=args.series_number or "",
    )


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

    A catalog id brings its own recording, transcript and display name. A file goes through Folivox's own
    ``load_voice``, so transcript resolution (``--voice-text``, a ``.txt`` beside the recording) and the sample
    length limits are the host's rules rather than a second copy of them — the same ones ``folivox render`` applies.
    """
    from folivox import voices

    entry = voices.find(voice) if voice else voices.default_for(book_lang or "ru")
    if entry is not None:
        return Path(entry.path), voice_text or entry.transcript, entry.name

    path = Path(voice).expanduser()
    if not path.is_file():
        known = ", ".join(v.id for v in voices.all_voices())
        raise ValueError(f"unknown Narrator voice {voice!r} (catalog: {known}) — or give a WAV/FLAC path")

    from folivox.tts.voice import load_voice

    sample = load_voice(path, voice_text)
    return sample.wav, sample.transcript, path.stem
