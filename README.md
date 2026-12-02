# folivox-ming

Ming-3.0-tts as a speech engine for [Folivox](https://github.com/vatavale/folivox) audiobooks.

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/olu4wealth/audiobook-ming/blob/main/notebooks/quickstart.ipynb)
[![Open in Kaggle](https://kaggle.com/static/images/open-in-kaggle.svg)](https://www.kaggle.com/code/femiaboderin/folivox-ming-quickstart-t4)

A plugin, not a fork. Folivox handles parsing, chunking, the resumable journal and M4B assembly; this repo adds
the `ming` engine through its provider registry ([ADR 0001](docs/adr/0001-ming-as-out-of-tree-provider.md)).

## Install

Needs a CUDA GPU and `ffmpeg` on PATH.

**No GPU of your own?** Open [the notebook](notebooks/quickstart.ipynb) on Colab or Kaggle (badges above) — both
give you a free T4. On Colab it starts the studio in a background child process, so you can download a finished
chapter while the rest of the book is still rendering. On Kaggle there is no reachable port: it renders in the
foreground and saves the result to the session's Output. Setup, limits and resume: [docs/hosted.md](docs/hosted.md).

> The Colab studio listens on `0.0.0.0` with Folivox's Host check off so the notebook's port proxy can reach it;
> access still needs the printed token. Personal use — treat the URL as a secret.

```bash
pip install git+https://github.com/vatavale/folivox
pip install git+https://github.com/olu4wealth/audiobook-ming
python -m folivox_ming.install     # ~3 GB checkpoint + private env
folivox providers                  # `ming` should be listed
```

The machine you install from doesn't need the GPU — only the render does. `python -m folivox_ming.install --check`
says what's missing, or that a complete install is not at the pinned revision.

Built against Folivox `943bd20` (`0.1.0.366`). Upstream moves fast, so if an argument misbehaves check
`folivox --version` before filing a bug.

## Render

```bash
folivox markup speaker book.epub 1 --name Anna --voice en-anna-simon   # optional: a second voice
python -m folivox_ming render book.epub --out out/book.m4b --voice en-kalynda --speed 1.1
```

Writes `out/book.m4b` plus one file per chapter in `out/book.chapters/speed-1.1/`. Re-running at another
`--speed` reuses every Take — seconds, not a re-render, because speed is applied at assembly and never touches
the model. Outside 0.85–1.15 it warns; the stretch gets audible.

```
--lang --chapters --depth --preview --out --mp3 --work-dir --speed --bitrate --device --cover
--voice --voice-text --markup --no-markup --qa --no-qa --qa-level --takes
--title --author --narrator --series --series-number --year --description
--pronounce --max-chars
```

Every flag is one Folivox render setting, so this command is not a cut-down version of `folivox render`.
`--chapters 1-3,5` renders part of a book; `--preview 600` reads the first 600 characters of each Chapter for a
quick listen; `--mp3` fills `--out` with one MP3 per Chapter instead of writing a single M4B; `--qa/--no-qa` and
`--qa-level` trade retakes against speed. `--cover none` writes no cover.

`--voice` takes a catalog id (`folivox voices`) or your own WAV/FLAC. A file needs its transcript, via
`--voice-text "…"` or a `.txt` beside it. `.markup.json` beside the book is picked up automatically.

A stopped render resumes — run the same command again.

Peak VRAM sits around 3.3 GB on a T4. Numbers and dates are read as written unless `pynini` is in the engine
env; it has no universal wheel (`conda install -c conda-forge pynini==2.1.6`).

## Layout

| Path | |
|---|---|
| `engine.py` | `MingEngine` + worker client |
| `worker.py` | model process: JSON lines over pipes |
| `install.py` | environment and checkpoint |
| `assemble.py` | speed stretch, chaptered M4B |
| `cli.py` | the `render` command |
| `docs/adr/` | why it's shaped this way |
