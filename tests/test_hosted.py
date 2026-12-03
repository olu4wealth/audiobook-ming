"""The hosted launcher contract.

The notebook runs on a free GPU from the repository, so two artefacts outside it have to stay true:

- `kernel-metadata.json`, the Kaggle copy CI publishes. It is public *code only* — viewers run their own
  copies on their own quota, and nothing here lets a stranger use the owner's account.
- `.github/workflows/kaggle.yml`, which pushes that copy and refuses to execute it by default, so no token or
  rendered Output ever lands in a public version.
"""

from __future__ import annotations

import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
METADATA = ROOT / "kernel-metadata.json"
WORKFLOW = ROOT / ".github" / "workflows" / "kaggle.yml"


def test_the_kaggle_kernel_is_public_and_code_only():
    meta = json.loads(METADATA.read_text(encoding="utf-8"))

    assert meta["id"] == "femiaboderin/folivox-ming-quickstart-t4"
    assert meta["is_private"] is False, "a private kernel cannot be launched from the repository"
    assert meta["enable_internet"] is True, "the notebook installs from git and Hugging Face"
    assert meta["machine_shape"] == "NvidiaTeslaT4", "the free GPU the notebook is written for"
    assert (ROOT / meta["code_file"]).is_file(), "code_file must point at the notebook"


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def test_the_published_url_matches_the_metadata():
    """Kaggle derives the URL slug from the title, so the id and every link must agree with it."""
    meta = json.loads(METADATA.read_text(encoding="utf-8"))
    url = f"kaggle.com/code/{meta['id']}"

    assert meta["id"].split("/")[1] == _slug(meta["title"]), (
        "Kaggle builds the slug from the title; the id must use the same slug")

    for path in (ROOT / "README.md", ROOT / "docs" / "hosted.md"):
        assert url in path.read_text(encoding="utf-8"), f"{path.name} does not link the published kernel"


def test_the_workflow_pushes_without_executing_by_default():
    """A public version that never ran cannot leak a token or an Output, and spends no GPU quota."""
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "workflow_dispatch" in text, "the owner triggers the publish by hand"
    assert "release:" in text and "published" in text, "a release should publish too"
    assert "kaggle kernels push -p . --no-run" in text, "the default push must be code only"
    assert 'if [ "$RUN" = "true" ]' in text, "a dispatch can opt into an executed run"
    assert "secrets.KAGGLE_API_TOKEN" in text, "the push needs the Kaggle token from repository secrets"


def test_a_notebook_change_is_pushed_without_anyone_remembering():
    """Kaggle keeps its own copy, so a notebook change that is never pushed leaves it serving an older one.

    That is not hypothetical: the package moved on for two days and Kaggle stayed at an older version, because
    the workflow only ran by hand or on a release. A push must carry a notebook change over.
    """
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "push:" in text, "a notebook change must not wait for someone to dispatch the workflow"
    assert re.search(r"branches:\s*\[main\]", text), "only main publishes"
    assert "notebooks/**" in text, "the notebook itself must trigger the push"


def test_publishing_verifies_what_kaggle_is_serving(tmp_path):
    """A push reports success and then nothing notices a deleted, renamed or stale kernel.

    That is how the published kernel was deleted without the repository knowing. The workflow must pull the
    published copy back and fail when it is not this notebook.
    """
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "scripts/kaggle_kernel.py check" in text, "the publish must be verified, not fire-and-forget"
    assert "exit 1" in text, "a mismatch must fail the job"


def test_the_workflow_does_not_push_for_unrelated_commits():
    """Every push spends a Kaggle version; a change to the engine does not make the notebook stale."""
    text = WORKFLOW.read_text(encoding="utf-8")

    assert re.search(r"paths:\s*\n(\s*-\s*\"[^\"]+\"\n)+", text), "the push trigger must be path-filtered"
    assert "src/**" not in text, "source changes alone do not need a new Kaggle version"


def test_the_workflow_skips_cleanly_without_credentials():
    """A fork has no secrets; a red job there teaches the wrong lesson."""
    text = WORKFLOW.read_text(encoding="utf-8")

    assert 'if [ -z "$KAGGLE_API_TOKEN" ]' in text, "the guard must test the credential, not just be a comment"
    assert "exit 0" in text, "missing credentials must skip the job, not fail it"
