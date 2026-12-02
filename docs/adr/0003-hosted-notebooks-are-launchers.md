# ADR 0003 — Hosted notebooks are launchers; the Kaggle version is published unexecuted

- Status: accepted
- Date: 2026-12-01

## Context

A free T4 is the cheapest way to try this project, and both Colab and Kaggle offer one. The repository is the
source of truth, but the platforms do not agree on what "run it from GitHub" means:

- Colab opens a public repository notebook directly from a URL, with no clone. It opens a copy; saving back is
  an explicit action.
- Kaggle has no documented equivalent. Its UI import and its CLI both create a Kaggle-owned copy. Nothing keeps
  that copy tracking the repository.
- A public Kaggle version's code, logs and Output are visible to anyone. Executing a version spends the
  owner's GPU quota; opening one does not — a viewer's "Copy & Edit" runs on the viewer's account.

The notebook already installed this package from git at run time. What was missing was a supported way to
publish and launch it, and a decision about the studio on a host where no port is reachable.

## Decision

1. **The notebook is a Launcher, not a second pipeline.** It installs `folivox-ming` at `REPO_REF` and runs the
   same engine and render the CLI uses. GitHub stays the source of truth.
2. **Colab** opens it through the `/github/` URL. The studio starts there — a background child process reached
   through Colab's port proxy, token in the URL — with optional Drive persistence for `out/` and the work
   folder. The Engine environment stays on the session disk.
3. **Kaggle** gets a repository-owned `kernel-metadata.json` and a GitHub Action that publishes it with
   `--no-run` by default. The public version is code only: it cannot leak a token or an Output, and it spends
   no GPU quota. The owner can dispatch an executed run explicitly.
4. **~~No studio, no tunnel on Kaggle.~~ Superseded by [ADR 0004](0004-kaggle-studio-through-a-tunnel.md).**
   Nothing outside the session can reach the port — that remains true — so the studio is reached through an
   on-demand tunnel the user starts. The Kaggle path still renders in the foreground to `/kaggle/working`, which
   Kaggle saves with the version, as the fallback when no tunnel is open.
5. **No undocumented launch endpoint.** The Kaggle link points at the notebook's stable page. The
   `kernels/welcome?src=` endpoint used by third-party badges is not contractual and is not built on.

## Consequences

- A public version exposes nothing sensitive and costs the owner nothing. Viewers run their own copies on
  their own quota.
- Publishing is explicit (`workflow_dispatch` or a release), so GPU quota is spent only when asked.
- The first successful push creates the Kaggle notebook; until then the stable link 404s. The repository needs
  `KAGGLE_USERNAME` and `KAGGLE_KEY` (or `KAGGLE_API_TOKEN`) secrets.
- Importing by hand still works and still makes a divergent copy. The repository cannot update it; work done
  only on Kaggle is not in git.
- Cross-session resume is manual: copy the work folder to Drive, or attach a previous Output as input and let
  the restore cell copy it to the writable disk. There is no orchestration.
- Colab's port proxy is undocumented and has broken in production before, and its window helper is deprecated.
  The studio therefore runs in the embedded iframe with `--notebook-proxy`, which drops the
  `Origin`/`Sec-Fetch-Site` headers and relaxes the session cookie; the token remains the gate. That weakens
  Folivox's CSRF protection, so it is opt-in and only for a trusted notebook proxy. If the proxy fails, the
  studio fails with it; the render path is unaffected.
- The Kaggle kernel is a published artefact of the repository and must be re-pushed when the notebook changes.
  `tests/test_hosted.py` keeps the metadata and workflow honest.
- Folivox's studio never lists a third-party engine: its `/api/tts/engines` is a hard-coded table.
  `folivox_ming.serve` sets `FOLIVOX_TTS=ming` by default, which Folivox's render prefers for local engines; the
  dropdown still reads CosyVoice 3. Picking a cloud engine in the dropdown overrides it, because that request
  carries its own `tts`.
