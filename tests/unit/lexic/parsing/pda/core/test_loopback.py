"""Tests for lexic.parsing.pda.core.loopback — the stops a deferred loop's span may hold.

A candidate stop is a position whose character heads a loopback and whose text
from there matches one of the rule's FOLLOW windows, or runs out inside a window
that is a complete derivation. The expectations here are computed by a direct
reading of that definition (:func:`_expected_at`), never by the class itself,
and checked exhaustively over every short word of a small alphabet — so the
literal path, the cell path and the text-end rule each answer as the definition
does.
"""

from __future__ import annotations

import itertools

import pytest

from lexic.parsing.pda.core.charsets import CharSet
from lexic.parsing.pda.core.loopback import Loopback, Window

ALPHABET = "\\nax"
"""A backslash, the character a separator window wants after it, and two others."""

WORDS = ["".join(w) for n in range(1, 5) for w in itertools.product(ALPHABET, repeat=n)]
"""Every word of length one to four over :data:`ALPHABET`."""

BACKSLASH = CharSet.from_chars("\\")
N = CharSet.from_chars("n")
NOT_X = CharSet(frozenset({"x"}), True)


def _window(*cells: CharSet, ends: bool = False) -> Window:
    """One FOLLOW window over ``cells``."""
    return cells, ends


def _expected_at(loopback: Loopback, text: str, i: int) -> bool:
    """The definition, read directly: the character heads the loopback, and
    some window matches from ``i`` — or the text ends inside an END one."""
    if not loopback.chars.has(text[i]):
        return False
    if not loopback.windows:
        return True
    for cells, ends in loopback.windows:
        tail = text[i : i + len(cells)]
        if all(cell.has(ch) for cell, ch in zip(cells, tail)) and (
            len(tail) == len(cells) or ends
        ):
            return True
    return False


SHAPES = {
    "literal": Loopback(BACKSLASH, (_window(BACKSLASH, N),)),
    "literal-end": Loopback(BACKSLASH, (_window(BACKSLASH, N, ends=True),)),
    "two-literals": Loopback(
        BACKSLASH,
        (_window(BACKSLASH, N), _window(BACKSLASH, CharSet.from_chars("a"))),
    ),
    "negated-cell": Loopback(BACKSLASH, (_window(BACKSLASH, NOT_X),)),
    "negated-cell-end": Loopback(BACKSLASH, (_window(BACKSLASH, NOT_X, ends=True),)),
    "mixed-width": Loopback(
        BACKSLASH, (_window(BACKSLASH, N), _window(BACKSLASH, N, N, ends=True))
    ),
    "windowless": Loopback(BACKSLASH, ()),
    "negated-heads": Loopback(NOT_X, ()),
    "negated-heads-windowed": Loopback(NOT_X, (_window(NOT_X, N),)),
}
"""One loopback per path the class can read a position by."""


# ── the two paths ──────────────────────────────────────────────────────


def test_few_positive_same_width_windows_are_spelled_as_literals() -> None:
    """The literal path is taken where it can be: every string the windows
    admit that a head character starts, at their common width."""
    assert SHAPES["literal"].literals == frozenset({"\\n"})
    assert SHAPES["literal"].width == 2
    assert SHAPES["two-literals"].literals == frozenset({"\\n", "\\a"})


def test_a_window_cell_wider_than_the_heads_spells_only_what_a_head_starts() -> None:
    """A first cell broader than the heads spells no literal a head cannot start."""
    loopback = Loopback(BACKSLASH, (_window(CharSet.from_chars("\\", "a"), N),))
    assert loopback.literals == frozenset({"\\n"})
    assert not loopback.at("an", 0)
    assert loopback.at("\\n", 0)


@pytest.mark.parametrize(
    "shape", ["negated-cell", "mixed-width", "windowless", "negated-heads"]
)
def test_windows_that_cannot_be_spelled_are_read_cell_by_cell(shape: str) -> None:
    """A negated cell, windows of two widths, or no window at all: no literals."""
    assert SHAPES[shape].literals is None
    assert SHAPES[shape].width == 0


def test_a_cell_past_the_literal_width_is_read_cell_by_cell() -> None:
    """A cell of more characters than the literal spelling allows is not spelled
    out, and the cell path still reads it."""
    wide = CharSet.from_chars(*"abcdefghij")
    loopback = Loopback(BACKSLASH, (_window(BACKSLASH, wide),))
    assert loopback.literals is None
    assert loopback.at("x\\j", 1)
    assert not loopback.at("x\\z", 1)


def test_the_literal_and_cell_paths_answer_alike() -> None:
    """One window read both ways: spelled as a literal, and — widened by a
    negated cell that admits the same characters here — read cell by cell."""
    spelled = Loopback(BACKSLASH, (_window(BACKSLASH, N),))
    cells = Loopback(BACKSLASH, (_window(BACKSLASH, CharSet(frozenset("\\ax"), True)),))
    assert spelled.literals is not None and cells.literals is None
    for word in WORDS:
        for i in range(len(word)):
            assert spelled.at(word, i) == cells.at(word, i), (word, i)


# ── at: every path against the definition ─────────────────────────────


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_at_answers_the_definition_on_every_short_word(shape: str) -> None:
    """Every position of every word up to four characters, on every path."""
    loopback = SHAPES[shape]
    for word in WORDS:
        for i in range(len(word)):
            assert loopback.at(word, i) == _expected_at(loopback, word, i), (word, i)


@pytest.mark.parametrize("shape", ["literal", "negated-cell"])
def test_text_ending_inside_a_window_that_needs_more_is_no_stop(shape: str) -> None:
    """A window that is not a complete derivation needs every cell: a backslash
    as the text's last character heads nothing."""
    assert not SHAPES[shape].at("ab\\", 2)


@pytest.mark.parametrize("shape", ["literal-end", "negated-cell-end"])
def test_text_ending_inside_a_complete_window_is_a_stop(shape: str) -> None:
    """A complete derivation's window admits a text that runs out inside it —
    on the literal path too, where the spelled width does not fit."""
    loopback = SHAPES[shape]
    assert loopback.at("ab\\", 2)
    assert not loopback.at("ab\\x", 2)


def test_negated_heads_stand_at_every_character_but_the_excluded() -> None:
    """A co-finite head set heads every position whose character it admits."""
    assert SHAPES["negated-heads"].positions("xaxn\\") == [1, 3, 4]


# ── positions ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_positions_is_every_candidate_ascending(shape: str) -> None:
    """Exactly the positions :meth:`Loopback.at` admits, each once, in order."""
    loopback = SHAPES[shape]
    for word in WORDS:
        expected = [i for i in range(len(word)) if _expected_at(loopback, word, i)]
        assert loopback.positions(word) == expected, word


def test_positions_on_a_long_text_finds_every_separator() -> None:
    """A packet-shaped text: every ``\\n`` separator and none of the other
    backslashes, ascending, on the literal path."""
    text = "!I L3< a\\nb\\tc\\n\\\\nd >"
    expected = [i for i in range(len(text)) if text[i : i + 2] == "\\n"]
    assert SHAPES["literal"].positions(text) == expected
    assert len(expected) == 3


def test_positions_on_an_empty_text_is_empty() -> None:
    """No character, no candidate, on every path."""
    for loopback in SHAPES.values():
        assert loopback.positions("") == []


# ── union ──────────────────────────────────────────────────────────────


def test_union_of_two_windowed_loopbacks_keeps_both_windows_once() -> None:
    """The heads join, and the windows are both sides', a shared one once."""
    one = Loopback(BACKSLASH, (_window(BACKSLASH, N),))
    other = Loopback(
        CharSet.from_chars("a"),
        (_window(BACKSLASH, N), _window(CharSet.from_chars("a"), N)),
    )
    both = one.union(other)
    assert both.chars == CharSet.from_chars("\\", "a")
    assert both.windows == (
        _window(BACKSLASH, N),
        _window(CharSet.from_chars("a"), N),
    )
    assert both.positions("an\\n\\x") == [0, 2]


@pytest.mark.parametrize("windowless", ["left", "right"])
def test_union_with_a_windowless_side_admits_every_head(windowless: str) -> None:
    """A side with no windows admits every position its heads stand at, so the
    union cannot narrow them by the other side's windows."""
    bare = Loopback(CharSet.from_chars("a"), ())
    windowed = Loopback(BACKSLASH, (_window(BACKSLASH, N),))
    both = bare.union(windowed) if windowless == "left" else windowed.union(bare)
    assert both.windows == ()
    assert both.chars == CharSet.from_chars("\\", "a")
    assert both.positions("a\\x\\n") == [0, 1, 3]


# ── identity ───────────────────────────────────────────────────────────


def test_loopbacks_over_one_set_and_one_window_tuple_are_one() -> None:
    """Equal and hashed alike, so a program's owners carrying the same one
    count as one deferral."""
    one = Loopback(BACKSLASH, (_window(BACKSLASH, N),))
    same = Loopback(
        CharSet.from_chars("\\"), (_window(BACKSLASH, CharSet.from_chars("n")),)
    )
    assert one == same
    assert hash(one) == hash(same)
    assert len(dict.fromkeys([one, same])) == 1


@pytest.mark.parametrize(
    "other",
    [
        Loopback(BACKSLASH, (_window(BACKSLASH, N, ends=True),)),
        Loopback(BACKSLASH, ()),
        Loopback(CharSet.from_chars("a"), (_window(BACKSLASH, N),)),
    ],
    ids=["window-end", "windowless", "heads"],
)
def test_a_loopback_differing_in_heads_or_windows_is_another(other: Loopback) -> None:
    """The end flag, the windows and the heads each tell two loopbacks apart."""
    assert Loopback(BACKSLASH, (_window(BACKSLASH, N),)) != other


def test_a_loopback_is_never_equal_to_another_type() -> None:
    """Equality is over loopbacks only."""
    assert Loopback(BACKSLASH, ()) != (BACKSLASH, ())


def test_repr_spells_each_cell_and_marks_a_negated_one() -> None:
    """The cells read as their characters, a co-finite one as ``~``."""
    text = repr(SHAPES["negated-cell"])
    assert text.startswith("Loopback(")
    assert "('\\\\', '~')" in text
