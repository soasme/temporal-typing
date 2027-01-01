"""Fuzz the front-end's refusal of a value held twice: random bodies, run as Python and as a checker that copies each value.

Each round makes a specification of two actions from statements that put a
list, set or dict under a second name or inside a container, and changes one
in place (tests/test_sharing.py). If Python and the copying checker end in
different states, the front-end must refuse the source.

    python fuzz/sharing.py --rounds 3000 --seed 1
"""

from __future__ import annotations

import argparse
import random
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from temporal_typing.frontend import load  # noqa: E402
from tests.test_sharing import differs, program  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    rng = random.Random(args.seed)
    missed = 0
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "case.py"
        for _ in range(args.rounds):
            source, pools = program(rng)
            path.write_text(source, encoding="utf-8")
            if differs(source) and not load([path]).errors:
                missed += 1
                print(f"read, but Python and a copying checker run it differently: {pools}")
    print(f"{args.rounds} rounds, {missed} missed")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
