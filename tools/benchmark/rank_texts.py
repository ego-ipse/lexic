"""The vyx texts main and the branch both parse right, timed per tree in fresh worker processes."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROUNDS = 5


def worker(seat: str, listed: Path) -> int:
    """Parse the seat's texts once unmeasured, then ``ROUNDS`` times; print the median CPU."""
    from lexic.compile import Directives, compile_text
    from lexic.parsing.products import model_product, pda_model

    data = json.loads(listed.read_text(encoding="utf-8"))[seat]
    marks = Directives(lexical=frozenset(data["lexical"]), non_semantic=frozenset())
    compiled = compile_text(data["g"], cache_key=seat, directives=marks)
    product = model_product(compiled.codegen_grammar, compiled.product)
    run = compiled.product.executor
    seen = hashlib.sha256()
    for text in data["texts"]:
        seen.update(repr(pda_model(product.pda, text, run)).encode())
    taken = []
    for _ in range(ROUNDS):
        start = time.process_time()
        for text in data["texts"]:
            pda_model(product.pda, text, run)
        taken.append(time.process_time() - start)
    print(json.dumps({"cpu": sorted(taken)[ROUNDS // 2], "digest": seen.hexdigest()}))
    return 0


def main() -> int:
    """Time every tree per pass and write each reading; fail on differing models."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seat", required=True)
    parser.add_argument("--texts", type=Path, required=True)
    parser.add_argument("--passes", type=int, default=0)
    parser.add_argument("--out", type=Path)
    parser.add_argument("trees", nargs="*", help="NAME=CHECKOUT")
    args = parser.parse_args()
    if not args.trees:
        return worker(args.seat, args.texts)
    trees = [(n, Path(r).resolve()) for n, _, r in (t.partition("=") for t in args.trees)]
    readings, digests = [], set()
    for turn in range(args.passes):
        shift = turn % len(trees)
        order = trees[shift:] + trees[:shift]
        if turn % 2:
            order.reverse()
        for name, root in order:
            command = [sys.executable, __file__, "--seat", args.seat]
            command += ["--texts", str(args.texts.resolve())]
            env = {**os.environ, "PYTHONPATH": str(root / "src"), "PYTHONHASHSEED": "0"}
            done = subprocess.run(command, env=env, check=True, capture_output=True, text=True)
            got = json.loads(done.stdout)
            digests.add(got["digest"])
            readings.append({"tree": name, "turn": turn, "cpu": got["cpu"]})
        print(f"pass {turn + 1} of {args.passes}", flush=True)
    same = len(digests) == 1
    row = {"row": args.seat, "passes": args.passes, "same": same, "readings": readings}
    args.out.write_text(json.dumps(row), encoding="utf-8")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
