# folivox-ming

Ming-3.0-tts as a speech engine for [Folivox](https://github.com/vatavale/folivox) audiobooks.

A plugin, not a fork. Folivox handles parsing, chunking, the resumable journal and M4B assembly; this repo adds
the `ming` engine through its provider registry ([ADR 0001](docs/adr/0001-ming-as-out-of-tree-provider.md)).

## Install

Needs a CUDA GPU and `ffmpeg` on PATH.

```bash
pip install git+https://github.com/vatavale/folivox
pip install git+https://github.com/olu4wealth/audiobook-ming
python -m folivox_ming.install     # ~3 GB checkpoint + private env
folivox providers                  # `ming` should be listed
```

The machine you install from doesn't need the GPU — only the render does. `python -m folivox_ming.install --check`
says what's missing.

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
--out --work-dir --speed --device --voice --voice-text --markup --no-markup --bitrate
```

`--voice` takes a catalog id (`folivox voices`) or your own WAV/FLAC. A file needs its transcript, via
`--voice-text "…"` or a `.txt` beside it. `.markup.json` beside the book is picked up automatically.

This command does not forward Folivox's flags. For `--chapters`, `--preview` or `--depth`, call
`folivox render --tts ming …` directly.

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
