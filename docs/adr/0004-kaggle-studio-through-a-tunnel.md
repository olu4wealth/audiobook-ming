# ADR 0004 — A Kaggle Hosted session reaches the studio through an on-demand tunnel

- Status: accepted
- Date: 2026-12-02
- Supersedes: ADR 0003 §4 ("No studio, no tunnel on Kaggle")
- Amended by: [ADR 0005](0005-in-notebook-panel-is-the-default.md) — the tunnel is now the *alternative* path,
  for the studio's editor; the default is the in-notebook panel.

## Context

ADR 0003 §4 accepted that a Kaggle Hosted session has no studio: nothing outside the session can reach its
port, and a third-party tunnel would fight the 20-minute idle cap. That left Kaggle users with the CLI, and the
CLI turned out to be a poor substitute — it cannot upload a Book, choose a Voice, record or add one, pick
Chapters, choose MP3 per Chapter or one M4B, or preview a passage. Every one of those is a studio feature built
on a public Folivox function (`read_book`, `write_mp3s`, `RenderOptions.chapters/mp3/preview/meta`), so what was
missing was reachability, not capability.

Two things changed the balance:

- **The studio is not replicable at a sane cost.** It is 3,205 lines of `static/index.html`, 1,708 of `app.py`
  and ~40 message catalogs, and it is coupled to Folivox's markup format, Cast binding and journal — formats
  ADR 0001 already counts as followable-but-changing. A second UI would be a fork that rots upstream.
- **Tunnels are free and locatable.** Cloudflare Tunnel has no cost for the quick form (no account, no domain)
  and `ssh -R` needs only a host. ADR 0003's objection to "a third-party tunnel fighting the idle cap" is a
  cost, not a blocker: the render continues in the session, and the studio's SSE stream reconnects.

A hosted UI that lives inside a notebook cell was rejected: it would have been a third UI, it could not reach
studio parity, and it would still need the CLI widened underneath it.

## Decision

1. **The studio is reachable on Kaggle through an on-demand tunnel.** The user starts it with a dedicated
   notebook cell; nothing else depends on it. It is never part of the top-to-bottom run.
2. **The notebook owns the tunnel, `serve.py` does not.** `serve.py` stays a plain studio server. The cell runs
   a tunnel client against it, so the third-party binary's lifecycle stays in the launcher and the tunnel is
   removable without touching the package.
3. **`serve.py` binds loopback by default.** `--host` defaults to `127.0.0.1`, and the studio is created with a
   real port so Folivox's DNS-rebinding guard stays **on** (it is disabled by `port=None`, which Colab's proxy
   path needs). Colab therefore passes `--host 0.0.0.0 --notebook-proxy` explicitly at the one call site that
   needs it.
4. **The studio is told the tunnel's public URL; the tunnel does not rewrite `Host`.** A forwarding tunnel
   carries the public hostname in `Host`, which the guard refuses — but rewriting it makes `Host` disagree with
   the browser's `Origin`, and the CSRF guard then refuses every upload. `serve.py --public-url` puts Folivox in
   network mode for that one hostname, so `Host` and `Origin` are the public name and both guards stay on.
5. **The token remains the only gate, and the URL is a secret.** A quick tunnel is public to anyone holding the
   link; the studio's token check is unchanged. `--notebook-proxy` stays Colab-only: a tunnel presents a
   same-site `Origin`/`Host`, so the cross-site workaround is not needed and must not be used.
6. **The Kaggle foreground render stays as a documented fallback**, in the same spirit as ADR 0003's "a way in,
   not a second pipeline": it is what remains when the tunnel cannot be opened.

## Consequences

- A Kaggle user gets the same studio as a Colab user, so there is one UI and one behaviour to reason about.
- A quick tunnel gives a random `*.trycloudflare.com` URL that changes each start and is public. Treat the URL
  as a secret; do not leave a session running unattended. A named tunnel needs a domain on Cloudflare (the
  tunnel itself is free); `ssh -R` needs a host.
- The tunnel dies with the session and with the idle cap; the render does not. Reconnecting means running the
  cell again.
- Ending a session does not close a tunnel already started — it stops when the cell stops it or the session
  ends. The notebook documents stopping it.
- `tests/test_notebook.py` no longer forbids a tunnel. It now pins what makes one safe: the tunnel only in its
  own cell, the studio started with the tunnel's URL, `serve.py` bound to loopback by default, the absence of a
  `Host` rewrite, and the render path free of any dependency on the tunnel.
- **The `Host` rewrite was tried first and was wrong.** It satisfied the DNS-rebinding guard and broke the CSRF
  guard: the page loaded and every upload was refused as cross-site, because `Origin` stayed the public name.
  The lesson is that Folivox has two guards that read the same header, and satisfying one by rewriting it can
  only be paid for by the other.
- ADR 0003's reasoning about Kaggle remains true — there is still no port proxy — and is the reason this is a
  tunnel out, not a port in.
