"""The Ming engine: a Folivox ``TTSEngine`` backed by a worker in Ming's own environment.

Folivox never imports Ming here either. ``worker.py`` runs under the interpreter of the Engine environment
and talks JSON lines over pipes; a native crash or an out-of-memory kill takes down only the worker, and
closing it gives the GPU memory back. The process life cycle lives in :mod:`folivox_ming.worker_process`.
"""

from __future__ import annotations

import contextlib
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
from folivox import memory
from folivox.tts.base import SynthTimeout, TTSEngine, synth_timeout
from folivox.tts.voice import Voice

from folivox_ming import install
from folivox_ming.worker_process import Worker, to_reference_wav
from folivox_ming.worker_process import WorkerError as MingError

LOAD_TIMEOUT = 1800.0  # reading the checkpoint and the kernel warm-up

# The cloned-voice path is ``TTS`` for the two languages its task list names, ``MULTILINGUAL`` for the rest.
MING_TASKS = {
    "zh": ("TTS", "Chinese"),
    "en": ("TTS", "English"),
    "ja": ("MULTILINGUAL", "Japanese"),
    "ko": ("MULTILINGUAL", "Korean"),
    "de": ("MULTILINGUAL", "German"),
    "es": ("MULTILINGUAL", "Spanish"),
    "fr": ("MULTILINGUAL", "French"),
}


def language_for(text: str) -> str:
    """The language of one fragment, read from its script.

    Last resort: Folivox already knows a Fragment's language from the markup and hands it to :meth:`prepare`.
    This is for fragments where that hint is empty. Kana means Japanese even when kanji outnumber it; hangul
    means Korean; Han alone means Chinese. Latin is read as English — Ming has no detection of its own, and a
    Latin fragment cannot say it is French.
    """
    for ch in text:
        cp = ord(ch)
        if 0x3040 <= cp <= 0x30FF:  # hiragana, katakana
            return "ja"
        if 0xAC00 <= cp <= 0xD7AF or 0x1100 <= cp <= 0x11FF:  # hangul syllables, jamo
            return "ko"
    if any(0x4E00 <= ord(c) <= 0x9FFF for c in text):
        return "zh"
    return "en"


def tongue_for(text: str, lang: str = "") -> str:
    """The language to read one Fragment in: Folivox's hint when it names one, else the script's verdict.

    The hint is a Vosk language code, so a regional tag reduces to its primary part (``fr-CA`` → ``fr``). A
    language Ming has no task for falls back to the script: ``ru`` is the common case, since the default Narrator
    is Russian and Ming's task table has no entry for it.
    """
    hinted = lang.strip().lower().split("-")[0]
    return hinted if hinted in MING_TASKS else language_for(text)


class MingEngine(TTSEngine):
    """Ming-3.0-tts-0.5b: zero-shot cloning, 7 languages, one worker process."""

    name = "ming"
    device = "cuda"
    languages = tuple(MING_TASKS)
    local = True

    def __init__(self, model_dir: str | None = None, device: str = "auto", repo_dir: str | None = None,
                 **_ignored: Any):
        self.model_dir = Path(model_dir).expanduser() if model_dir else install.weights_dir()
        self.repo_dir = Path(repo_dir).expanduser() if repo_dir else install.repo_dir()
        # The same gate --check uses, over the paths this engine was told to load from. Checking config.json
        # alone here let a half-downloaded checkpoint reach the worker and fail 30 minutes into the load.
        state = install.readiness(self.model_dir, self.repo_dir)
        if not state.ok:
            raise FileNotFoundError(
                f"{install.TITLE} is not installed (missing: {', '.join(state.missing)}). Install it first "
                f"(it downloads ~3 GB and builds a private environment): python -m folivox_ming.install")
        self.device = "cpu" if device == "cpu" else "cuda"
        # Folivox's warm-up message reads ``engine.build.title``; the shim keeps that message honest.
        self.build = SimpleNamespace(title=install.TITLE, id=install.ENGINE_ID, revision=install.REF)
        self._python = state.python
        self._worker = Worker(state.python)
        self._refs: dict[str, Path] = {}
        self._tmp = tempfile.TemporaryDirectory(prefix="folivox-ming-engine-")
        self.peak_gb = 0.0
        self.load_seconds = 0.0
        self._calls = 0

    # -- life cycle
    def start(self, voice: Voice) -> None:
        """Load the model and warm it up with the book's own voice: the first call compiles kernels, and the
        warm-up is the only way to learn the model's real sample rate, which the journal is told before any take."""
        if self._worker.alive:
            return
        ref = self._reference(voice)
        self._worker.spawn()
        t0 = time.time()
        try:
            rep = self._worker.call({"cmd": "load", "model_dir": str(self.model_dir),
                                     "repo_dir": str(self.repo_dir), "device": self.device,
                                     "warmup": {"wav": str(ref), "text": voice.transcript}}, LOAD_TIMEOUT)
        except BaseException:
            # a failed load must not leave a model-less worker behind: the next start() would skip loading
            self._worker.stop()
            raise
        if rep.get("sample_rate"):
            self.sample_rate = int(rep["sample_rate"])
        self.load_seconds = time.time() - t0

    def close(self) -> None:
        self._worker.stop()
        self._tmp.cleanup()
        memory.release()

    def __del__(self):  # pragma: no cover — a safety net; Folivox closes the engine explicitly
        with contextlib.suppress(Exception):
            self._worker.stop()

    # -- synthesis
    def prepare(self, text: str, voice: Voice, seed: int = 0, lang: str = "") -> tuple[Any, float]:
        """Hand Folivox's own reading of the Fragment to :meth:`finish`, which runs on the worker's thread.

        Folivox knows a Fragment's language from its markup and passes it here; the base class drops it, leaving
        the engine to guess from the script. Guessing cannot tell French from English, so the hint is carried
        instead. There is no work to overlap, so this stage costs nothing.
        """
        return (text, seed, lang), 0.0

    def finish(self, prepared: Any, voice: Voice, speed: float = 1.0) -> tuple[np.ndarray, float]:
        text, seed, lang = prepared
        return self.synthesize_audio(text, voice, seed, speed, lang=lang)

    def _reference(self, voice: Voice) -> Path:
        if voice.id not in self._refs:
            self._refs[voice.id] = to_reference_wav(voice.wav, Path(self._tmp.name) / f"ref-{voice.id}.wav")
        return self._refs[voice.id]

    def synthesize_audio(self, text: str, voice: Voice, seed: int, speed: float, lang: str = "",
                         ) -> tuple[np.ndarray, float]:
        # Reading speed is not a parameter of this model: it is applied to the assembled audio instead
        # (docs/adr/0002-speed-applied-at-assembly.md). Folivox warns once about the unused setting.
        self.start(voice)
        assert self._worker.alive
        task, language_id = MING_TASKS[tongue_for(text, lang)]
        self._calls += 1
        out = Path(self._tmp.name) / f"out-{self._calls}.npy"
        try:
            rep = self._worker.call({"cmd": "synth", "id": self._calls, "text": text,
                                     "ref": {"wav": str(self._reference(voice)), "text": voice.transcript},
                                     "task": task, "language_id": language_id, "seed": seed,
                                     "sample_rate": self.sample_rate, "out": str(out)},
                                    synth_timeout(len(text)))
        except (SynthTimeout, MingError):
            # The worker is killed on a timeout and is already dead after a crash. Keeping it and calling
            # start() would early-return forever: every later fragment fails, which breaks a render served by
            # the long-lived studio (it catches errors per request and reuses the engine). Stopping it here lets
            # the next call start a fresh worker — the model reloads, which is the price of not being wedged.
            self._worker.stop()
            raise
        audio = np.load(out).astype(np.float32)
        out.unlink(missing_ok=True)
        self.peak_gb = max(self.peak_gb, float(rep.get("peak_gb", 0.0)))
        return audio, float(rep["seconds"])
