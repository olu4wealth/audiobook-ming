"""Reading speed: where a speed's Chapter files live, what makes one valid, and its cache record.

ADR 0002 puts pacing here rather than in synthesis, which means every part of "the speed" belongs to one module:
the folder name that keeps two speeds from overwriting each other, the range that is worth warning about, the
``atempo`` that produces the audio, and the record that says a stretched Chapter is still current. Split over
separate helpers, those parts drift — the folder rule and the cache record can disagree about what "the same
speed" means.
"""

from __future__ import annotations

import math
import shutil
from dataclasses import dataclass
from pathlib import Path

import soundfile as sf
from folivox.audio import audio_seconds
from folivox.audio.assemble import run
from folivox.journal import Journal

# Outside this range the artefacts of a time-stretch become audible (ADR 0002).
SANE = (0.85, 1.15)


def warn(events, message: str) -> None:
    """Report something the operator should know, through Folivox's events object when there is one."""
    if events is not None and hasattr(events, "warning"):
        events.warning(message)


@dataclass(frozen=True)
class ReadingSpeed:
    """A validated playback multiplier: one Reading speed, in one place.

    Per-Chapter audio lives under :meth:`folder_for` and its cache record under :meth:`record_key`, so two speeds
    coexist instead of evicting each other. The speed is part of the key, not part of the record, for the same
    reason the folder name has it: one fact, one place.
    """

    value: float

    @classmethod
    def parse(cls, value: object, events=None) -> ReadingSpeed:
        """Validate a speed from a CLI flag or a caller. Refuses what cannot be honoured, warns what will sound poor."""
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value \
                or math.isinf(value) or value <= 0:
            raise ValueError(f"reading speed must be a positive number, got {value!r}")
        if not SANE[0] <= value <= SANE[1]:
            warn(events, f"Reading speed {value:g} is outside {SANE[0]:g}–{SANE[1]:g}: "
                         f"the artefacts of stretching become audible")
        return cls(float(value))

    def folder_for(self, out: Path) -> Path:
        """``<book>.chapters/speed-<n>``: this speed's Chapter files, beside the book they belong to."""
        out = Path(out)
        return out.parent / f"{out.stem}.chapters" / f"speed-{self.value:g}"

    def record_key(self, chapter: int) -> str:
        """The journal key holding this Chapter's cache record at this speed.

        The speed is in the key so a second speed writes its own record: the previous one keeps describing the
        files it still owns, and switching back and forth rebuilds nothing.
        """
        return f"ming_assembly_{chapter}_speed_{self.value:g}"

    def stretch(self, src: Path, dst: Path, sample_rate: int) -> float:
        """Write ``src`` to ``dst`` at this speed, and return the duration of the file as written."""
        dst.parent.mkdir(parents=True, exist_ok=True)
        if self.value == 1.0:
            shutil.copy2(src, dst)
        else:
            run(["-i", str(src), "-af", f"atempo={self.value}", "-ar", str(sample_rate), "-ac", "1",
                 "-c:a", "flac", str(dst)])
        return audio_seconds(dst) or sf.info(str(dst)).duration

    def cached(self, journal: Journal, chapter: int, signature: str | None, dst: Path) -> float | None:
        """The duration of a Chapter already stretched to this speed, or None to stretch it now.

        ``signature`` is Folivox's recorded identity for the Chapter's Takes. Without one there is nothing to
        compare, so the answer is a miss: a rebuild costs seconds of ``atempo``, while trusting a stale file
        would ship the wrong audio.
        """
        if signature is None:
            return None
        record = journal.meta(self.record_key(chapter))
        if not isinstance(record, dict) or record.get("sig") != signature:
            return None
        try:
            if dst.stat().st_size != record.get("size"):
                return None
        except OSError:
            return None
        return audio_seconds(dst) or sf.info(str(dst)).duration

    def remember(self, journal: Journal, chapter: int, signature: str | None, dst: Path) -> None:
        """Record the stretched file as current for this Chapter at this speed.

        Nothing is recorded without a signature: an unverifiable claim would only defer the rebuild.
        """
        if signature is None:
            return
        journal.set_meta(**{self.record_key(chapter): {"sig": signature, "size": dst.stat().st_size}})


def folder_for(out: Path, speed: float) -> Path:
    """Where a book's Chapter files for one speed live. The single spelling of that rule."""
    return ReadingSpeed.parse(speed).folder_for(Path(out))
