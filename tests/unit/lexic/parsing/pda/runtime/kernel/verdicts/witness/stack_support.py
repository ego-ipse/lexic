"""Arms and frames built by hand, for the tests of what a stack has left to read."""

from __future__ import annotations

from lexic.parsing.pda.compiler.program.flatten import FlatArm, FlatClone
from lexic.parsing.pda.compiler.program.gating import KWindowSelect
from lexic.parsing.pda.compiler.program.opcodes import OP_REF
from lexic.parsing.pda.core.scanner import ScanGate
from lexic.parsing.pda.runtime.build import Frame
from tests.unit.lexic.parsing.pda.runtime.flat_support import flat_arm, flat_clone

type Load = str | tuple[str, bool] | FlatClone[str]
type Item = tuple[int, Load, int, int]
"""``(op-code, payload, low, high)``."""

OPEN: Item = (OP_REF, "", 1, 1)
"""The item a frame stands in: what follows it is read, never itself."""
LOOP: Item = (OP_REF, "", 1, -1)
"""The same, repeating."""


def arm_of(*items: Item) -> FlatArm:
    """An arm of ``items``."""
    kinds, payloads, los, his = zip(*items)
    return flat_arm(len(items), kinds=kinds, payloads=payloads, los=los, his=his)


def frame_of(*items: Item) -> Frame[str]:
    """A frame standing in the first of ``items``."""
    clone: FlatClone[str] = flat_clone()
    return Frame(arm_of(*items), [], clone, 0)


def group_of(*items: Item) -> FlatClone[str]:
    """A clone of one arm, entered without a choice."""
    return flat_clone(entry=arm_of(*items))


type Lane = FlatArm | Attempt | KWindowSelect | ScanGate
type Attempt = tuple[tuple[str, bool], tuple[FlatArm, ...]]


def selecting(*arms: FlatArm | FlatClone[str], **also: Lane) -> FlatClone[str]:
    """A clone whose next character selects one of ``arms``, unless a lane in
    ``also`` has a say."""
    selectors = tuple((frozenset(str(k)), False, arm) for k, arm in enumerate(arms))
    lanes = dict.fromkeys(("default", "attempt", "wide_selectors", "struct_arm"))
    return flat_clone(selectors=selectors, **{**lanes, **also})
