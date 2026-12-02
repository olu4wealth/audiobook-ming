"""The integration ADR 0001 turns on: Folivox must be able to resolve ``ming`` from this package's entry point.

Everything else here is tested through an interface; this is the one seam nothing else can reach. A typo in
``TARGET`` — ``folivox_ming.engine:MingEngin`` — passes lint, passes every other test, and fails on the first
render a user runs. The gradient here is a real registry and a real import.
"""

from __future__ import annotations

import importlib

import pytest
from folivox.providers import Registry
from folivox.tts import ENGINES

import folivox_ming


class FakeRegistry:
    """Records what ``register`` asks Folivox for, without touching the real engine catalogue."""

    def __init__(self):
        self.calls: list[dict] = []

    def register(self, name, target, description="", *, local=True, needs=""):
        self.calls.append({"name": name, "target": target, "description": description,
                           "local": local, "needs": needs})


@pytest.fixture
def registry(monkeypatch):
    fake = FakeRegistry()
    monkeypatch.setattr("folivox.tts.ENGINES", fake)
    return fake


def test_register_adds_one_local_engine_named_ming(registry):
    folivox_ming.register()

    assert len(registry.calls) == 1
    call = registry.calls[0]
    assert call["name"] == folivox_ming.ENGINE_NAME == "ming"
    assert call["local"] is True
    assert "install" in call["needs"]


def test_the_target_names_a_class_that_really_exists(registry):
    """``module:Attr`` is only checked when Folivox resolves it — so resolve it here."""
    folivox_ming.register()
    module_path, _, attr = registry.calls[0]["target"].partition(":")

    module = importlib.import_module(module_path)
    assert hasattr(module, attr), f"{module_path} has no {attr!r}"


def test_the_target_is_an_engine_folivox_can_instantiate_as_a_provider(registry):
    """A ``TTSEngine`` subclass, not merely an object with the right name."""
    from folivox.tts.base import TTSEngine

    folivox_ming.register()
    module_path, _, attr = registry.calls[0]["target"].partition(":")

    engine = getattr(importlib.import_module(module_path), attr)
    assert issubclass(engine, TTSEngine)


def test_the_registered_name_is_the_one_the_engine_and_serve_modules_use():
    """``serve`` sets FOLIVOX_TTS and the CLI passes ``tts=``: both must be the name Folivox knows."""
    from folivox_ming import cli, serve

    assert cli.ENGINE == folivox_ming.ENGINE_NAME
    assert serve.ENGINE == folivox_ming.ENGINE_NAME


def test_registering_into_the_real_registry_makes_ming_a_known_provider():
    """The same call against Folivox's own registry: renaming ENGINE_NAME without the target breaks nothing
    here, but a name Folivox cannot resolve would."""
    folivox_ming.register()

    assert "ming" in ENGINES.names()
    assert ENGINES.get("ming").target == "folivox_ming.engine:MingEngine"


def test_the_registry_type_this_fake_stands_in_for_is_still_a_registry():
    """If Folivox renamed Registry, the fake above would stop being a faithful stand-in."""
    assert isinstance(ENGINES, Registry)
