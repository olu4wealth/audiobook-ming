"""`assemble._signature` copies a formula Folivox computes inline, so pin it.

Folivox hashes a chapter's Takes as sha1 of ``key:pause`` joined by ``|`` and stores the result as
``chapter_sig_<n>``. Our Assembly caches stretched chapters against the same idea. Nothing in the type system or
the compiler connects the two, so if upstream changes the formula our cache key silently stops matching — a
silent re-encode, not an error. This test reads Folivox's source and fails when the two disagree.
"""

from __future__ import annotations

import re
from pathlib import Path

import folivox.pipeline

from folivox_ming.assemble import _signature


def _upstream_formula() -> str:
    """The expression Folivox uses for its own chapter signature, as written in its source."""
    source = Path(folivox.pipeline.__file__).read_text(encoding="utf-8")
    match = re.search(r"sig\s*=\s*(hashlib\.sha1\([^\n]+\))", source)
    assert match, "folivox.pipeline no longer computes a chapter `sig` inline; re-pin this test"
    return match.group(1)


def test_the_formula_still_matches_upstream():
    upstream = _upstream_formula()
    assert '"|".join(f"{c.key}:{c.pause}" for c in chunks)' in upstream, (
        f"Folivox changed its chapter signature to `{upstream}`; folivox_ming.assemble._signature still uses the "
        f"old formula, so Assembly's per-speed cache would silently stop matching. Update both together.")


def test_our_signature_matches_an_independent_recomputation():
    """And it really is that formula, checked on real inputs rather than by reading it back."""
    import hashlib

    class Chunk:
        def __init__(self, key: str, pause: float):
            self.key, self.pause = key, pause

    chunks = [Chunk("abc123", 0.2), Chunk("def456", 0.0)]
    expected = hashlib.sha1(b"abc123:0.2|def456:0.0").hexdigest()

    assert _signature(chunks) == expected
