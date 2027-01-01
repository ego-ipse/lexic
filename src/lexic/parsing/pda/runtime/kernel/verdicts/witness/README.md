# `parsing/pda/runtime/kernel/verdicts/witness` — one drive that settles a set

A live set (`../liveset.py`) that grows or passes a bound asks whether its last
way lives and is the one the gated engine keeps.

## `witness.py`

Drives that way once to the end of the text, taking the most at every boundary
instead of splitting, and says what the drive found: the way, and the answers
for the boundaries after it.

## `endings.py`

`Endings` reads where the frames of a boundary's stack end on such a drive, and
whether another way could end one of them later. It says which way outlasts the
others and which of the drive's own choices are proved.
