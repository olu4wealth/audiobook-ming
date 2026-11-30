## Agent skills

### Issue tracker

Issues and specs live as GitHub issues on `olu4wealth/audiobook-ming`, managed with the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five canonical roles: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Checks

`pip install -e ".[dev]"`, then `ruff check .` and `python -m pytest -q`. CI (`.github/workflows/ci.yml`) runs both on 3.10 and 3.12.

### Host and environment

Two things the environment cannot tell you until a call fails:

- **Folivox is the host, not a dependency** (ADR 0001). The suite imports it, so install it before running anything: `pip install "git+https://github.com/vatavale/folivox@943bd20966da015c7b16f51eabe137c39af3fd86"`. The pin matters — upstream moves fast and its API has changed within weeks.
- **The default shell is `cmd.exe`**, where `head`, `tail`, `du` and `grep` do not exist. Use the `powershell` tool for pipelines, and read/write non-ASCII with `[IO.File]::ReadAllText($p, [Text.Encoding]::UTF8)` — piping through `Get-Content` re-encodes as cp1252 and corrupts em dashes and CJK.

