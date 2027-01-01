# `parsing/pda/runtime/kernel/verdicts/witness` — one drive that settles a set

A live set (`../liveset.py`) that grows or passes a bound asks whether its last
way lives and is the one the gated engine keeps.

## `witness.py`

Drives that way once to the end of the text, taking the most at every boundary
instead of splitting, and says what the drive found: the way, and the answers
for the boundaries after it. Where a boundary stands in a frame that began since,
the drive goes on from a fork of the stack, a leg of its own, whose ledger holds
that frame.

## `endings.py`

`Endings` reads where the frames of a boundary's stack end on such a drive, and
whether another way could end one of them later. It says which way outlasts the
others and which of the drive's own choices are proved.

## `reach.py`

Reads forward, place by place, what a stack's frames have left, from a choice to
where one way ended them: where nothing can read the character there, no way
ends them later. Bounded in text and in depth; past a bound it says nothing.
