## Agent skills

### Issue tracker

Issues and specs live as GitHub issues on `olu4wealth/audiobook-ming`, managed with the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five canonical roles: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Review standards

Judgement rules for the review axis. See `docs/agents/review.md`.

### Hosted runners and Folivox internals

Colab/Kaggle launch, limits and the smoke checklist: `docs/hosted.md`. Folivox's hard-coded engine list, provider
resolution, studio data paths and the guards the notebook adapter relaxes: `docs/folivox-internals.md`.

### Checks

`pip install -e ".[dev]"`, then `ruff check .` and `python -m pytest -q`. CI (`.github/workflows/ci.yml`) runs both on 3.10 and 3.12.

### Host and environment

Three things the environment cannot tell you until a call fails:

- **Folivox is the host, not a dependency** (ADR 0001). The suite imports it, so install it before running anything: `pip install "git+https://github.com/vatavale/folivox@943bd20966da015c7b16f51eabe137c39af3fd86"`. The pin matters — upstream moves fast and its API has changed within weeks.
- **ffmpeg must be on PATH.** Not a Python package and not implied by `pyproject.toml`: Assembly's `atempo`, reference-voice conversion and M4B encoding all shell out to it. 33 tests fail with `FFmpegMissing` without it. Windows here has it; a bare Ubuntu runner needs `apt-get install ffmpeg`. Not strictly a shell quirk, though it fails the same way — a call, not a hint.
- **The default shell is `cmd.exe`**, where `head`, `tail`, `du` and `grep` do not exist. Use the `powershell` tool for pipelines, and read/write non-ASCII with `[IO.File]::ReadAllText($p, [Text.Encoding]::UTF8)` — piping through `Get-Content` re-encodes as cp1252 and corrupts em dashes and CJK.

