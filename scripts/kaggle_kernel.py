"""Publish the notebook to Kaggle, and check that Kaggle is actually serving it.

The push alone is fire-and-forget: it reports success, and then nothing notices if the kernel is later
deleted, renamed, or left behind by a push that never ran. That is not hypothetical — the published kernel
was deleted and the repository could not tell, because `kaggle.yml` only ever ran when a person dispatched it.

So a publish is two steps: push, then verify by pulling the published notebook back and comparing its cells
with the repository's. A check that fails means Kaggle is serving something else, and the workflow re-pushes.

    python scripts/kaggle_kernel.py check      # exit 0 when Kaggle serves this notebook, 1 otherwise
    python scripts/kaggle_kernel.py publish    # push the repository's copy
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
METADATA = ROOT / "kernel-metadata.json"


def kernel_id(metadata: Path = METADATA) -> str:
    """``owner/kernel-name`` as Kaggle knows it, from the repository's metadata."""
    return json.loads(metadata.read_text(encoding="utf-8"))["id"]


def notebook_sources(path: Path) -> list[tuple[str, str]]:
    """The notebook's cells as ``(cell_type, source)``, in order.

    Compared instead of the raw file: Kaggle rewrites cell ids and execution metadata when it stores a version,
    so a byte comparison would report drift that nobody caused. The cells and their text are what a reader sees.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [(cell["cell_type"], "".join(cell["source"])) for cell in data["cells"]]


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")  # noqa: S603


def published_sources(kernel: str, pull: Path) -> list[tuple[str, str]] | None:
    """What Kaggle currently serves, or None when it will not hand the kernel back.

    Deliberately does not use ``kaggle kernels status``: that reports a kernel's *run session*, so it says
    nothing about whether the published notebook exists, and it answers for a kernel that was never executed.
    Pulling is the honest test — a deleted or renamed kernel cannot be fetched.
    """
    # No `-w`: it means "download to the current working path" and silently overrides `-p`, so the notebook
    # would land in the repository root instead of the throwaway folder and the comparison would find nothing.
    fetched = _run(["kaggle", "kernels", "pull", kernel, "-p", str(pull)])
    if fetched.returncode != 0:
        # Say why. A check that only prints "not published" cannot distinguish a deleted kernel from a
        # credential, a slug or a rate-limit problem, and sends the reader after the wrong thing.
        print(f"kaggle kernels pull {kernel} failed (exit {fetched.returncode}):")
        print((fetched.stderr or fetched.stdout).strip()[-2000:])
        return None
    candidates = sorted(pull.rglob("*.ipynb"))
    return notebook_sources(candidates[0]) if candidates else None


def check(kernel: str, notebook: Path = ROOT / "notebooks" / "quickstart.ipynb") -> int:
    """0 when the published notebook matches the repository's, 1 when it is missing or differs."""
    with tempfile.TemporaryDirectory(prefix="kaggle-kernel-") as tmp:
        served = published_sources(kernel, Path(tmp))

    if served is None:
        print(f"{kernel}: Kaggle would not hand this notebook back")
        return 1
    if served != notebook_sources(notebook):
        print(f"{kernel}: the published notebook differs from {notebook.relative_to(ROOT)}")
        return 1
    print(f"{kernel}: published and current")
    return 0


def publish() -> int:
    """Push the repository's copy of the notebook, unexecuted."""
    pushed = _run(["kaggle", "kernels", "push", "-p", str(ROOT), "--no-run"])
    print(pushed.stdout.strip() or pushed.stderr.strip())
    return 0 if pushed.returncode == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kaggle_kernel", description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["check", "publish"])
    parser.add_argument("--kernel", default=None, help="owner/kernel-name (default: kernel-metadata.json)")
    args = parser.parse_args(argv)
    kernel = args.kernel or kernel_id()
    return check(kernel) if args.command == "check" else publish()


if __name__ == "__main__":
    raise SystemExit(main())
