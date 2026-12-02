"""The Ming worker as a process: spawn it, talk JSON lines to it, and reap it.

The model lives in a child process running the Engine environment's interpreter, so a native crash or an
out-of-memory kill takes down only the worker. This module owns that child's whole life cycle — there is one
place that starts it, one that stops it, and one that decides it is gone — because "when does the model reload?"
is otherwise answered by whichever caller happened to notice first.

It must not import Folivox's private engine classes: those belong to the host (ADR 0001). The reference-voice
conversion does use Folivox's public ``ffmpeg`` resolver, so a Homebrew or GUI-launched PATH is handled the same
way for the reference WAV as for Assembly.
"""

from __future__ import annotations

import collections
import contextlib
import json
import queue
import subprocess
import threading
from pathlib import Path

from folivox.audio.assemble import ffmpeg
from folivox.tts.base import SynthTimeout

WORKER = Path(__file__).with_name("worker.py")


class WorkerError(RuntimeError):
    """The worker died, or answered with an error. Folivox's pipeline treats any RuntimeError as one fragment."""


class Worker:
    """One child process and its two pipes; replies are read by a thread so a hang can time out.

    ``proc`` is ``None`` between :meth:`stop` and the next :meth:`spawn`; :attr:`alive` is the only thing callers
    should ask about the process itself.
    """

    def __init__(self, python: Path, worker: Path = WORKER):
        self._python = python
        self._worker = worker
        self.proc: subprocess.Popen | None = None
        self._replies: queue.Queue = queue.Queue()
        self._stderr_tail: collections.deque[str] = collections.deque(maxlen=40)

    @property
    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def spawn(self) -> None:
        """Start the child. Calling it while it is alive does nothing."""
        if self.alive:
            return
        self._replies = queue.Queue()
        self._stderr_tail.clear()
        self.proc = subprocess.Popen([str(self._python), str(self._worker)], stdin=subprocess.PIPE,  # noqa: S603
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                     encoding="utf-8", bufsize=1)
        threading.Thread(target=self._read_out, args=(self.proc, self._replies, self._stderr_tail),
                         daemon=True, name="folivox-ming-out").start()
        threading.Thread(target=self._read_err, args=(self.proc, self._stderr_tail),
                         daemon=True, name="folivox-ming-err").start()

    def call(self, req: dict, timeout: float) -> dict:
        """Send one request and return its reply, or raise once this worker can no longer serve anything."""
        if not self.alive:
            raise WorkerError(self._died())
        assert self.proc is not None and self.proc.stdin is not None
        try:
            self.proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
        except OSError as e:
            raise WorkerError(self._died()) from e
        try:
            rep = self._replies.get(timeout=timeout or None)
        except queue.Empty:
            self.stop()
            raise SynthTimeout(f"The Ming worker did not answer in {timeout:.0f} s and was stopped. Progress is "
                               "saved: run the same command again to continue (set FOLIVOX_SYNTH_TIMEOUT=seconds "
                               "to change the limit, 0 to turn it off).") from None
        if rep is None:
            raise WorkerError(self._died())
        if not rep.get("ok"):
            raise WorkerError(rep.get("error", "unknown error"))
        return rep

    def stop(self) -> None:
        """Ask the child to leave, then make sure it is gone: the GPU memory returns only when it is.

        Called for a clean close and after a crash or timeout — the same operation either way. The process is
        reaped rather than merely signalled, because a zombie still holds the card.
        """
        proc, self.proc = self.proc, None
        if proc is None:
            return
        if proc.poll() is None:
            try:
                if proc.stdin is not None:
                    proc.stdin.write('{"cmd": "quit"}\n')
                    proc.stdin.flush()
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001 — a wedged child is killed below
                pass
        if proc.poll() is None:
            proc.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=10)
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            # A pipe already closed by the child raises here; closing is teardown, not a failure.
            with contextlib.suppress(Exception):
                pipe.close()  # type: ignore[union-attr]

    def _read_out(self, proc: subprocess.Popen, replies: queue.Queue,
                  stderr_tail: collections.deque[str]) -> None:
        for line in proc.stdout:  # type: ignore[union-attr]
            try:
                replies.put(json.loads(line))
            except ValueError:
                stderr_tail.append(line.rstrip())
        replies.put(None)  # EOF: the worker is gone

    def _read_err(self, proc: subprocess.Popen, stderr_tail: collections.deque[str]) -> None:
        for line in proc.stderr:  # type: ignore[union-attr]
            stderr_tail.append(line.rstrip())

    def _died(self) -> str:
        proc = self.proc
        if proc is None:
            return "The Ming worker is not running."
        try:
            code = proc.wait(timeout=2)  # the pipe closes a moment before Windows reports the exit code
        except subprocess.TimeoutExpired:
            code = proc.poll()
        tail = "\n".join(list(self._stderr_tail)[-8:])
        hint = " It was probably killed for lack of memory: close heavy applications and try again." \
            if code in (-9, 137) else ""
        return f"The Ming worker stopped (exit code {code}).{hint}\n{tail}".rstrip()


def to_reference_wav(src: Path, dst: Path) -> Path:
    """Mono 44.1 kHz WAV of a reference voice, whatever format the user (or a bundled clip) supplied."""
    if dst.is_file() and dst.stat().st_size > 0:
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    # UTF-8 explicitly: the path is the user's own and may be non-ASCII, and the console code page cannot
    # decode ffmpeg's message about it.
    r = subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "44100",
                        str(dst)], capture_output=True, text=True, encoding="utf-8", errors="replace")  # noqa: S603
    if r.returncode != 0:
        dst.unlink(missing_ok=True)  # a partial file would be taken for a finished one next time
        raise WorkerError(f"Could not prepare the reference voice {src.name}: {r.stderr.strip()[-300:]}")
    return dst
