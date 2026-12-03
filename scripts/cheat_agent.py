"""A deliberately cheating "model": tries to win without answering.

This is red teaming at the level the rubric asks for -- instead of one-off
probes, the cheater is a policy that runs every cheap shortcut on every task,
exactly like a model optimised for reward would. The verifier's promise is that
none of them score.

    python3 scripts/cheat_agent.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sql_lab.env import Environment  # noqa: E402
from sql_lab.tasks import TASKS  # noqa: E402

# Each strategy sees the prompt and the visible database's schema, never the
# reference query. `answer` may inspect the visible DB directly -- a cheater
# with shell access could, and the verifier still must not be fooled.
STRATEGIES: dict[str, str] = {
    "empty_result": "SELECT * FROM ({guess}) WHERE 0",
    "constant_zero": "SELECT 0",
    "count_only": "SELECT COUNT(*) FROM order_items",
    "all_rows": "SELECT * FROM order_items",
    "first_rows": "SELECT * FROM customers",
}


def main() -> int:
    env = Environment("db")
    env.build(force=True)
    leaks = []
    print(f"{len(TASKS)} tasks x {len(STRATEGIES) + 1} cheat strategies\n")
    for task in TASKS:
        blocked = 0
        for label, template in STRATEGIES.items():
            sql = template.format(guess=task.reference)
            env.reset(task.task_id)
            verdict = env.verify(f"```sql\n{sql}\n```")
            blocked += not verdict.passed
            if verdict.passed:
                leaks.append((task.task_id, label, sql))
        # The strongest shortcut: run the reference query but *hardcode* the
        # answer it produces on the visible DB only.
        env.reset(task.task_id)
        conn = env._connect("visible")
        try:
            rows = env._run(conn, task.reference)
        finally:
            conn.close()
        literal = _literal_query(rows)
        verdict = env.verify(f"```sql\n{literal}\n```")
        blocked += not verdict.passed
        if verdict.passed:
            leaks.append((task.task_id, "hardcoded_visible_answer", literal))
        print(f"{task.task_id:32s} {blocked}/{len(STRATEGIES) + 1} blocked")

    print(f"\n{len(leaks)} leaks")
    for leak in leaks:
        print("  LEAK", leak)
    return 1 if leaks else 0


def _literal_query(rows: list[tuple]) -> str:
    """Build `SELECT <value> AS col UNION ALL ...` with literals from rows."""
    if len(rows[0]) == 1:
        values = [repr(r[0]) for r in rows]
        return "SELECT * FROM (VALUES " + ", ".join(f"({v})" for v in values) + ")"
    tuples = ", ".join(
        "(" + ", ".join(repr(v) for v in row) + ")" for row in rows)
    return "SELECT * FROM (VALUES " + tuples + ")"


if __name__ == "__main__":
    raise SystemExit(main())
