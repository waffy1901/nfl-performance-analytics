"""Run or grade the NFL data contracts skill evals."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from skill_eval import main

    raise SystemExit(main("nfl-data-contracts"))
