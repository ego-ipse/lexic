"""Choose the vyx message lists, and print them as the module that holds them.

Run it from this checkout over the ``src`` of the revision that chooses — the
comparison base, never the tree under test, whose lost answers a list both had
to answer would hide:

    PYTHONPATH=<base>/src:. python -m tools.benchmark.cases.vyx.select <commit>

A packet is kept for a grammar when that revision's predictive engine answers it
without Earley and the answer is Earley's. :func:`pool` is seeded, so one
revision always prints the same module. ``ruff format`` the output before it
replaces ``selected.py``: the committed module is the formatted one.
"""

from __future__ import annotations

import argparse
import random
from collections.abc import Callable, Iterator, Sequence
from itertools import islice
from typing import NamedTuple

from lexic.compile import CompiledGrammar, Directives, compile_text
from lexic.exceptions import LexicError
from lexic.parsing.pda.core.errors import PdaFail
from lexic.parsing.products import earley_model, model_product, pda_model
from tools.benchmark.cases.corpora import ground_truth, vyx_lines
from tools.benchmark.cases.directives import DIRECTIVES

SEED = 20261231
"""The pool's seed."""

ENVELOPES = (
    "!P r:@a",
    "!P &c n:3",
    "!X:A",
    "!I r:b",
    "!R o:|a|b",
    "!R %a",
    "!I o:wf s:@a r:@b",
    "!R",
)
WORDS = ("a", "b", "x", "k", "ab", "st", "note", "temp")
LINES = (
    "{}",
    "{} {}",
    "{}={}",
    "{}={} {}={}",
    "{}= {}={}",
    "{}=",
    "{}=|{}|{}",
    "{}=|{}|{} {}=",
    "{}=^{}",
    "{}=_ {}=^{}",
    '{}="{} {}"',
    "{}: {}",
    "{}: {}={}",
    "{}: {}=|{}|{}",
    "{}/{}: {}=_",
    "T:{}=o:{}",
    "- {}",
    "- {} {}={}",
    "- {}=",
    "# {} {}",
    "\\# {}",
    "$t [2][[{} {}]]:",
    "S:{}=[[{} {}]]",
    "D:[[{}={}]]",
    "",
)
"""Line shapes; ``{}`` takes a word, ``[[`` and ``]]`` stand for braces."""

SHAPES = ((1200, 1, 4, 28), (2400, 5, 12, 10))
"""``(packets drawn, fewest lines, most lines, packets kept)``, in this order.

The packets kept are the first that qualify, and that many for EACH of
:data:`NEWLINES`: the base answers far fewer of the escaped ones by itself, so
one count for both would leave them hardly any room in the sum."""

LONG_LINES = (
    "x",
    "a b",
    "k=v",
    "k=",
    "a=b c=d",
    "a=|b|c",
    "a=^b",
    'a="b c"',
    "a: b",
    "a: b=c",
    "a/b: c=_",
    "T:n=o:a",
    "- a",
    "- a b=c",
    "# a b",
    "$t [2]{a b}:",
    "S:n={a b}",
)
LONG_COUNTS = (8, 32)
"""The packets that repeat one line, and how often.

``D:{a=b}`` is not among them: 64 of it took the first base 200 ms, more than
64 of every other line together, so it would have been the row."""

NEWLINES = ("\n", "\\n")
"""A body's two spellings: over real lines, or on one with escaped ends."""


WIDTH = 56
"""Characters of a message one source line holds; escapes make it longer."""


def pool(rng: random.Random) -> Iterator[tuple[int, tuple[str, ...]]]:
    """``(packets to keep, packets drawn)`` per shape and newline spelling."""
    for count, fewest, most, kept in SHAPES:
        for newline in NEWLINES:
            drawn = (
                _packet(rng, rng.randint(fewest, most), newline) for _ in range(count)
            )
            yield kept, tuple(dict.fromkeys(drawn))


def _packet(rng: random.Random, lines: int, newline: str) -> str:
    """One packet of ``lines`` drawn lines."""
    envelope = rng.choice(ENVELOPES)
    return vyx_lines([_line(rng) for _ in range(lines)], newline, envelope)


def _line(rng: random.Random) -> str:
    """One drawn line shape with its words filled in."""
    shape = rng.choice(LINES)
    words = [rng.choice(WORDS) for _ in range(shape.count("{}"))]
    return shape.format(*words).replace("[[", "{").replace("]]", "}")


def long_packets() -> tuple[tuple[str, int, str], ...]:
    """Every ``(line, count, newline)`` of the long candidates."""
    return tuple(
        (line, count, newline)
        for line in LONG_LINES
        for count in LONG_COUNTS
        for newline in NEWLINES
    )


def chooser(compiled: CompiledGrammar) -> Callable[[str], bool]:
    """Whether this revision's predictive engine answers a text as Earley does."""
    product = model_product(compiled.codegen_grammar, compiled.product)
    binding = compiled.product

    def right(text: str) -> bool:
        try:
            answer = pda_model(product.pda, text, binding.executor)
            truth = earley_model(
                product.instance_grammar, text, binding, product.tables
            )
        except PdaFail, LexicError:
            return False
        return repr(answer) == repr(truth)

    return right


class Chosen(NamedTuple):
    """One grammar's kept packets: the drawn ones, and the long ones' specs."""

    mixed: tuple[str, ...]
    long: tuple[tuple[str, int, str], ...]


def choose(lexical: Sequence[str]) -> Chosen:
    """What this revision keeps for the vyx grammar under ``lexical``."""
    compiled = compile_text(
        ground_truth("vyx.gbnf"),
        cache_key=f"select-vyx-{len(lexical)}",
        directives=Directives(lexical=frozenset(lexical)),
    )
    right = chooser(compiled)
    mixed: list[str] = []
    for kept, packets in pool(random.Random(SEED)):
        found = list(islice(filter(right, packets), kept))
        if len(found) < kept:
            raise ValueError(f"only {len(found)} of {kept} packets qualify")
        mixed.extend(found)
    long = tuple(
        (line, count, newline)
        for line, count, newline in long_packets()
        if right(vyx_lines([line] * count, newline))
    )
    return Chosen(tuple(mixed), long)


def _literal(text: str) -> list[str]:
    """One message as source lines: a literal, or several joined in brackets."""
    pieces = [text[at : at + WIDTH] for at in range(0, len(text), WIDTH)]
    if len(pieces) == 1:
        return [f"        {text!r},"]
    return ["        (", *(f"            {one!r}" for one in pieces), "        ),"]


def rendered(revision: str, plain: Chosen, marked: Chosen) -> str:
    """The data module's source."""
    lines = [
        f'"""The vyx message lists, chosen by revision {revision}.',
        "",
        "Written by :mod:`tools.benchmark.cases.vyx.select`; run that, never edit this.",
        '"""',
        "",
        "from __future__ import annotations",
        "",
        "from tools.benchmark.cases.corpora import vyx_lines",
        "from tools.benchmark.cases.messages import Messages",
        "",
        "VYX_MIXED = Messages(",
    ]
    for name, chosen in (("plain", plain), ("marked", marked)):
        lines.append(f"    {name}=(")
        for text in chosen.mixed:
            lines.extend(_literal(text))
        lines.append("    ),")
    lines.extend(
        [
            ")",
            '"""Unlike packets of 1 to 12 lines, half of them in each newline spelling."""',
            "",
        ]
    )
    lines.append("VYX_LONG = Messages(")
    for name, chosen in (("plain", plain), ("marked", marked)):
        lines.append(f"    {name}=(")
        lines.extend(
            f"        vyx_lines([{line!r}] * {count}, {newline!r}),"
            for line, count, newline in chosen.long
        )
        lines.append("    ),")
    lines.extend([")", '"""One line kind over 8 and 32 lines."""', ""])
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> None:
    """Print the data module for the revision on the import path."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", help="the commit whose src is imported")
    revision = parser.parse_args(argv).revision
    print(rendered(revision, choose(()), choose(DIRECTIVES["vyx"][0])), end="")


if __name__ == "__main__":
    main()
