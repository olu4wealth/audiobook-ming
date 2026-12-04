"""A studio-free render UI for a notebook, built from ipywidgets.

The Folivox studio is an HTTP server, and on Kaggle a server has to be tunnelled out and dies with the session
(ADR 0004). This runs inside the kernel instead: no port, no tunnel, no URL to expire, and no idle timeout to
fight. It is not a replacement for the studio's span editor or its LLM cast analysis — it is the short path from
a Book on disk to a finished audiobook.

Everything it calls is public Folivox: ``read_book``, ``RenderOptions``, ``render``, ``voices``. It adds the
ordering and the progress reporting, and nothing else.

    from folivox_ming.widgets import studio
    studio()          # in a notebook cell

``folivox_ming[widgets]`` installs ipywidgets; without it this module raises on import.
"""

from __future__ import annotations

import queue
import threading
from pathlib import Path

import ipywidgets as widgets
from folivox.audio.assemble import BookMeta
from folivox.pipeline import QA_LEVELS, Events, RenderOptions, render
from folivox.readers import read_book
from IPython.display import Audio, display

from folivox_ming.assemble import assemble
from folivox_ming.reading_speed import ReadingSpeed

ENGINE = "ming"
BOOK_SUFFIXES = (".epub", ".fb2", ".txt", ".docx", ".pdf", ".zip")


class WidgetEvents(Events):
    """Render progress, pushed onto a queue so the notebook can drain it without blocking the render."""

    def __init__(self) -> None:
        self.lines: queue.Queue[tuple[str, str]] = queue.Queue()

    def stage(self, stage: str, message: str) -> None:
        self.lines.put(("stage", message))

    def warning(self, message: str) -> None:
        self.lines.put(("warning", message))

    def chapter_built(self, index: int, title: str, seconds: float) -> None:
        self.lines.put(("chapter", f"Chapter {index + 1} built: {title} ({seconds / 60:.1f} min)"))

    def progress(self, done: int, total: int, **_: object) -> None:
        if total:
            self.lines.put(("progress", f"{done}/{total} fragments"))


def _books(root: Path) -> list[str]:
    """Book files already on disk, newest first: uploaded in the notebook, or restored from a previous session."""
    found = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in BOOK_SUFFIXES
             and not p.name.startswith(".")]
    return [str(p) for p in sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)]


def _voice_options() -> list[tuple[str, str]]:
    """``(label, id)`` for the catalog, so the dropdown reads as a name rather than an id."""
    from folivox import voices

    options = [(f"{v.name} ({v.id})", v.id) for v in voices.all_voices()]
    return options or [("(no catalog voices installed)", "")]


def _chapter_labels(path: str, depth: int) -> list[tuple[str, int]]:
    """``(label, index)`` for one Book's Chapters, so the picker shows what will be rendered."""
    try:
        book = read_book(path)
    except Exception as exc:  # noqa: BLE001 — a bad file must not break the whole panel
        return [(f"cannot read this Book: {exc}", -1)]
    chapters = book.chapters(depth)
    return [(f"{i + 1}. {c.title or '(untitled)'}", i) for i, c in enumerate(chapters)]


def studio(root: Path | str = Path("/kaggle/working"), out_dir: Path | str | None = None) -> None:
    """Display the render panel. Returns at once; a render runs in a worker thread.

    ``root`` is where uploaded Books are looked for; ``out_dir`` is where the audiobook is written (default: an
    ``out`` folder inside ``root``).
    """
    root = Path(root)
    out_dir = Path(out_dir) if out_dir else root / "out"
    out_dir.mkdir(parents=True, exist_ok=True)

    books = _books(root)
    book = widgets.Dropdown(options=books, description="Book", layout=widgets.Layout(width="98%"),
                            style={"description_width": "90px"})
    refresh = widgets.Button(description="Rescan", layout=widgets.Layout(width="110px"))
    voice = widgets.Dropdown(options=_voice_options(), description="Narrator",
                             style={"description_width": "90px"}, layout=widgets.Layout(width="98%"))
    depth = widgets.IntSlider(value=2, min=1, max=4, description="Split",
                              style={"description_width": "90px"})
    chapters = widgets.SelectMultiple(options=[], description="Chapters", rows=6,
                                      style={"description_width": "90px"},
                                      layout=widgets.Layout(width="98%"))
    chapters_hint = widgets.HTML("<i>Leave empty to render every Chapter.</i>")

    mp3 = widgets.Checkbox(value=False, description="One MP3 per Chapter")
    speed = widgets.FloatSlider(value=1.0, min=0.85, max=1.15, step=0.01, description="Speed",
                                style={"description_width": "90px"},
                                readout_format=".2f")
    qa = widgets.Checkbox(value=True, description="Check each fragment (QA)")
    qa_level = widgets.Dropdown(options=sorted(QA_LEVELS), value="standard", description="QA level",
                                style={"description_width": "90px"})

    title = widgets.Text(description="Title", placeholder="from the Book")
    author = widgets.Text(description="Author", placeholder="from the Book")

    preview = widgets.Button(description="Preview 30 s", layout=widgets.Layout(width="150px"))
    go = widgets.Button(description="Render", button_style="primary", layout=widgets.Layout(width="150px"))
    stop_note = widgets.HTML("")
    log = widgets.Output(layout=widgets.Layout(border="1px solid #ddd", height="260px"))
    log.add_class("scroll")          # ipywidgets' own scroll class; `overflow_y` is not a Layout trait
    result = widgets.Output()

    def target_path() -> Path:
        """Where the audiobook goes: an M4B file, or a folder of MP3s."""
        return out_dir / ("book-mp3" if mp3.value else "book.m4b")

    def add_line(kind: str, text: str) -> None:
        mark = {"warning": "⚠ ", "chapter": "▶ ", "progress": ""}.get(kind, "")
        with log:
            print(f"{mark}{text}")

    def drain(events: WidgetEvents) -> None:
        while True:
            try:
                kind, message = events.lines.get(timeout=0.5)
            except queue.Empty:
                return
            add_line(kind, message)

    def rescan(_: object = None) -> None:
        found = _books(root)
        book.options = found
        if found and not book.value:
            book.value = found[0]

    def on_book(_: object = None) -> None:
        chapters.options = _chapter_labels(book.value, depth.value) if book.value else []
        chapters.value = ()

    def on_depth(_: object = None) -> None:
        on_book()

    def options_for(speed_override: float | None = None) -> RenderOptions:
        selected = chapters.value
        spec = None
        if selected:
            # Folivox takes a range spec, so render exactly the picked Chapters, in one job.
            picked = sorted(selected)
            spec = ",".join(str(i + 1) for i in picked)
        meta: dict[str, str] = {}
        if title.value.strip():
            meta["title"] = title.value.strip()
        if author.value.strip():
            meta["author"] = author.value.strip()
        return RenderOptions(
            # The render writes this path itself; Assembly then rewrites it at the chosen speed (ADR 0002).
            output=target_path(), tts=ENGINE, chapters=spec, depth=depth.value,
            qa=qa.value, qa_threshold=QA_LEVELS[qa_level.value], mp3=mp3.value, meta=meta,
        )

    def with_voice(opts: RenderOptions) -> RenderOptions:
        """Resolve the Narrator, which ``RenderOptions`` wants as a recording plus its transcript."""
        from folivox import voices

        entry = voices.find(voice.value) if voice.value else None
        if entry is None:
            return opts
        opts.voice_wav, opts.voice_text = Path(entry.path), entry.transcript
        return opts

    def run(fn) -> None:
        go.disabled = preview.disabled = True
        stop_note.value = "<i>running — this cell stays busy until it finishes</i>"

        def worker() -> None:
            try:
                fn()
            except Exception as exc:  # noqa: BLE001 — the panel reports it instead of killing the kernel
                with result:
                    print(f"error: {exc}")
            finally:
                go.disabled = preview.disabled = False
                stop_note.value = ""

        threading.Thread(target=worker, daemon=True).start()

    def on_preview(_: object) -> None:
        def job() -> None:
            opts = with_voice(options_for())
            opts.preview = 600          # ~30 s: the first 600 characters of the first selected Chapter
            events = WidgetEvents()
            with log:
                print("rendering a 30 s preview…")
            render(read_book(book.value), opts, events)
            drain(events)
            preview_file = opts.resolved_work_dir() / "chapters" / "001.flac"
            if preview_file.is_file():
                with result:
                    display(Audio(str(preview_file)))
        run(job)

    def on_render(_: object) -> None:
        def job() -> None:
            pace = ReadingSpeed.parse(speed.value)
            opts = with_voice(options_for())
            events = WidgetEvents()
            with log:
                print("rendering… (Takes already on disk are reused, so a re-run resumes)")
            render(read_book(book.value), opts, events)
            drain(events)
            book_obj = read_book(book.value)
            meta = BookMeta(title=title.value.strip() or book_obj.title or Path(book.value).stem,
                            author=author.value.strip() or (book_obj.authors[0] if book_obj.authors else ""),
                            year=book_obj.year, comment=book_obj.annotation,
                            narrator=voice.value)
            target = target_path()
            with log:
                print(f"assembling at speed {pace.value:g}…")
            assemble(opts.resolved_work_dir(), target, speed=pace.value, meta=meta,
                     cover=book_obj.cover, events=events, mp3=mp3.value)
            drain(events)
            with result:
                print(f"done: {target}")
                if target.is_file():
                    display(Audio(str(target)))
        run(job)

    book.observe(on_book, names="value")
    depth.observe(on_depth, names="value")
    refresh.on_click(rescan)
    preview.on_click(on_preview)
    go.on_click(on_render)

    def scan(_: object = None) -> None:
        rescan()
        on_book()

    scan()

    display(
        widgets.VBox([
            widgets.HTML("<h3>Render an audiobook</h3>"),
            widgets.HTML("<i>No studio, no tunnel: this runs in the kernel, so nothing expires.</i>"),
            widgets.HBox([book, refresh]),
            widgets.HTML(f"<small>Books found under <code>{root}</code>. Upload one with the notebook's "
                         f"file cell, or restore a previous session.</small>"),
            voice,
            widgets.HBox([depth]),
            chapters, chapters_hint,
            widgets.HBox([mp3, speed]),
            widgets.HBox([qa, qa_level]),
            widgets.HBox([title, author]),
            widgets.HBox([preview, go, stop_note]),
            log, result,
        ])
    )
