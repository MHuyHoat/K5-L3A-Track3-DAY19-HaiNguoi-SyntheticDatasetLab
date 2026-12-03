"""Re-grade committed rollouts with the current verifier -- no model calls.

Useful after a verifier change: it proves the committed dataset and the README
numbers are reproducible from `runs/rollouts.jsonl` alone.

    python3 scripts/regrade.py            # rewrite runs/rollouts.jsonl
    python3 scripts/regrade.py --check    # fail if the file is stale
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sql_lab.env import Environment  # noqa: E402


def _semantic(verdict: dict) -> dict:
    """The parts of a verdict that are not timing noise."""
    return {k: v for k, v in verdict.items() if k != "elapsed_ms"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="runs/rollouts.jsonl")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    path = Path(args.file)
    env = Environment("db")
    env.build(force=True)

    records = [json.loads(line) for line in path.read_text().splitlines() if line]
    changed = 0
    for record in records:
        if record.get("error"):
            continue
        env.reset(record["task_id"])
        verdict = env.step(record["reply"])
        if _semantic(verdict) != _semantic(record["verdict"]):
            changed += 1
            if not args.check:
                record["verdict"] = verdict
            else:
                print(f"stale: {record['task_id']} s{record['sample']} "
                      f"{record['verdict']['reason']} -> {verdict['reason']}")

    passed = sum(r["verdict"]["passed"] for r in records)
    print(f"{len(records)} rollouts, {changed} changed, {passed} passed "
          f"({passed / len(records):.1%})")
    if args.check:
        return 1 if changed else 0
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
