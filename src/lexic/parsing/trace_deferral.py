"""The watched deferring kernels — :class:`~lexic.parsing.trace.WatchedKernel`'s
account, of a drive that parks and resumes; imported on the first watched parse
that defers, as the unwatched pair is."""

from __future__ import annotations

from lexic.parsing.pda.runtime.kernel.deferral.deferring import Deferring
from lexic.parsing.pda.runtime.kernel.deferral.parks import DEFERRING_SLOTS
from lexic.parsing.pda.runtime.kernel.driver import PdaKernel
from lexic.parsing.trace import WatchedKernel

__all__ = ["WatchedDeferringKernel", "WatchedDeferringNestingKernel"]


class WatchedDeferringKernel[M](WatchedKernel[M], Deferring[M]):
    """The watched kernel of a deferring parse: the same account, of a drive
    that parks and resumes, so a watched run answers as the unwatched one."""

    __slots__ = DEFERRING_SLOTS


class WatchedDeferringNestingKernel[M](WatchedKernel[M], Deferring[M]):
    """The watched deferring kernel of a program whose sub-runs nest past the
    in-place depth: the same account, of the counted drive."""

    __slots__ = DEFERRING_SLOTS
    _sub_drive = PdaKernel.counted_drive
