# ADR 0005 — A hosted session's default interface is the in-notebook panel; the studio is the alternative

- Status: accepted
- Date: 2026-12-04
- Amends: ADR 0004 (which made a tunnel the way a Kaggle session reaches the studio)

## Context

ADR 0004 gave a Kaggle Hosted session the real studio by tunnelling it out. In use, the tunnel turned out to be
the wrong default for the common case:

- A quick tunnel dies when the session idles out (20 minutes) or ends, so the URL has to be re-requested
  repeatedly. The hostnames stop resolving, which reads as a broken site.
- The tunnel is a third party in the middle of every request, and Cloudflare now gates quick tunnels behind a
  visitor email + one-time PIN.
- Anything long-running happens while the browser holds the page; losing contact with the server produces
  alarming but meaningless errors — "the server stopped responding mid-job" is emitted whenever two polls fail,
  whatever the cause.

None of that is a defect to fix. It is what a remote HTTP server is, on a host that has no inbound networking.

## Decision

1. **The default interface for a Hosted session is the in-notebook panel** (`folivox_ming.widgets.studio`),
   built from `ipywidgets`. It runs inside the kernel: no port, no tunnel, no token, no URL, and nothing to
   expire or idle out. It offers what a straightforward audiobook needs — Book, Narrator, Chapters, MP3 or one
   M4B, QA, reading speed, a 30-second preview, progress, and the finished audio played inline.
2. **The studio remains, as the alternative**, for what the panel does not do: the visual span editor, the LLM
   cast analysis, and the flagged-take review. It keeps ADR 0004's tunnel, unchanged, for that purpose.
3. **The panel is a thin layer over public Folivox.** It calls `read_book`, `RenderOptions`, `render` and
   `voices`; it adds ordering and progress reporting and nothing else. It must not reimplement the pipeline.
4. **The panel ships behind an optional extra** (`folivox-ming[widgets]`), because a plain install has no
   notebook to draw into.

## Consequences

- The failure modes this project spent days chasing — an expired URL, a tunnel that will not come up, a page
  that loses the server, a cross-site upload — are not reachable from the panel. They remain reachable from the
  studio, which is why it stays opt-in.
- **Long renders are still bounded by the session.** The panel removes the network dependency, not the host's
  idle timer: a Kaggle session with no browser activity can still be cut. The panel is drawn in the page, so a
  visible notebook counts as activity in a way a background server does not, but it does not make a session
  immortal.
- The panel is not the studio and must not grow into it. Anything the studio does substantially better belongs
  behind the tunnel, not in a second implementation.
- A render started from the panel can be resumed from the studio and vice versa: both write the same journal and
  Takes.
- `tests/test_widgets.py` builds the real widgets, so a wiring error fails CI; `tests/test_notebook.py` pins that
  the panel is offered before the studio, and that its cell mentions no token or tunnel.
