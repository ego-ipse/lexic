"""Ask both engines the same question — the shared parity-test vocabulary.

Every gate and licence test asks the same thing: does the predictive path give
the answer the gated engine gives, on a document chosen to sit on the boundary
the mechanism reads? The rendering of each answer — a model's ``repr``,
:data:`DECLINED` for a ``PdaFail``, :data:`REFUSED` for a text outside the
language — is the fuzz census's, borrowed from :mod:`tools.fuzz_census` so a
change to how an engine is entered breaks one place.
"""

from __future__ import annotations

from lexic.compile import CompiledGrammar, compile_text
from lexic.parsing.products import ModelProduct, model_product
from tools.fuzz_census import DECLINED, REFUSED, gated_answer, predictive_answer

__all__ = ["DECLINED", "REFUSED", "answers", "built"]


def built(source: str, key: str) -> tuple[CompiledGrammar, ModelProduct]:
    """Compile ``source`` and pair it with the model product to parse with."""
    compiled = compile_text(source, cache_key=key)
    return compiled, model_product(compiled.codegen_grammar, compiled.product)


def answers(source: str, key: str, text: str) -> tuple[str, str]:
    """``(predictive, gated)`` for one document, each rendered as a string.

    :param source: The grammar text.
    :param key: The compile cache key.
    :param text: The document both engines are asked about.
    :returns: The predictive answer — a model's ``repr``, :data:`DECLINED` or
        :data:`REFUSED` — beside the gated engine's.
    """
    compiled, product = built(source, key)
    return (
        predictive_answer(compiled, product, text),
        gated_answer(compiled, product, text),
    )
