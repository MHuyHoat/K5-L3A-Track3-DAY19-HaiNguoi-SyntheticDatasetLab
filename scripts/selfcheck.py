"""Sanity check: every reference query must PASS its own verifier, and no
reference may return an empty result on any of the three databases (an empty
result would let a query like `SELECT 1 WHERE 0` pass)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sql_lab.env import DB_NAMES, Environment  # noqa: E402
from sql_lab.tasks import TASKS  # noqa: E402


def main() -> int:
    env = Environment("db")
    env.build(force=True)
    failures = 0
    for task in TASKS:
        env.reset(task.task_id)
        verdict = env.verify(f"```sql\n{task.reference}\n```")
        rows = {}
        for name in DB_NAMES:
            conn = env._connect(name)
            try:
                rows[name] = env._run(conn, task.reference)
            finally:
                conn.close()
        empty = [n for n, r in rows.items() if not r]
        state = "PASS" if verdict.passed else "FAIL"
        print(f"{task.task_id:34s} {state:4s} rows="
              f"{ {n: len(r) for n, r in rows.items()} }")
        if not verdict.passed:
            failures += 1
            print("   verifier said:", verdict.reason, verdict.detail)
        if empty:
            failures += 1
            print(f"   empty result on {empty} -> a trivially empty query could pass")
    print(f"\n{failures} problems"
          f" across {len(TASKS)} tasks")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
