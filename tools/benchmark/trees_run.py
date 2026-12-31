"""One runner, one vyx row: every tree timed in a fresh worker process per pass."""

import argparse
import json
import sys
from pathlib import Path

from tools.benchmark.execution.isolation import Job, RowRequest, run_job


def main() -> int:
    """Time the trees, write every reading, and fail on a differing product."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--row", required=True)
    parser.add_argument("--passes", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("trees", nargs="+", help="NAME=CHECKOUT")
    args = parser.parse_args()
    trees = [
        (name, Path(root).resolve())
        for name, _, root in (one.partition("=") for one in args.trees)
    ]
    cores = 4 if args.row == "lexic-mt" else None
    request = RowRequest("vyx", args.row, 5, cores, False)
    readings: list[dict[str, str | int | float | bool | None]] = []
    products: set[tuple[str, str]] = set()
    for turn in range(args.passes):
        shift = turn % len(trees)
        order = trees[shift:] + trees[:shift]
        if turn % 2:
            order.reverse()
        for place, (name, root) in enumerate(order):
            result = run_job(Job(f"{name}/{turn}", request, root))
            if not result.observations:
                print(f"{name}: no reading: {result.refusal}", file=sys.stderr)
                return 1
            seen = result.observations[0]
            products.add((seen.result_digest, seen.shape_digest))
            readings.append(
                {
                    "tree": name,
                    "turn": turn,
                    "place": place,
                    "cpu": seen.cpu,
                    "wall": seen.wall,
                    "collections": seen.collections,
                    "engaged": seen.engaged,
                    "split": seen.split_digest,
                }
            )
        print(f"pass {turn + 1} of {args.passes}", flush=True)
    args.out.write_text(
        json.dumps(
            {"row": args.row, "passes": args.passes, "same": len(products) == 1,
             "readings": readings}
        ),
        encoding="utf-8",
    )
    return 0 if len(products) == 1 else 1


if __name__ == "__main__":
    sys.exit(main())
