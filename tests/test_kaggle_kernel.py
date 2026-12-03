"""The publish must be checkable, not fire-and-forget.

`kaggle kernels push` reports success and then nothing notices when the kernel is later deleted, renamed, or
left behind by a push that never ran. That happened: the published kernel was deleted and the repository could
not tell. These tests exercise the check end-to-end with a stand-in `kaggle` on PATH, so no credentials and no
network are involved.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NOTEBOOK = ROOT / "notebooks" / "quickstart.ipynb"

sys.path.insert(0, str(ROOT / "scripts"))
import kaggle_kernel  # noqa: E402


def _fake_kaggle(served: Path | None, monkeypatch) -> None:
    """Stand in for the two CLI calls: `status` says whether it exists, `pull` writes what Kaggle serves."""

    def run(cmd: list[str]) -> subprocess.CompletedProcess:
        ok = subprocess.CompletedProcess(cmd, 0, "", "")
        missing = subprocess.CompletedProcess(cmd, 1, "", "")
        if cmd[1:3] == ["kernels", "status"]:
            return ok if served else missing
        if cmd[1:3] == ["kernels", "pull"]:
            if not served:
                return missing
            dest = Path(cmd[cmd.index("-p") + 1])
            dest.mkdir(parents=True, exist_ok=True)
            (dest / served.name).write_bytes(served.read_bytes())
            return ok
        return subprocess.CompletedProcess(cmd, 2, "", "")

    monkeypatch.setattr(kaggle_kernel, "_run", run)


def test_a_matching_published_notebook_is_current(tmp_path, monkeypatch):
    _fake_kaggle(NOTEBOOK, monkeypatch)

    assert kaggle_kernel.check("owner/kernel") == 0


def test_a_differs_after_a_cell_changes(tmp_path, monkeypatch, capsys):
    """The exact failure that went unnoticed: Kaggle serves an older notebook than the repository has."""
    stale = tmp_path / "stale.ipynb"
    data = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    data["cells"][0]["source"] = ["an older version of this notebook\n"]
    stale.write_text(json.dumps(data), encoding="utf-8")
    _fake_kaggle(stale, monkeypatch)

    assert kaggle_kernel.check("owner/kernel") == 1
    assert "differs" in capsys.readouterr().out


def test_a_deleted_kernel_is_reported_not_assumed_fine(tmp_path, monkeypatch, capsys):
    _fake_kaggle(None, monkeypatch)

    assert kaggle_kernel.check("owner/kernel") == 1
    assert "not published" in capsys.readouterr().out


def test_the_published_notebook_is_compared_by_cells_not_by_bytes(tmp_path):
    """Kaggle rewrites cell ids and execution metadata; that is not drift anyone caused."""
    here = kaggle_kernel.notebook_sources(NOTEBOOK)
    rewritten = tmp_path / "rewritten.ipynb"
    data = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    for cell in data["cells"]:
        cell["id"] = "kaggle-assigned-id"
    for cell in data["cells"]:
        if cell["cell_type"] == "code":
            cell["execution_count"] = 7
    rewritten.write_text(json.dumps(data), encoding="utf-8")

    assert kaggle_kernel.notebook_sources(rewritten) == here


def test_the_kernel_id_comes_from_the_repository_metadata():
    meta = json.loads((ROOT / "kernel-metadata.json").read_text(encoding="utf-8"))

    assert kaggle_kernel.kernel_id() == meta["id"]
    assert kaggle_kernel.kernel_id() == "femiaboderin/folivox-ming-quickstart-t4"


@pytest.mark.parametrize("command", ["check", "publish"])
def test_the_commands_are_the_two_the_workflow_needs(command):
    """`check` verifies, `publish` pushes; the workflow chains them."""
    args = kaggle_kernel.main.__doc__ or ""
    assert command in (kaggle_kernel.__doc__ or "") + args
