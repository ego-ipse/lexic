"""Loopback — what a deferred loop's next iteration takes, and the windows a stop heads.

An unexited stop-set loop that can swallow its own loopback is not cut where
it is matched: the hot path takes longest, and a candidate stop inside the
span is any position that heads a loopback — one of these characters, read
through the FOLLOW windows of the loop's rule, so a loopback character no window admits
is never a candidate. The analysis builds one per deferred loop; the compiler
carries it on the owner arm; the runtime reads it per span.
"""

from __future__ import annotations

import itertools

from lexic.parsing.pda.core.charsets import CharSet

__all__ = ["Loopback", "Window"]

type Window = tuple[tuple[CharSet, ...], bool]
"""One FOLLOW window: its cells, and whether the text may end INSIDE them — a
complete derivation (:data:`~lexic.parsing.pda.analysis.gates.windows.END`)
admits a position the text runs out after; a longer one does not."""

_LITERAL_CELL = 8
"""Widest cell a window spells out as literals: the product of the cells is
every string the window admits, and a cell wider than this spells too many."""

_LITERAL_CAP = 256
"""Most literals one loopback spells; past it the windows are read cell by cell."""


class Loopback:
    """A deferred loop's loopback: the characters, and the windows they head.

    :ivar chars: FIRST ∩ soft continuation — what the next iteration can start with.
    :ivar windows: The FOLLOW windows a candidate must match; empty when every
        position the character heads is a candidate (a poisoned or empty window).
    :ivar literals: The windows spelled out as strings where they are few,
        same-width and positive, so a candidate is one C-level ``find`` per
        literal; ``None`` where they are read cell by cell. A position the
        text runs out inside is read cell by cell either way.
    :ivar width: The literals' common width.

    Two loopbacks over one set and one window tuple are equal and hash alike:
    the owners carrying one are the program's one deferral.
    """

    __slots__ = ("chars", "windows", "literals", "width")

    chars: CharSet
    windows: tuple[Window, ...]
    literals: frozenset[str] | None
    width: int

    def __init__(self, chars: CharSet, windows: tuple[Window, ...]) -> None:
        """Hold the set and the windows, spelling the windows out where that is cheap."""
        self.chars = chars
        self.windows = windows
        self.literals, self.width = _spelled(chars, windows)

    def union(self, other: Loopback) -> Loopback:
        """Both loopbacks as one: a side with no windows admits every position."""
        if not self.windows or not other.windows:
            return Loopback(self.chars.union(other.chars), ())
        windows = tuple(dict.fromkeys(self.windows + other.windows))
        return Loopback(self.chars.union(other.chars), windows)

    def __eq__(self, other: object) -> bool:
        """Equal over the set and the windows."""
        return (
            isinstance(other, Loopback)
            and self.chars == other.chars
            and self.windows == other.windows
        )

    def __hash__(self) -> int:
        """Hash over the set and the windows."""
        return hash((self.chars, self.windows))

    def at(self, text: str, i: int) -> bool:
        """Whether position ``i`` of ``text`` heads a loopback."""
        if not self.chars.has(text[i]):
            return False
        if not self.windows:
            return True
        if self.literals is not None and i + self.width <= len(text):
            return text[i : i + self.width] in self.literals
        return any(_matches(text, i, cells, ends) for cells, ends in self.windows)

    def positions(self, text: str) -> list[int]:
        """Every candidate position in ``text``, ascending."""
        size = len(text)
        if self.literals is not None:
            found: list[int] = []
            tail = max(0, size - self.width + 1)
            for lit in self.literals:
                found.extend(_occurrences(text, lit, tail + self.width - 1))
            found.extend(i for i in range(tail, size) if self.at(text, i))
            found.sort()
            return found
        if self.chars.negated:
            return [i for i in range(size) if self.at(text, i)]
        found = []
        for char in self.chars.chars:
            found.extend(i for i in _occurrences(text, char, size) if self.at(text, i))
        found.sort()
        return found

    def __repr__(self) -> str:
        """The set and the windows, cells spelled."""
        spelled = [
            tuple("~" if c.negated else "".join(sorted(c.chars)) for c in cells)
            for cells, _end in self.windows
        ]
        return f"Loopback({self.chars}, windows={spelled})"


def _spelled(
    chars: CharSet, windows: tuple[Window, ...]
) -> tuple[frozenset[str] | None, int]:
    """The windows ``chars`` heads as literals and their width, or ``(None, 0)``
    where they are not few, same-width and positive."""
    if not windows:
        return None, 0
    width = len(windows[0][0])
    if not width or any(len(cells) != width for cells, _ends in windows):
        return None, 0
    if any(
        c.negated or len(c.chars) > _LITERAL_CELL
        for cells, _end in windows
        for c in cells
    ):
        return None, 0
    lits: set[str] = set()
    for cells, _end in windows:
        lits.update(
            "".join(t) for t in itertools.product(*(sorted(c.chars) for c in cells))
        )
    lits = {lit for lit in lits if chars.has(lit[0])}
    if len(lits) > _LITERAL_CAP:
        return None, 0
    return frozenset(lits), width


def _matches(text: str, i: int, cells: tuple[CharSet, ...], ends: bool) -> bool:
    """Whether ``text`` at ``i`` spells ``cells`` — or spells them as far as it
    runs, where the window is a complete derivation the text may end inside."""
    size = len(text)
    for j, cell in enumerate(cells):
        if i + j >= size:
            return ends
        if not cell.has(text[i + j]):
            return False
    return True


def _occurrences(text: str, needle: str, hi: int) -> list[int]:
    """Every start of ``needle`` in ``text[:hi]``, ascending — ``str.find`` per hit."""
    found: list[int] = []
    j = text.find(needle, 0, hi)
    while j >= 0:
        found.append(j)
        j = text.find(needle, j + 1, hi)
    return found
