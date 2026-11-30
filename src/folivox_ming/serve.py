"""Serve the Folivox studio on an address other than loopback.

`folivox ui` binds 127.0.0.1 and refuses any other ``Host`` header, which is right for a desktop tool and
impossible for a hosted notebook: a tunnel or a notebook proxy arrives with its own Host. Folivox exposes no
``--host``, so this module does the one thing its own ``run()`` cannot — ``create_app(port=None)``, which stands
the DNS-rebinding guard down, served on whatever interface you ask for.

The token guard is separate from the Host guard and stays on. Verified: with the guard off, ``/api/`` answers
401 without the token and 200 with it.

Run it as a subprocess from a notebook so the kernel stays free:

    python -m folivox_ming.serve --host 0.0.0.0 --port 8765
"""

from __future__ import annotations

import argparse
import sys


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="folivox_ming.serve",
        description="Serve the Folivox studio for remote access (a tunnel, a notebook proxy). "
                    "Access still requires the token this prints.")
    parser.add_argument("--host", default="0.0.0.0", help="interface to bind (default 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8765, help="port to listen on (default 8765)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        import uvicorn  # noqa: F401
    except ImportError:
        print("The studio needs extra packages: pip install 'folivox[ui]'", file=sys.stderr)
        return 1

    import uvicorn
    from folivox.ui import ui_token
    from folivox.ui.app import create_app

    token = ui_token()
    # port=None is Folivox's own switch: it turns off the Host-header check. The token check remains.
    app = create_app(token=token, port=None)

    print(f"Folivox studio on http://{args.host}:{args.port}/?token={token}", flush=True)
    print(f"token: {token}", flush=True)
    print("Put the token in the URL once; the browser keeps a cookie after that.", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
