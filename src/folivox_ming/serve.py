"""Serve the Folivox studio on an address other than loopback.

`folivox ui` binds 127.0.0.1 and refuses any other ``Host`` header, which is right for a desktop tool and
impossible for a hosted notebook: a tunnel or a notebook proxy arrives with its own Host. Folivox exposes no
``--host``, so this module does the one thing its own ``run()`` cannot — ``create_app(port=None)``, which stands
the DNS-rebinding guard down, served on whatever interface you ask for.

The token guard is separate from the Host guard and stays on.

A notebook iframe is a cross-site context. With ``--notebook-proxy`` this module also adapts to it: the
browser drops Folivox's ``SameSite=Strict`` cookie and Folivox's CSRF guard refuses ``/api/``, so the
adapter drops the ``Origin``/``Sec-Fetch-Site`` headers and relaxes the cookie. The token check still
guards every API call. Off by default: it weakens CSRF protection, so only use it behind a trusted
notebook proxy.

Run it as a subprocess from a notebook so the kernel stays free:

    python -m folivox_ming.serve --host 0.0.0.0 --port 8765 [--notebook-proxy]
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import urllib.parse

ENGINE = "ming"
LOOPBACK = "127.0.0.1"
_CROSS_SITE_HEADERS = frozenset({b"origin", b"sec-fetch-site"})


def select_ming_by_default() -> None:
    """Make the studio render with Ming.

    Folivox's studio sends no provider for a local engine, so its render falls back to
    ``config.provider("tts")`` — and that is what this environment variable feeds. An explicit engine on the
    request (a cloud one picked in the studio) still wins inside Folivox.
    """
    os.environ.setdefault("FOLIVOX_TTS", ENGINE)


class NotebookProxy:
    """Adapt Folivox's studio to a notebook's cross-site iframe (Colab).

    The iframe is cross-site to the notebook, so the browser withholds Folivox's ``SameSite=Strict``
    session cookie and Folivox's CSRF guard answers ``/api/`` with "Cross-site request refused". Dropping
    those two headers and relaxing the cookie leaves the token as the gate, which is the intent of a
    hosted studio.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        scope = dict(scope, headers=[
            (name, value) for name, value in scope["headers"]
            if name.lower() not in _CROSS_SITE_HEADERS
        ])

        async def send_relaxed(message):
            if message["type"] == "http.response.start":
                message = dict(message)
                message["headers"] = [
                    (name, _cross_site_cookie(value)) if name.lower() == b"set-cookie" else (name, value)
                    for name, value in message["headers"]
                ]
            await send(message)

        await self.app(scope, receive, send_relaxed)


def _cross_site_cookie(value: bytes) -> bytes:
    if not re.search(rb"(?i)samesite=strict", value):
        return value
    value = re.sub(rb"(?i)samesite=strict", b"SameSite=None", value)
    if not re.search(rb"(?i)(?:^|;\s*)secure\b", value):
        value += b"; Secure"
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="folivox_ming.serve",
        description="Serve the Folivox studio for remote access (a tunnel, a notebook proxy). "
                    "Loopback by default; access still requires the token this prints.")
    parser.add_argument("--host", default=LOOPBACK,
                        help=f"interface to bind (default {LOOPBACK}: a tunnel forwards to it, and Folivox's "
                             f"Host-header guard stays on)")
    parser.add_argument("--port", type=int, default=8765, help="port to listen on (default 8765)")
    parser.add_argument("--public-url", default=None,
                        help="the address the browser will use, e.g. https://x.trycloudflare.com (needed when a "
                             "tunnel forwards: the studio's CSRF guard refuses a browser Origin that is not its "
                             "Host, and both must be the public name)")
    parser.add_argument("--notebook-proxy", action="store_true",
                        help="adapt to a notebook iframe (Colab): drop Origin/Sec-Fetch-Site and relax the "
                             "session cookie, and turn the Host-header guard off. Do not use it with a tunnel: "
                             "a tunnel is same-site and needs no workaround")
    return parser


def allowed_hosts(public_url: str | None, port: int) -> set[str] | None:
    """The Host values the studio will answer for, or None to keep Folivox's loopback default.

    Folivox rewrites a tunnel's Host itself when the caller says `network`, and that mode refuses to start
    without an owner-chosen token — which is what `ui_token` gives us.
    """
    if not public_url:
        return None
    host = urllib.parse.urlsplit(public_url).netloc
    if not host:
        raise ValueError(f"--public-url must be an absolute URL, got {public_url!r}")
    return {host.lower(), f"localhost:{port}", f"127.0.0.1:{port}"}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        import uvicorn
    except ImportError:
        print("The studio needs extra packages: pip install 'folivox-ming[serve]'", file=sys.stderr)
        return 1

    from folivox.ui import ui_token
    from folivox.ui.app import create_app

    token = ui_token()
    select_ming_by_default()
    hosts = allowed_hosts(args.public_url, args.port)
    # port=None is Folivox's own switch to drop the Host-header guard, and network=True is its own way to
    # accept a public name: it rewrites the Host header instead of the guard being switched off. Either way the
    # CSRF guard compares the browser's Origin against the Host it just accepted, so a tunnel needs a real one.
    app = create_app(token=token,
                     port=None if args.notebook_proxy else args.port,
                     network=bool(hosts),
                     allowed_hosts=hosts)
    if args.notebook_proxy:
        app = NotebookProxy(app)

    print(f"Folivox studio on http://{args.host}:{args.port}/?token={token}", flush=True)
    if args.public_url:
        print(f"Open it at {args.public_url.rstrip('/')}/?token={token}", flush=True)
    print(f"token: {token}", flush=True)
    print("Put the token in the URL once; the browser keeps a cookie after that.", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
