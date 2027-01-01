"""A set past its bounds that settles on its last way: the model is Earley's.

Each grammar is one a wrong witness was found on, or could be: the set is asked
for one at its first step too, where a bound would only ask on a longer text.
"""

from __future__ import annotations

from itertools import product as words

import pytest

from lexic.parsing.pda.runtime.kernel.verdicts import liveset
from lexic.parsing.pda.runtime.kernel.verdicts.sides import Sides
from tests.integration.lexic.parity.pda_parity_helpers import (
    pda_and_earley,
    vyx_view,
)
from tests.parity_helpers import DECLINED, answers, built
from tools.fuzz_census import gated_answer, predictive_answer

RIGHT = {
    "aaa": "root ::= q? s+ q?\nq ::= r* | r? s+ | r [b;]* | r s\n"
    'r ::= [b;]+\ns ::= "a"\n',
    "aa;a": 'root ::= q+ ";"?\nq ::= r+ ";" | [ab]* s | s s\n'
    'r ::= [ab]+\ns ::= [ab] "b"*\n',
    ";ba;": 'root ::= q+ ";"?\nq ::= r s | "b"+ | [a;]* r\n'
    'r ::= "a" | [ab]+\ns ::= [a;]+\n',
    ";caaa" + "de" * 10: 'root ::= p t*\np ::= [x]+ | ";" q+ r+\nq ::= "c" r* | t\n'
    'r ::= "a" "a"? | "a" "a" "a"\nt ::= [de]* "e" "d" | "d" "e"\n',
    ";caa" + "d" * 10: 'root ::= p (t "n"?)*\np ::= ";" q+ r+\nq ::= "c" r* u*\n'
    'r ::= "a" "a"? | "a" "a" "a"\nt ::= u+\nu ::= [de] "e"?\n',
    ";ccaa" + "d" * 16: 'root ::= p u* t*\np ::= [x]+ | ";" q+ r+\n'
    'q ::= "c" r* | t\nr ::= [ab] "a" | "a"\nt ::= u+ "n" "e"+\n'
    'u ::= "d" | "n"? "d" "e"\n',
    "baaabbaaa": "# @lexical x z\nroot ::= y* | [ab] z\nx ::= z* [a;]? z+\n"
    'y ::= [ab] z? "b" "a"+ | "a" z* [a;] | "ab" [ab] [ab]+\n'
    'z ::= "b"+ | "a"+ "b"* "a"+\n',
}
"""Texts the predictive engine answers, a witness wanted or not."""

ANOTHER_READING = {
    "baa;aa": 'root ::= q+\nq ::= r? s+ | "b"+ | s+ ";"\nr ::= "b"\ns ::= "a"\n',
    "bb;ab": 'root ::= q+\nq ::= r+ | r | r s\nr ::= [ab]\ns ::= [a;]* "b"\n',
    "ab;;": 'root ::= q+ ";"?\nq ::= r+ ";" | s+ ";" | r+\nr ::= [ab]+\ns ::= [b;]+\n',
    "abbbab;": 'root ::= q* ";"* q?\nq ::= s+ ";" | r [ab]* | [ab]* s | s s\n'
    'r ::= "b"\ns ::= r? "b"\n',
    "bbbaab;": 'root ::= q? s+ q?\nq ::= r s* | r s | s+\nr ::= [b;]+\ns ::= "a"\n',
    "b;b;b": 'root ::= q* s*\nq ::= r? s+ | [ab]+ | s+ ";"\nr ::= [ab]\n'
    's ::= "a" | [ab]+\n',
    "aba;a": 'root ::= q [ab;]*\nq ::= [ab;]+ | s+ ";" | r s*\nr ::= [a;]+\n'
    's ::= "a" | [ab]+\n',
    "aa": "root ::= q*\nq ::= [ab]+ | r+ s | [b;]+\nr ::= [ab]+\ns ::= [a;]+\n",
    ";aaab;;": "# @lexical q\nroot ::= (q r?)* s\np ::= q+ s\n"
    'q ::= [ab]? "ba;" | "a;b" | [a;]? [ab]\nr ::= [ab] "b" | "b;"\ns ::= ";;"\n',
}
"""Texts whose drive goes on as another reading than the way's: by another arm
after an attempt failed or settled elsewhere, by a resumed stop, or by a loop
whose longest iteration is not its longest reach."""

NOT_ALL_SHOWN = {
    "aab;b": 'root ::= q*\nq ::= r | r s | s+\nr ::= "b" ";"?\ns ::= "a" | [ab]+\n',
    "bbb;b": 'root ::= q+\nq ::= s | r? s+ | r\nr ::= "b" ";"?\ns ::= "a" | [ab]+\n',
    ";baa;b": 'root ::= p*\np ::= r q*\nq ::= "bb" [b;]+ | "a" r | [a;]\n'
    'r ::= ";"? [ab]+\n',
    ";;aa": 'root ::= (p s?)+\np ::= r q*\nq ::= [a;] | [ab]\nr ::= ";"\n'
    's ::= r* | "b"?\n',
    ";;;ab": 'root ::= r? q* s\nq ::= r [b;] | [a;]+ "b" | "b" ";"\n'
    'r ::= [a;] [b;]\ns ::= "bb"? | r*\n',
    ";;b;;": 'root ::= q* r\nq ::= r r* | "a"? [a;] | [ab]\nr ::= ";"\n',
    "a;baaba": 'root ::= p+ z\np ::= x y | x\nx ::= "b" | "a"\n'
    'y ::= ";"? | [a;]+\nz ::= "a"\n',
}
"""Texts whose set is not shown every way or value: a loop's stops no one holds,
a stop not tried yet, a second empty match, an arm over the same text."""


Q_LOOP = 'q ::= "a" r | [b;]* "b" | "b" r\n'
EVERY_TEXT = {
    "a-later-loop": (
        "root ::= s? q+ r*\n" + Q_LOOP + "r ::= [a;]\ns ::= [ab]*\n",
        510,
    ),
    "a-later-loop-from-a-rule": (
        'root ::= x q? q+ r*\nx ::= s?\nq ::= [b;]* "b" | "b" | "a" r\n'
        "r ::= [a;]\ns ::= [ab]*\n",
        312,
    ),
    "a-way-taken-back": (
        'root ::= x q? q+\nx ::= s*\nq ::= [b;]* "b" | ";" r\nr ::= [a;]\ns ::= ";"\n',
        184,
    ),
    "a-way-taken-back-by-arms": (
        'root ::= x q? q+\nx ::= s?\nq ::= [ab]+ ";" | ";" r | [a;]* "a"\n'
        "r ::= [a;]+\ns ::= [b;]*\n",
        182,
    ),
    "a-way-that-lives-by-a-stop-not-tried": (
        "# @lexical s\nroot ::= q? r* q*\n"
        'q ::= [ab] [a;]+ | ";" | "a" s\nr ::= [a;]\ns ::= [ab]\n',
        511,
    ),
}
"""Small grammars whose witness handed on a choice it had not proved, and how
many texts up to six characters the predictive engine has to answer."""


def _agrees(grammar: str, text: str) -> bool:
    """Whether the predictive engine gives Earley's answer, or none."""
    predictive, gated = answers(grammar, f"witness-{text}-{len(grammar)}", text)
    return predictive in (DECLINED, gated)


def _asked_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every set passes its bound at the first step that leaves two readings."""
    monkeypatch.setattr(liveset, "SET_MAX", 1)


@pytest.mark.parametrize("text", RIGHT)
def test_the_predictive_engine_answers(text: str) -> None:
    """Earley's model, and no fallback."""
    predictive, gated = answers(RIGHT[text], f"witness-right-{text}", text)
    assert predictive == gated != DECLINED


@pytest.mark.parametrize("asked_at_once", [False, True])
@pytest.mark.parametrize(
    ("text", "grammar"),
    [*RIGHT.items(), *ANOTHER_READING.items(), *NOT_ALL_SHOWN.items()],
)
def test_a_witness_never_answers_otherwise_than_earley(
    monkeypatch: pytest.MonkeyPatch, text: str, grammar: str, asked_at_once: bool
) -> None:
    """Earley's model or refusal, or a decline that asks it."""
    if asked_at_once:
        _asked_at_once(monkeypatch)
    assert _agrees(grammar, text)


@pytest.mark.parametrize("asked_at_once", [False, True])
@pytest.mark.parametrize("name", EVERY_TEXT)
def test_every_short_text_is_earleys(
    monkeypatch: pytest.MonkeyPatch, name: str, asked_at_once: bool
) -> None:
    """Each text up to six characters: Earley's model, or a decline."""
    if asked_at_once:
        _asked_at_once(monkeypatch)
    source, least = EVERY_TEXT[name]
    compiled, product = built(source, f"witness-every-{name}")
    answered = 0
    for length in range(1, 7):
        for text in map("".join, words("ab;", repeat=length)):
            got = predictive_answer(compiled, product, text)
            if got != DECLINED:
                assert got == gated_answer(compiled, product, text), text
                answered += 1
    assert asked_at_once or answered >= least


def _packet(line: str, lines: int) -> str:
    """A packet of ``lines`` equal body lines."""
    return "!P r:@a L2< " + "\\n".join([line] * lines) + " >"


@pytest.mark.parametrize(
    ("view", "line", "lines"),
    [
        *(
            ("plain", line, 64)
            for line in ("x", "ab", "k=v", "a=b c=d", "a: b=c", "T:n=o:a", "a=|b|c")
        ),
        ("plain", "$t [2]{a b}:", 16),
        ("plain", "$t [2]{a b}:", 64),
        ("lex", "$t [2]{a b}:", 64),
        *(
            ("lex", line, 12)
            for line in ("k=v", "a=b c=d", "a: b=c", "T:n=o:a", "a=|b")
        ),
    ],
)
def test_a_packet_of_many_equal_lines_is_answered(
    view: str, line: str, lines: int
) -> None:
    """Every line leaves its value two ends, so a set over the body never meets."""
    got, want = pda_and_earley(vyx_view(view, "witness"), _packet(line, lines))
    assert got == want


@pytest.mark.parametrize("line", ["a: b=c", "a=b c=d", "T:n=o:a", "a=|b|c", "a=|b"])
def test_the_drives_do_not_grow_with_the_lines(
    monkeypatch: pytest.MonkeyPatch, line: str
) -> None:
    """The choices one witness proves answer the lines after it, so twice the
    lines are the same number of drives."""
    drives: list[int] = []
    advance = vars(Sides)["_advance"]

    def counted(self, side, limit):
        drives[-1] += 1
        return advance(self, side, limit)

    monkeypatch.setattr(Sides, "_advance", counted)
    compiled = vyx_view("lex", "witness")
    for lines in (24, 48):
        drives.append(0)
        compiled.parse(_packet(line, lines), cores=1)
    assert drives[0] == drives[1] > 0
