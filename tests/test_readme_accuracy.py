"""The README's CLI claims must match the parser, or a reader is sent down a broken path.

The README once advertised `--chapters` and `--preview` as things this command forwards, and a `folivox markup
book.epub` invocation that is not a real subcommand. Both were wrong and nothing caught it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from folivox_ming import cli

README = Path(__file__).resolve().parent.parent / "README.md"


def _render_help() -> str:
    parser = cli.build_parser()
    for action in parser._actions:
        choices = getattr(action, "choices", None)
        if choices and "render" in choices:
            return choices["render"].format_help()
    raise AssertionError("no render subcommand on the parser")


def _documented_flags() -> list[str]:
    """The flags the README lists in its plain flag block (one or more lines of nothing but flags).

    The list is allowed to wrap: it grew past one line when the command stopped being a subset of Folivox's.
    """
    text = README.read_text(encoding="utf-8")
    block = re.search(r"```\n((?:(?:--[a-z0-9-]+ ?)+\n)+)```", text)
    assert block, "the README no longer has a plain flag list; update this test with it"
    return re.findall(r"--[a-z0-9-]+", block.group(1))


def test_every_flag_the_readme_lists_exists():
    help_text = _render_help()
    documented = _documented_flags()

    assert documented, "the README flag list is empty"
    missing = [f for f in documented if f not in help_text]
    assert not missing, f"the README lists {missing}, which render does not accept"


def test_every_flag_render_accepts_is_documented():
    """The other direction: a flag nobody documented is a flag nobody will use."""
    help_text = _render_help()
    accepted = set(re.findall(r"--[a-z][a-z0-9-]*", help_text))
    accepted.discard("--help")
    documented = set(_documented_flags())

    undocumented = sorted(accepted - documented)
    assert not undocumented, f"render accepts {undocumented} but the README does not mention them"


@pytest.mark.parametrize("flag", ["--chapters", "--preview", "--mp3", "--depth", "--qa-level"])
def test_the_flags_that_used_to_be_folivox_only_are_ours_now(flag):
    """The README once said these came from Folivox's command, not ours.

    That caveat is gone: every flag is a ``RenderOptions`` field this command forwards, and the README must not
    send a reader to ``folivox render`` for something ``folivox_ming render`` accepts.
    """
    assert flag in _render_help(), (
        f"{flag} is no longer on our render; either restore it or restore the README's caveat")
    assert "does not forward Folivox's flags" not in README.read_text(encoding="utf-8")


def test_the_markup_example_uses_a_real_subcommand():
    """`folivox markup <book>` is not a subcommand; the real ones are listed in the README."""
    text = README.read_text(encoding="utf-8")
    example = next((line for line in text.splitlines() if "folivox markup " in line and "#" in line), None)
    assert example, "the README's markup example moved or was removed"

    subcommand = example.split("folivox markup", 1)[1].split()[0]
    assert subcommand in {"export", "import", "speaker", "speakers", "check", "auto", "clear", "tags"}, (
        f"`folivox markup {subcommand}` is not a real subcommand")
