# `parsing/pda/runtime/kernel/deferral` — the deferral

A loop whose stop set a later iteration may need (`analysis/conflicts.py`
marks it deferred) runs longest on the hot path, and the deferring kernel
remembers where it could have stopped instead. The plain kernel carries none
of it: the two classes here, `Resuming` (`resume.py`) under `Deferring`
(`deferring.py`), override the kernel's span match, iteration settle, arm
settle, the attempt's failing compose branch (`_other_ends`) and the sub-run's
miss (`_missed`), with the records both work on in `parks.py`.

## `parks.py`

The park — a snapshot by reference of the stack where an owner's span held a
candidate stop, the chain of holders it was made under, and its memo: the
side it was made inside, its candidates, its dead key. `DeferralState` is one
parse's deferral: the candidate positions found once at entry, the parks
pending, which sub-run owns which, the drained-state memo, and the live set's
lanes and lineages (`SetState`).

## `resume.py`

`Resuming` resumes. A sub-run that missed, or a run that died, takes the
parks its scope owns youngest first, re-runs each owner bounded at a
candidate (the stop), and drives on from there — in place for the run or a
sub-run, as a side of the live set where the death was a reading's. A park
made inside a revived side carries that side's reading, so a split it meets
ranks against the right levels.

## `deferring.py`

`Deferring` is the kernel that parks and the live-set lanes that carry parks
through a set: a park is pruned with the iteration or arm that is not kept, a
reading that dies with a lane revives from it after the step (the drive knows
the step's readings by their sides), a reading that splits passes
its lane to its children's lineage, a reading merged into another lives on
as the one kept, its lanes waiting with it, and a value question inside a revived
reading is held for the rank rather than refused.
