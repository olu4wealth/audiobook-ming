# Folivox internals worth knowing

Folivox is the host, not a dependency (ADR 0001), installed from the pinned commit in `AGENTS.md`. It is not
vendored, so this file records the behaviour that cost a session to rediscover. Read it before changing the
studio path.

Find the source:

    python -c "import folivox, pathlib; print(pathlib.Path(folivox.__file__).parent)"

## The studio's engine list is hard-coded

`folivox/ui/app.py::tts_engines` builds `/api/tts/engines` from a literal list plus Folivox's Fish builds. It
never consults `ENGINES.providers()`, so a third-party provider cannot appear in step 3 of the studio.
`folivox_ming.serve` sets `FOLIVOX_TTS=ming`, which the render prefers for local engines.

## How the local engine is chosen

`folivox/config.py::provider(kind, cli_value)` returns, in order: the request's `cli_value`, `FOLIVOX_<KIND>`,
`[providers]` in `config.toml`. The studio's `engOptions()` sends no `tts` for a local engine, so the environment
variable or config is what selects it. A cloud engine picked in the UI sends `tts`, which is why it wins.

## Studio data and limits

`~/.local/share/folivox/ui` (via `platformdirs` on Linux/Colab) holds:

- `uploads/<sha12>/<file>` — uploaded books, keyed by content hash;
- `previews/<id>/preview.m4b` — previews, played in the browser and never written to the output folder;
- `books/`, `markup/`, `covers/` — library metadata.

Uploads accept FB2, EPUB, DOCX, PDF, TXT and ZIP; `MAX_UPLOAD` is 200 MB.

## The guards the notebook adapter relaxes

`folivox/ui/app.py::check` rejects a browser `Origin` that differs from `Host`, and any `/api/` request whose
`Sec-Fetch-Site` is `cross-site`; the session cookie is `SameSite=Strict`. A notebook iframe is a cross-site
context, so `folivox_ming.serve --notebook-proxy` drops those two headers and rewrites the cookie to
`SameSite=None; Secure`. ADR 0003 records why that is opt-in.
