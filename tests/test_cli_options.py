"""Every flag is a ``RenderOptions`` field, and it must actually arrive.

The command used to forward eight fields and leave the rest at Folivox's defaults, which sent a terminal user to
the studio for things the host already does. These tests pin the wiring: a flag added to the parser but not to
``render_options`` would otherwise parse happily and change nothing.
"""

from __future__ import annotations

import pytest
from folivox.pipeline import QA_LEVELS, RenderOptions
from folivox.readers import read_book

from folivox_ming import cli

BOOK_TEXT = "Chapter One\n\nA short book about nothing much.\n"


@pytest.fixture
def book_file(tmp_path):
    path = tmp_path / "book.txt"
    path.write_text(BOOK_TEXT, encoding="utf-8")
    return path


@pytest.fixture
def opts(tmp_path, book_file):
    """The RenderOptions the parser and resolver produce, without touching a model or a journal."""
    def build(argv: list[str]) -> RenderOptions:
        args = cli.build_parser().parse_args(["render", str(book_file), "--out", str(tmp_path / "book.m4b"),
                                              *argv])
        book = read_book(args.book)
        wav, transcript, name = cli._voice(args.voice, args.voice_text, book.lang)
        return cli.render_options(args, book, wav, transcript, name)

    return build


def test_chapters_and_depth_reach_the_render(opts):
    built = opts(["--chapters", "1-3,5", "--depth", "1"])

    assert built.chapters == "1-3,5"
    assert built.depth == 1


def test_preview_reaches_the_render(opts):
    assert opts(["--preview", "600"]).preview == 600


def test_language_reaches_the_render(opts):
    assert opts(["--lang", "fr"]).lang == "fr"


def test_qa_settings_and_takes_reach_the_render(opts):
    built = opts(["--no-qa", "--qa-level", "high", "--takes", "5"])

    assert built.qa is False
    assert built.qa_threshold == QA_LEVELS["high"]
    assert built.max_takes == 5


def test_qa_defaults_stay_on_at_standard_strictness(opts):
    built = opts([])

    assert built.qa is True
    assert built.qa_threshold == QA_LEVELS["standard"]


def test_takes_defaults_to_folivox_s_own_when_unset(opts):
    """An unset flag must not silently pin a value Folivox would choose differently."""
    assert opts([]).max_takes == RenderOptions(output="x").max_takes


def test_max_chars_defaults_to_the_engine_s_own_when_unset(opts):
    assert opts([]).max_chars is None
    assert opts(["--max-chars", "200"]).max_chars == 200


def test_metadata_reaches_the_render(opts):
    built = opts(["--title", "T", "--author", "A", "--narrator", "N", "--series", "S",
                  "--series-number", "2", "--year", "1999", "--description", "D"])

    assert built.meta == {"title": "T", "author": "A", "narrator": "N", "series": "S",
                          "series_part": "2", "year": "1999", "description": "D"}


def test_no_metadata_means_no_override(opts):
    """Folivox keeps the Book's own value for an absent key, so an empty dict is the correct default."""
    assert opts([]).meta == {}


def test_pronounce_files_are_collected(opts, tmp_path):
    first, second = tmp_path / "a.txt", tmp_path / "b.txt"
    first.write_text("x = ex\n", encoding="utf-8")
    second.write_text("y = why\n", encoding="utf-8")

    built = opts(["--pronounce", str(first), "--pronounce", str(second)])

    assert built.pronounce == (first, second)


def test_mp3_does_not_reach_the_render_options(opts):
    """MP3 is an Assembly choice, like speed: Folivox still renders Takes the same way."""
    assert opts([]).mp3 is False


def test_speed_never_reaches_the_render(opts):
    """ADR 0002: a speed in the render settings would land in the take key and throw every Take away."""
    assert opts([]).speed == 1.0


def test_a_named_cover_file_is_used(opts, tmp_path):
    cover = tmp_path / "cover.png"
    cover.write_bytes(b"\x89PNG\r\n")

    built = opts(["--cover", str(cover)])

    assert built.cover == cover
    assert built.no_cover is False


def test_cover_none_asks_for_no_cover(opts):
    built = opts(["--cover", "none"])

    assert built.cover is None
    assert built.no_cover is True


def test_a_missing_cover_is_refused_before_rendering(tmp_path, book_file):
    args = cli.build_parser().parse_args(["render", str(book_file), "--out", str(tmp_path / "b.m4b"),
                                          "--cover", str(tmp_path / "missing.png")])
    book = read_book(args.book)
    wav, transcript, name = cli._voice(args.voice, args.voice_text, book.lang)

    with pytest.raises(ValueError, match="cover"):
        cli.render_options(args, book, wav, transcript, name)
