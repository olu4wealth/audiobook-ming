# ADR 0001 — Ming is an out-of-tree Folivox provider

- Status: accepted
- Date: 2026-11-27

## Context

Folivox already does what this project needs: EPUB/PDF/TXT readers, sentence-level chunking, per-fragment
takes with a resumable journal, markup with a narrator plus 15 speakers, chapter assembly and a chaptered
M4B, a studio, and a provider registry. Rewriting it would be a second product with none of its testing.

It has no Ming engine, and it is not ours to change (we do not own the upstream repository).

Two hard incompatibilities make "just add a class to the Folivox tree" impractical anyway:

- Folivox pins `transformers==4.51.3`; Ming-3.0-tts pins `transformers==4.46.3` and ships its own model
  code (`ming_tts`), not a Hub `transformers` architecture.
- Folivox's engine catalogue, weight verification and `folivox engines install` are keyed on *its* catalog
  entries; Ming would need a new entry, a pinned revision and checksums upstream, per release.

## Decision

Ship Ming as a separate installable package, `folivox-ming`, that registers itself into Folivox through the
public `folivox.providers` entry-point group:

```toml
[project.entry-points."folivox.providers"]
ming = "folivox_ming:register"      # → ENGINES.register("ming", "folivox_ming.engine:MingEngine", …)
```

The engine lives in its **own** environment (the Engine environment) and is driven as a Worker over JSON
lines, the same way Folivox drives its Fish engines: the model is imported by a child process, never by the
Folivox interpreter, so its torch and `transformers` versions cannot collide with Folivox's.

## What of Folivox this package imports

Folivox core is never modified. The original decision named only `TTSEngine`, `ENGINES`, `Voice` and `memory`.
Assembly and the `render` command later needed more of Folivox's own machinery, and ADR 0002 requires it: a
speed change must reuse Folivox's Takes and chapter files rather than re-deriving them. The surfaces actually
used, all public modules rather than `folivox.tts.*` private classes:

| Surface | Used for |
|---|---|
| `folivox.tts.base` — `TTSEngine`, `SynthTimeout`, `synth_timeout` | the engine contract and the per-fragment deadline |
| `folivox.tts.voice` — `Voice` | the Narrator/character voice a Fragment is read in |
| `folivox.tts` — `ENGINES` | registering `ming` |
| `folivox.memory` — `release` | giving GPU memory back on `close()` |
| `folivox.voices` — `find`, `default_for`, `all_voices` | resolving a catalog voice id or a recording path |
| `folivox.pipeline` — `Events`, `RenderOptions`, `render` | running the render; our `render` command wraps it |
| `folivox.readers` — `read_book` | reading the Book |
| `folivox.markup` — `find` | discovering the Book's Cast beside it |
| `folivox.journal` — `Journal` | reading the render's Chapters, Takes and metadata |
| `folivox.ui` — `ui_token`; `folivox.ui.app` — `create_app` | the studio on a remote host (`folivox_ming.serve`): Folivox exposes no `--host`, and `create_app(port=None)` is its own switch to accept a non-loopback `Host` |
| `folivox.audio` — `audio_seconds` | measuring assembled audio |
| `folivox.audio.assemble` — `BookMeta`, `ChapterAudio`, `build_chapter`, `run`, `write_m4b` | Assembly |

**One undocumented write.** Assembly records its per-speed cache as a journal meta key,
`ming_assembly_<chapter>`, holding the chapter signature, the speed and the output size. That is our own key in
Folivox's key/value table — it does not shadow or reinterpret any `chapter_sig_*` / `chapter_dur_*` key Folivox
writes. The alternative (a sidecar file beside the journal) was rejected: it would split one chapter's state
across two stores and can go stale independently.

**One undocumented read.** The chapter signature stored in that record is Folivox's own
`chapter_sig_<chapter>`, read back from the journal rather than recomputed. Folivox computes that digest inline
in `pipeline.assemble` and exposes no helper; copying the formula would make our cache key silently stop
matching after an upstream change, so Assembly reads the recorded key instead. A Chapter that Folivox never
assembled has no such key, and its stretched file is rebuilt rather than trusted.

## Consequences

- `pip install git+https://github.com/<user>/audiobook-ming` next to Folivox is the whole integration; a
  Folivox upgrade is a reinstall, not a merge.
- Ming can pin whatever torch/`transformers` it wants, and can be swapped for `tiny` later without touching
  Folivox.
- The provider owns what Folivox's catalogue would have given it: installing the weights (Hugging Face),
  creating the environment, the readiness check and the "install it first" error message. One interface answers
  readiness for the engine, `--check` and `status`, over the paths the engine was given to load from.
- A crash or an OOM kill inside Ming is a Worker death with a readable message, not a dead audiobook render.
- **Cost of the wider surface:** this package tracks Folivox's internals, so an upstream rename in
  `pipeline` / `journal` / `audio.assemble` is a breaking change for us. Nothing outside the named table is
  copied: Assembly reads Folivox's recorded `chapter_sig_<n>` rather than reproducing the formula, so a change
  there surfaces as a cache miss, not a silent re-encode. The rest fail loudly at import.
- Cost: `folivox engines …` does not list Ming; the Ming install command carries that job
  (`python -m folivox_ming.install`).
