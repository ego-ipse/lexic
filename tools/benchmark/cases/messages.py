"""Several short documents as one case's input — a pass parses them in turn.

A case times one document, and a document that repeats a few line kinds says
nothing about the messages a parser meets one at a time: short, unlike each
other, and mostly started from cold state. A case may therefore carry a
:class:`Messages` record. Its rows then parse every message of their list, one
after the other through the same entry, and a pass's time is their sum.

The list travels as ONE string, its messages joined by :data:`SEPARATOR`, so the
row contract's digest and byte count, the clocks and the result check read it as
they read any document.

**The sum guards against losses and is not an average over a language.** Every
message in a list is one the comparison base answered right with its predictive
engine, so a change that makes the parser accept more shows nowhere here.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

SEPARATOR = "\x1e"
"""ASCII's record separator: between two messages, inside none."""


class Messages(NamedTuple):
    """One case's messages, a list per grammar its rows compile.

    :ivar plain: What a row without directives parses.
    :ivar marked: What a row under the case's ``@lexical`` set parses. It is a
        list of its own because the two grammars take different paths over the
        same text.
    """

    plain: tuple[str, ...]
    marked: tuple[str, ...]


def joined(messages: tuple[str, ...]) -> str:
    """The messages as the one string a row's contract describes.

    :raises ValueError: When there is none, or one holds the separator.
    """
    if not messages:
        raise ValueError("a case's message list is empty")
    held = [text for text in messages if SEPARATOR in text]
    if held:
        raise ValueError(f"a message holds the separator: {held[0]!r}")
    return SEPARATOR.join(messages)


def in_turn[T](parse: Callable[[str], T]) -> Callable[[str], tuple[T, ...]]:
    """``parse`` as a row's entry over a joined list: every message's product."""

    def every(document: str) -> tuple[T, ...]:
        return tuple(parse(text) for text in document.split(SEPARATOR))

    return every
