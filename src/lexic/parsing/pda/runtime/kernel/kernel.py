"""The parse entry — the kernel family, picked per program and per text.

The kernel package's import surface. A parse runs one of four kernels. The
plain :class:`~lexic.parsing.pda.runtime.kernel.driver.PdaKernel` walks the
flat program; the counted :class:`~.driver.NestingKernel` is its variant for
a program whose attempt sub-runs nest past the in-place depth
(:attr:`~lexic.parsing.pda.compiler.program.flatten.PdaProgram.nests`); the
DEFERRING kernel (:mod:`~lexic.parsing.pda.runtime.kernel.deferral`) runs a
program that defers a loop's stops on a text that holds a candidate stop
(:attr:`~lexic.parsing.pda.compiler.program.flatten.PdaProgram.deferral`),
and its counted variant the same where the program nests. A text that holds
no candidate runs the plain kernel, and pays nothing for the deferral.
:func:`kernel_for` makes that pick from a :class:`KernelFamily`, one for the
unwatched kernels here and one for the watched ones
(:mod:`~lexic.parsing.trace`); :func:`pda_model` is the parse.

:class:`PdaFail` is internal to :mod:`lexic.parsing` — the compile seam catches
it and retries on the full engine, which owns the user-facing diagnostics.
"""

from __future__ import annotations

from typing import NamedTuple

from lexic.parsing.earley.kernel.forest.support.ambiguity import (
    DEFAULT_CONFIG,
    ParseConfig,
)
from lexic.parsing.pda.compiler.tables import PdaTables
from lexic.parsing.pda.core.errors import PdaFail
from lexic.parsing.pda.runtime.kernel.deferral.deferring import Deferring
from lexic.parsing.pda.runtime.kernel.deferral.parks import DEFERRING_SLOTS
from lexic.parsing.pda.runtime.kernel.driver import NestingKernel, PdaKernel
from lexic.parsing.product import ProductExecutor

__all__ = [
    "KERNELS",
    "DeferringKernel",
    "DeferringNestingKernel",
    "KernelFamily",
    "NestingKernel",
    "PdaFail",
    "PdaKernel",
    "kernel_for",
    "pda_model",
]


class DeferringKernel[M](Deferring[M]):
    """The kernel of a program that defers a loop's stops, on a text that
    holds a candidate stop (:class:`~.deferral.deferring.Deferring`)."""

    __slots__ = DEFERRING_SLOTS


class DeferringNestingKernel[M](Deferring[M]):
    """The deferring kernel of a program whose sub-runs nest past the
    in-place depth: the counted drive, parking and resuming."""

    __slots__ = DEFERRING_SLOTS
    _sub_drive = PdaKernel.counted_drive


class KernelFamily[K](NamedTuple):
    """The four kernels a parse picks among — one family for the plain
    kernels, one for the watched ones.

    :ivar plain: The kernel of a program that neither nests nor defers.
    :ivar nesting: Its counted variant (:attr:`PdaProgram.nests`).
    :ivar deferring: The kernel of a deferring program on a deferring text.
    :ivar deferring_nesting: Its counted variant.
    """

    plain: type[K]
    nesting: type[K]
    deferring: type[K]
    deferring_nesting: type[K]


KERNELS: KernelFamily[PdaKernel] = KernelFamily(
    PdaKernel, NestingKernel, DeferringKernel, DeferringNestingKernel
)
"""The unwatched kernels."""


def kernel_for[K](tables: PdaTables, text: str, family: KernelFamily[K]) -> type[K]:
    """The kernel class a parse of ``text`` over ``tables`` runs, from
    ``family``: a deferring one where the program defers and the text holds a
    candidate stop (:meth:`~.deferral.Deferral.positions`), and a nesting one
    where the program's sub-runs nest past the in-place depth."""
    program = tables.program
    deferral = program.deferral
    if deferral is not None and deferral.positions(text):
        return family.deferring_nesting if program.nests else family.deferring
    return family.nesting if program.nests else family.plain


def pda_model[M](
    tables: PdaTables,
    text: str,
    executor: ProductExecutor[M] | None = None,
    *,
    config: ParseConfig = DEFAULT_CONFIG,
) -> M:
    """Parse ``text`` with the predictive runtime and build its model.

    :param tables: The compiled predictive-parser tables.
    :param text: The input to parse.
    :param executor: The full-grammar product completion used by island
        sub-parses; ``None`` makes any island reference raise :class:`PdaFail`.
    :param config: The resolver and split decider for island parses.
    :returns: The start rule's model instance.
    :raises PdaFail: When the deterministic path cannot complete.
    """
    kernel = kernel_for(tables, text, KERNELS)
    return kernel(tables, text, executor, config=config).run()
