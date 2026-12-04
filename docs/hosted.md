# Running on a hosted GPU

The notebook, [`notebooks/quickstart.ipynb`](../notebooks/quickstart.ipynb), is a **Launcher**: it installs
this package into a fresh session and runs the same engine and render the CLI uses. Nothing about the render is
different on a hosted GPU; only where the files live and how you reach them.

- **Colab** — [open the notebook](https://colab.research.google.com/github/olu4wealth/audiobook-ming/blob/main/notebooks/quickstart.ipynb).
  No clone. It opens a copy; save to GitHub explicitly if you change it.
- **Kaggle** — [the published Kaggle Kernel](https://www.kaggle.com/code/femiaboderin/folivox-ming-quickstart-t4).
  `Copy & Edit` gives you your own version; it runs on your account and your quota.

Both give a free T4. Neither tracks the repository after it opens: the copy you run is yours.

## Colab

Run the cells top to bottom. **Section 4 draws the render panel inside the notebook** — no server, no tunnel,
nothing that expires — and that is the same on both platforms. Section 5 is the studio, for the editor the panel
does not have.

## The render panel (the default)

`folivox_ming.widgets.studio(ROOT)` — or the notebook cell that inlines it — draws a form in the page: an
**Upload a Book** button, the Narrator, Chapters, MP3 or one M4B, QA, reading speed, a 30-second preview,
progress, and the finished audio. Uploaded Books land in `books/` under the session root, and the dropdown beside
the button lists everything already there. It runs in the kernel, so none of the studio's hosted-host problems
exist — there is no port to tunnel, no token, and no URL to expire.

`folivox_ming.widgets` holds the tested core of that panel — Book discovery, the Chapter range spec, the command
it builds, and a streaming subprocess handle — because a notebook cannot import a package the kernel does not
have, and the cell inlines the same code.

It is deliberately smaller than the studio: no span editor, no LLM cast analysis, no flagged-take review. For
those, use the studio in section 5.

### Getting the finished audiobook out

- **Colab** downloads it automatically when the render finishes — `google.colab.files.download`, no clicking.
- **Kaggle, watching it:** the panel prints the file's path and size; the Output tab appears once a version is
  committed. But an *interactive* session ends when the browser goes quiet, so this path needs company.
- **Kaggle, unattended (recommended):** set `HEADLESS_BOOK` in section 4c, then **Save & Run All (Commit)**.
  Kaggle replays the notebook in a fresh background container, keeps going after you close the tab, and saves
  `/kaggle/working` with the version. Come back later and download from Output. A Book uploaded with the panel's
  button does not survive into that run — the container starts empty, so point `HEADLESS_BOOK` at a path from a
  previous version's Output or an attached dataset.
- **Want it pushed while it renders?** The optional kgout cell (4b) syncs new files under the session root to a
  Google Drive folder. It is opt-in (a one-time Google Cloud OAuth setup, a token uploaded as a private Kaggle
  dataset) and it is configured to skip the Takes: `book.folivox/audio/` is hundreds of megabytes of
  intermediate audio, and Drive uploads flatten paths into filenames. See
  [kgout](https://github.com/vybhav72954/kgout).

## The studio (through a tunnel, for what the panel does not do)

**Colab.** Its port proxy is the way in. The studio runs with `--notebook-proxy`, because the panel is
cross-site to `colab.google`: that drops the `Origin`/`Sec-Fetch-Site` headers Colab's iframe adds and makes
Folivox's session cookie cross-site capable (`SameSite=None; Secure`). The token still guards every API call. The
adapter is off by default because it weakens Folivox's CSRF protection; it is for a trusted notebook proxy only.
The studio binds loopback everywhere except Colab, whose cell asks for `--host 0.0.0.0` explicitly.

Folivox's studio lists engines from a hard-coded table, so Ming is not in step 3. `folivox_ming.serve` sets
`FOLIVOX_TTS=ming` by default; Folivox's render prefers that for local engines, so the dropdown still reads
CosyVoice 3 — leave it. Choosing a cloud engine there overrides it, because that request carries its own `tts`.

To keep work across sessions, run the optional Drive cell. It copies `out/` and the work folder (the Takes and
journal a render resumes from) to `MyDrive/audiobooks`. The ~3 GB Engine environment is reinstalled instead — it
is cheap to fetch and slow to keep on Drive. The restore cell copies the work folder back.

The studio listens on `0.0.0.0` on Colab with Folivox's Host check disabled, because that is the only way the
port proxy reaches it. Access still needs the token; treat the URL as a secret and do not leave a session
unattended.

## Kaggle

There is no port proxy, so the studio is reached through a tunnel you start yourself — section 5. It starts
`cloudflared` against loopback and prints a public URL; run it only when you want the studio, because nothing
else depends on it. **Section 4 is the panel and needs none of this.**

The tunnel forwards to loopback and records its public URL; the studio is started with `--public-url` that same
address. This matters more than it looks. Folivox's CSRF guard refuses a request whose browser `Origin` is not
the server's `Host` — and a page loads without an `Origin`, so **only the first upload fails** if the two are
told apart. Rewriting `Host` at the tunnel appears to fix the guard and actually breaks every upload; passing the
public URL is what makes `Origin` and `Host` agree, with the guard still on.

Three things to hold onto:

- **Set `STUDIO_VISITORS`.** Quick tunnels can now demand Cloudflare's email + one-time PIN, and
  `--allowed-mail` is what enables it. Without it, a quick tunnel asks *every* visitor for a PIN, which is worse
  than no lock at all. A visitor who reaches the studio still needs its token.
- **The URL expires.** A quick tunnel dies when the 20-minute idle cap hits or the session ends, and then the
  hostname stops resolving — the browser says the site cannot be reached. Run the tunnel cell again, then stop
  the studio and re-run it with the new URL. A render in progress does not depend on the tunnel. A stable name
  needs a named Cloudflare tunnel (a domain) or `ssh -R` to a host you own; both are free, neither is required.

Stop it with the stop cell when you are done: closing the browser tab does not stop the tunnel.

## When the studio says the server crashed

That message — *"the server stopped responding mid-job"* — is not a diagnosis. The page emits it when two
polling requests in a row fail, whatever the reason. Three things to check, in this order:

1. **`studio.log`** in the session root (`/kaggle/working/studio.log`). The studio writes its output there, so a
   real crash is recorded instead of guessed at.
2. **`<work>/render-process.log`.** Folivox runs the render in a child process and writes its output here. If the
   child died — CUDA, out of memory — this file says so, and the studio survives to report its exit code.
3. **The render was cut off at the session limit.** A Kaggle session is interrupted on the 20-minute idle timer
   unless something keeps it busy, and the render's progress does not count as your activity. Keep the browser
   tab polling while a long render runs.

Progress is never lost to this: the Takes are on disk, and pressing Render again resumes from them.

## Kaggle limits that matter

| Limit | Value |
|---|---|
| Session | 12 h (9 h TPU); 20 min idle ends an interactive session |
| Saved disk | 20 GB in `/kaggle/working`, saved with the version |
| Scratch outside `/kaggle/working` | not saved |
| Internet | on in a new interactive notebook; the pushed kernel sets `enable_internet: true` |
| Google Drive | not available |

To resume across sessions, attach a previous version's Output as input (it mounts read-only under
`/kaggle/input/<slug>`), then run the restore cell. It copies the Takes onto the writable disk; the render then
skips what it already has. Change `PREVIOUS_OUTPUT` in that cell if you attached the Output under another name.

The foreground render cell still works and is the fallback when no tunnel is open. Kaggle saves
`/kaggle/working` with the version, so a render started there survives the session.

The published version is **code only** (`--no-run`). Viewers open it and run their own copy on their own
quota. Executing a public version would publish the session's logs and Output; the workflow does not do that
unless you dispatch it with `run: true`.

## Publishing the Kaggle kernel

`kernel-metadata.json` at the repository root names the kernel, points `code_file` at the notebook, and sets
the T4 shape and internet. `.github/workflows/kaggle.yml` pushes it:

- triggers on a push to `main` that touches the notebook or `kernel-metadata.json`, on `workflow_dispatch`,
  and on a published release. A notebook change that is never re-pushed leaves Kaggle serving an older copy —
  that is not hypothetical, it happened while the package moved on for two days;
- skips cleanly when the repository has no Kaggle credentials, so a fork is not red;
- pushes with `--no-run` unless the dispatch input `run` is true;
- **then verifies the publish**, by pulling the published notebook back and comparing its cells with the
  repository's (`scripts/kaggle_kernel.py check`). A push reports success even when the kernel has since been
  deleted or renamed, so without this step nothing notices. It is also how you check by hand:

  ```bash
  python scripts/kaggle_kernel.py check     # exit 0: Kaggle serves this notebook
  ```

Add `KAGGLE_USERNAME` (`femiaboderin`) and `KAGGLE_KEY` — or `KAGGLE_API_TOKEN` — as repository secrets. The
first successful push creates the notebook; until then the link above 404s.

Pushing re-runs nothing: it saves a new version of the code, which is what a viewer opens.

**The Kaggle copy does not flow back to git.** It saves versions and past sessions there, so editing the
notebook on kaggle.com changes Kaggle's copy and not this repository. The rule that follows: edit here, push,
and let the workflow replace Kaggle's copy — an edit made only in the browser is overwritten by the next push
and is invisible to everyone who reads the repository.

## Importing by hand

If you would rather not wait for the workflow: Kaggle → **File → Import Notebook → Link** → paste
`https://github.com/olu4wealth/audiobook-ming/blob/main/notebooks/quickstart.ipynb`. That creates a copy you
own, as the workflow does; it just has no update path.

Colab's `/github/` URL is the equivalent, with no copy step to think about.

## Smoke checklist

What each studio action should do, so a hosted run can be checked without guessing:

| Action | Expected |
|---|---|
| **Preview** | Plays in the browser only. It is staged under `~/.local/share/folivox/ui/previews/<id>/preview.m4b` and is *not* written to the output folder. |
| **Render** (start with one chapter) | Writes `<output>/<book>.m4b`. Use an absolute folder such as `/content/out`. |
| **Upload** | Accepts FB2, EPUB, DOCX, PDF, TXT, ZIP up to 200 MB. The line under the drop area says "Reading <name>…", then the book appears. |
| **Is it Ming?** | During a render, `ps aux` lists a `folivox_ming.worker` process. |
| **Step 3 engine** | Always reads CosyVoice 3. The server sets `FOLIVOX_TTS=ming`, and that is the engine rendered. |

If an upload looks silent, the browser console and Network tab show the truth. The server-side check, with the
book already in the kernel's filesystem, is:

```python
import requests
r = requests.post("http://127.0.0.1:8765/api/books",
                  headers={"x-folivox-token": studio["token"]},
                  files={"file": open("/content/book.epub", "rb")})
print(r.status_code, r.text[:300])
```

A 200 means the server accepted it; reload the panel to see it under earlier books.

## What the tests cover

`tests/test_notebook.py` and `tests/test_hosted.py` pin the contract statically: the revision the notebook
installs, the absence of the tunnel and of a Kaggle studio, the restore and Drive cells, the kernel metadata,
and the workflow's skip-and-`--no-run` behaviour. They cannot execute a Colab or Kaggle session — one real
render on a T4 is still the proof.
