"""The notebook-proxy adapter: what it must change for a Colab iframe, and nothing else.

Colab embeds the studio cross-site to `colab.google`, so the browser drops Folivox's `SameSite=Strict`
session cookie and its CSRF guard answers `/api/` with "Cross-site request refused". The adapter is the
opt-in bridge; the token check stays on.
"""

from __future__ import annotations

import asyncio
import os

import pytest

from folivox_ming import serve
from folivox_ming.serve import NotebookProxy


class Recorder:
    """A minimal inner ASGI app: records the scope it was given and one cookie."""

    def __init__(self, cookie: bytes | None = None):
        self.scope = None
        self.cookie = cookie

    async def __call__(self, scope, receive, send):
        self.scope = scope
        headers = [(b"set-cookie", self.cookie)] if self.cookie else []
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        await send({"type": "http.response.body", "body": b"ok"})


def _call(app, headers):
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http", "method": "GET", "path": "/api/ping", "query_string": b"",
        "headers": headers, "scheme": "https", "server": ("localhost", 8765),
        "client": ("127.0.0.1", 1), "http_version": "1.1", "root_path": "",
    }
    asyncio.run(app(scope, receive, send))
    return sent


def test_it_drops_the_headers_that_only_exist_because_of_the_iframe():
    inner = Recorder()
    _call(NotebookProxy(inner), [
        (b"host", b"abc-colab.dev"),
        (b"origin", b"https://abc-colab.dev"),
        (b"sec-fetch-site", b"cross-site"),
        (b"x-folivox-token", b"t"),
    ])

    names = [k for k, _ in inner.scope["headers"]]
    assert b"origin" not in names
    assert b"sec-fetch-site" not in names
    assert b"x-folivox-token" in names


def test_it_makes_the_session_cookie_usable_cross_site():
    inner = Recorder(b"folivox_session_0=abc; HttpOnly; Path=/; SameSite=strict")
    sent = _call(NotebookProxy(inner), [])

    cookie = dict(sent[0]["headers"])[b"set-cookie"]
    assert b"SameSite=None" in cookie
    assert b"Secure" in cookie
    assert cookie.count(b"Secure") == 1


def test_it_does_not_duplicate_secure_on_a_cookie_that_already_has_it():
    inner = Recorder(b"folivox_session_0=abc; Path=/; SameSite=strict; Secure")
    sent = _call(NotebookProxy(inner), [])

    cookie = dict(sent[0]["headers"])[b"set-cookie"]
    assert cookie.count(b"Secure") == 1


def test_it_leaves_a_cookie_without_samesite_alone():
    inner = Recorder(b"unrelated=1; Path=/")
    sent = _call(NotebookProxy(inner), [])

    assert dict(sent[0]["headers"])[b"set-cookie"] == b"unrelated=1; Path=/"


def test_the_server_defaults_the_local_engine_to_ming(monkeypatch):
    """The studio sends no provider for local engines, so this default is what makes it render with Ming."""
    monkeypatch.delenv("FOLIVOX_TTS", raising=False)
    serve.select_ming_by_default()
    assert os.environ["FOLIVOX_TTS"] == "ming"


def test_it_keeps_an_explicitly_chosen_engine(monkeypatch):
    monkeypatch.setenv("FOLIVOX_TTS", "cosyvoice3")
    serve.select_ming_by_default()
    assert os.environ["FOLIVOX_TTS"] == "cosyvoice3"


def test_the_studio_binds_loopback_unless_told_otherwise():
    """Defaulting to 0.0.0.0 exposed the studio to every interface; a tunnel only needs loopback.

    The Colab cell asks for 0.0.0.0 explicitly, at the one call site whose proxy needs it.
    """
    args = serve.build_parser().parse_args([])

    assert args.host == "127.0.0.1"


def test_the_host_guard_is_only_relaxed_for_a_notebook_proxy(monkeypatch):
    """`port=None` turns Folivox's DNS-rebinding guard off, so it must not be the default.

    A tunnel presents a Host we chose with --http-host-header, so the guard can stay on there.
    """
    seen = {}
    import folivox.ui.app as ui_app

    def fake_create_app(token=None, port=None, **_ignored):
        seen["port"] = port
        return lambda scope, receive, send: None

    monkeypatch.setattr(ui_app, "create_app", fake_create_app)
    monkeypatch.setattr("folivox.ui.ui_token", lambda: "t")
    monkeypatch.setitem(__import__("sys").modules, "uvicorn",
                        type("U", (), {"run": staticmethod(lambda *a, **k: None)}))

    serve.main([])
    assert seen["port"] == 8765, "the Host guard must stay on by default"

    serve.main(["--notebook-proxy"])
    assert seen["port"] is None, "a notebook proxy needs the guard off"


def test_a_public_url_puts_network_mode_in_front_of_the_studio():
    """A tunnel makes the studio reachable, so the browser's Origin is its public name.

    Folivox's CSRF guard refuses an Origin that is not the Host, and rewriting the Host instead breaks every
    upload — which is exactly what happened. Network mode accepts the public name, so both agree.
    """
    seen = {}
    import folivox.ui.app as ui_app

    def fake_create_app(token=None, port=None, network=False, allowed_hosts=None, **_ignored):
        seen.update(token=token, port=port, network=network, allowed_hosts=allowed_hosts)
        return lambda scope, receive, send: None

    monkeypatch_import = __import__("sys").modules
    ui_app_before = ui_app.create_app
    ui_app.create_app = fake_create_app
    monkeypatch_import["uvicorn"] = type("U", (), {"run": staticmethod(lambda *a, **k: None)})
    try:
        serve.main(["--public-url", "https://abc.trycloudflare.com"])
    finally:
        ui_app.create_app = ui_app_before

    assert seen["network"] is True, "a public name needs network mode, or the Host guard refuses it"
    assert seen["allowed_hosts"] and "abc.trycloudflare.com" in seen["allowed_hosts"]
    assert seen["port"] == 8765, "the Host guard must stay on"


def test_the_allowed_hosts_require_an_absolute_url():
    assert serve.allowed_hosts(None, 8765) is None, "no public URL means Folivox's loopback default"
    assert "abc.trycloudflare.com" in serve.allowed_hosts("https://abc.trycloudflare.com/", 8765)
    with pytest.raises(ValueError, match="absolute URL"):
        serve.allowed_hosts("abc.trycloudflare.com", 8765)


def test_a_non_http_scope_passes_through():
    seen = {}

    class Lifespan:
        async def __call__(self, scope, receive, send):
            seen["type"] = scope["type"]

    asyncio.run(NotebookProxy(Lifespan())({"type": "lifespan"}, None, None))
    assert seen["type"] == "lifespan"
