# folivox-ming

Ming-3.0-tts as a speech engine for [Folivox](https://github.com/vatavale/folivox) audiobooks.

Folivox already reads EPUB/PDF/TXT, chunks the text, caches one take per fragment, keeps a resumable
journal, casts a narrator plus characters through its markup, and assembles a chaptered M4B. This package
adds only the missing piece: the engine. It is not a fork — it registers `ming` into Folivox's provider
registry (see [ADR 0001](docs/adr/0001-ming-as-out-of-tree-provider.md)).

## Install

```bash
pip install git+https://github.com/vatavale/folivox          # the host tool
pip install git+https://github.com/olu4wealth/audiobook-ming # this engine
python -m folivox_ming.install                               # ~3 GB checkpoint + private environment
folivox providers                                            # `ming` is listed now
```

Folivox moves fast — markup/Cast support and `RenderOptions` fields have changed within weeks — so the engine
was built and tested against one commit, `943bd20`. If `markup` or a render argument misbehaves, check
`folivox --version` against the version the smoke test ran on (`0.1.0.366`).

The engine repository stayed private until a real GPU render passed; that run has since passed (see
[docs/smoke-test.md](docs/smoke-test.md)) and the repository is public, so the install above works as written.

The model runs in its own environment (`transformers==4.46.3`, its own torch), not Folivox's: the two cannot
share one. `python -m folivox_ming.install --check` says what is in place.

Ming-3.0-tts-0.5b needs a CUDA GPU (2.8 GB of weights, comfortable on a 16 GB card). There is no CPU path at
all: the model asserts `Torch not compiled with CUDA enabled` before it synthesises anything. The install
itself runs on a CPU-only machine — only the render needs the GPU. The model path is proven: a Tesla T4 render
(15.3 GB card, 3.3 GB peak) produced a chaptered M4B in 64 s with the model loading in 17 s, and a second pass
of the same Book at speed 1.1 took **2 s** without re-synthesising a single Take. See
[docs/smoke-test.md](docs/smoke-test.md).

Ming's FST text normalizer needs `pynini`, which has no universal wheel; when it is missing the engine turns
normalization off and reads numbers, dates and units as written rather than failing. Install it in the Engine
environment (`conda install -c conda-forge pynini==2.1.6`) if you want normalized speech.

## Render

```bash
folivox markup speaker book.epub 1 --name Anna --voice en-anna-simon   # a Cast, saved as book.markup.json
python -m folivox_ming render book.epub --out out/book.m4b --voice en-kalynda --speed 1.1
```

That one command renders with Ming through Folivox (plan, journal, Takes, resume — all Folivox's) and then
assembles the result: one file per chapter under `out/book.chapters/speed-1.1/`, plus the chaptered
`out/book.m4b`. Chapter files are cached per speed, so re-running with a different `--speed` reuses every
Take and costs seconds.

`--voice` takes a catalog id (`folivox voices`) or a path to your own WAV/FLAC. A file needs the words it says:
pass `--voice-text "…"`, or leave a `.txt` of the same name beside it. Ming clones the voice from the recording
and its transcript together, so a sample with no transcript is refused rather than guessed at.

`render` takes only the flags below; it does not forward Folivox's own. For `--chapters`, `--preview`,
`--depth`, `--max-chars` or `--expression-tags`, use Folivox's command directly — `folivox render --tts ming
book.epub --chapters 1-3 --preview 500`. `folivox markup --help` covers the rest of the markup tooling
(`export`, `import`, `check`, `speakers`, `auto`).

```
--out --work-dir --speed --device --voice --voice-text --markup --no-markup --bitrate
```

Resuming is Folivox's: a stopped render continues when you run the same command again. Voices are the bundled
LibriVox readers or your own recording plus transcript — the engine clones whatever reference the markup names,
one voice per speaker. `.markup.json` beside the book is picked up automatically; `--no-markup` ignores it.

Reading speed is **not** passed to Folivox (`--speed` only re-keys takes, and this model has no speed
parameter). It is applied at assembly with `atempo`, so changing it never re-synthesises anything — see
[ADR 0002](docs/adr/0002-speed-applied-at-assembly.md). `--speed` outside 0.85–1.15 warns, because the
stretch starts to be audible. A stopped or crashed render resumes: run the same command again.

## Layout

| Path | What it is |
|---|---|
| `src/folivox_ming/engine.py` | `MingEngine` (Folivox `TTSEngine`) + worker client |
| `src/folivox_ming/worker.py` | the model process: JSON lines in, JSON lines out |
| `src/folivox_ming/install.py` | environment, checkpoint, `--check` |
| `src/folivox_ming/assemble.py` | Assembly: stretch chapters to a reading speed, write the chaptered M4B |
| `src/folivox_ming/cli.py` | `python -m folivox_ming render`: render, then assemble |
| `GLOSSARY.md` | the words this project and Folivox share |
| `docs/adr/` | the decisions behind the shape of it |
