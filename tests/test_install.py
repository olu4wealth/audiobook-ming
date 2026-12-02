"""What a fresh host learns from `python -m folivox_ming.install --check`."""

from __future__ import annotations

import json

import pytest

from folivox_ming import install


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLIVOX_MING_HOME", str(tmp_path / "engines"))
    return tmp_path / "engines"


def _fabricate(*, ref: str = install.REF, weights: bool = True) -> None:
    (install.repo_dir()).mkdir(parents=True, exist_ok=True)
    (install.repo_dir() / "ming_tts.py").write_text("", encoding="utf-8")
    install.weights_dir().mkdir(parents=True, exist_ok=True)
    (install.weights_dir() / "config.json").write_text("{}", encoding="utf-8")
    if weights:
        (install.weights_dir() / "model.safetensors").write_bytes(b"")
    install.venv_python().parent.mkdir(parents=True, exist_ok=True)
    install.venv_python().write_text("", encoding="utf-8")
    (install.build_dir() / install.READY).write_text(json.dumps({"ref": ref}), encoding="utf-8")


def test_nothing_installed_names_every_missing_part(capsys):
    code = install.main(["--check"])
    out = capsys.readouterr().out

    assert code == 1
    assert "not installed" in out
    for part in ("environment", "inference code", "checkpoint"):
        assert part in out


def test_a_complete_install_reports_ready(capsys):
    _fabricate()

    code = install.main(["--check"])

    assert code == 0
    assert "is installed" in capsys.readouterr().out


def test_a_config_without_weights_is_not_a_checkpoint(capsys):
    """An interrupted download leaves config.json behind: that alone must never read as ready."""
    _fabricate(weights=False)

    assert install.is_ready() is False
    assert install.main(["--check"]) == 1
    assert "checkpoint" in capsys.readouterr().out


def test_a_complete_install_at_another_commit_loads_but_check_asks_for_a_reinstall(capsys):
    """Two questions, two answers: the parts are present (it loads), the pin is stale (--check fails).

    ``is_ready`` -- what the engine gates on -- is about loading. Reporting a reinstall is ``--check``'s job,
    which also requires the ready marker to name the committed REF.
    """
    _fabricate(ref="some-other-commit")

    assert install.is_ready() is True
    state = install.readiness()
    assert state.ok is True
    assert state.pinned is False
    assert install.main(["--check"]) == 1
    out = capsys.readouterr().out
    assert "is installed" in out
    assert "pinned revision" in out


def test_the_ref_is_a_commit_not_a_branch():
    """The ready marker records REF and --check compares against it, so a branch name would never be equal.

    It also has to be a commit git can fetch by SHA and check out: `git clone --branch` rejects one, which is
    why clone_repo uses fetch/detach.
    """
    assert len(install.REF) == 40, f"REF must be a full commit SHA, got {install.REF!r}"
    int(install.REF, 16)  # raises if it is not hexadecimal
    assert install.REF not in {"main", "master", "HEAD"}


def test_clone_repo_checks_out_the_pinned_commit(monkeypatch):
    """Every git call is captured, so the sequence can be asserted without touching the network."""
    calls: list[list[str]] = []
    monkeypatch.setattr(install, "_run", lambda cmd, what, log: calls.append(cmd))

    install.clone_repo(lambda _msg: None)

    flat = [" ".join(c) for c in calls]
    assert any("clone" in c and "--no-checkout" in c for c in flat)
    fetch = next(c for c in calls if "fetch" in c)
    assert install.REF in fetch, "the fetch must name the pinned commit, not a branch"
    checkout = next(c for c in calls if "checkout" in c)
    assert "FETCH_HEAD" in checkout, "the SHA lands in FETCH_HEAD; it cannot be given to --branch"
