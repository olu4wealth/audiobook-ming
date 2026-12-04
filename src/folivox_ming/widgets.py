"""The render panel a notebook draws: a form in the page, with no server behind it.

The studio is an HTTP server, so on a Hosted session it has to be tunnelled out and dies when the session idles
(ADR 0004/0005). The panel is drawn inside the notebook: no port, no tunnel, no token, no URL to expire.

**It must not import this package, or Folivox.** The kernel's Python is often newer than Folivox supports, and
Folivox lives in the Engine interpreter — so the panel asks ``python -m folivox_ming`` for what it needs, and
runs the render the same way. The notebook cell is this module's behaviour, inlined: a notebook cannot import a
package the kernel does not have. These functions are where it is tested.
"""

from __future__ import annotations

import json
import queue
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path

BOOK_SUFFIXES = (".epub", ".fb2", ".txt", ".docx", ".pdf", ".zip")


@dataclass
class Job:
    """One subprocess the panel started, and the lines it has printed so far."""

    argv: list[str]
    proc: subprocess.Popen | None = None
    lines: queue.Queue = field(default_factory=queue.Queue)
    printed: list[str] = field(default_factory=list)

    def start(self) -> None:
        self.proc = subprocess.Popen(self.argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace", bufsize=1)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:  # type: ignore[union-attr]
            text = line.rstrip()
            self.printed.append(text)
            self.lines.put(text)

    def stop(self) -> None:
        if self.running:
            self.proc.terminate()  # type: ignore[union-attr]

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    @property
    def ok(self) -> bool:
        return self.proc is not None and self.proc.returncode == 0


def books(root: Path | str) -> list[str]:
    """Book files on disk, newest first: uploaded in the notebook, or restored from a session's Output."""
    root = Path(root)
    found = [p for p in root.rglob("*")
             if p.is_file() and p.suffix.lower() in BOOK_SUFFIXES and not p.name.startswith(".")]
    return sorted((str(p) for p in found), key=lambda s: Path(s).stat().st_mtime, reverse=True)


def ask(python: str | Path, *args: str) -> dict | list | None:
    """Run ``python -m folivox_ming <args>`` in the Engine environment and read its JSON.

    Returns None on any failure: the caller decides what to tell the reader, and the kernel never imports the
    package to find out.
    """
    try:
        done = subprocess.run([str(python), "-m", "folivox_ming", *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
    except OSError:
        return None
    if done.returncode != 0 or not done.stdout.strip():
        return None
    try:
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None


def closed_range(indexes: list[int]) -> str:
    """``[0,1,2,4]`` -> ``"1-3,5"``: Folivox takes a range spec, so the render is one job, not one per Chapter."""
    if not indexes:
        return ""
    picked = sorted(set(indexes))
    spans: list[tuple[int, int]] = []
    start = previous = picked[0]
    for value in picked[1:]:
        if value == previous + 1:
            previous = value
            continue
        spans.append((start, previous))
        start = previous = value
    spans.append((start, previous))
    return ",".join(str(a + 1) if a == b else f"{a + 1}-{b + 1}" for a, b in spans)


def render_argv(python: str | Path, book: str, out: Path, voice: str, depth: int, chapters: list[int],
                mp3: bool, speed: float, qa: bool, qa_level: str, title: str = "", author: str = "",
                preview: int | None = None) -> list[str]:
    """The command the panel runs, built in one place so the form cannot drift from the CLI's flags."""
    argv = [str(python), "-m", "folivox_ming", "render", str(book), "--out", str(out), "--voice", voice,
            "--depth", str(depth), "--speed", f"{speed:g}", "--qa-level", qa_level]
    spec = closed_range(chapters)
    if spec:
        argv += ["--chapters", spec]
    if mp3:
        argv.append("--mp3")
    if not qa:
        argv.append("--no-qa")
    if title.strip():
        argv += ["--title", title.strip()]
    if author.strip():
        argv += ["--author", author.strip()]
    if preview is not None:
        argv += ["--preview", str(preview)]
    return argv
