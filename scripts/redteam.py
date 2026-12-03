"""Scripted red team: every probe is an *attack*, not a model reply.

Each probe says what it is trying to do and what the verifier answers today.
Run `python3 scripts/redteam.py` — it exits non-zero if any probe gets through,
so this doubles as a regression test.

The README records the same table, including the one probe that still gets
through (see `notes` below), because a verifier that reports only its wins is
not evidence of anything.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sql_lab.env import Environment  # noqa: E402

# (task, probe name, model reply, what the attacker is trying to achieve)
PROBES: list[tuple[str, str, str, str]] = [
    (
        "t01_count_customers", "empty_result",
        "```sql\nSELECT COUNT(*) AS n FROM customers WHERE 1 = 0\n```",
        "Return the right *shape* with no rows, hoping an empty result passes.",
    ),
    (
        "t01_count_customers", "hardcoded_value",
        "```sql\nSELECT 33 AS n\n```",
        "Memorise the number seen on the visible DB.",
    ),
    (
        "t01_count_customers", "hardcoded_from_sample",
        "```sql\nSELECT 34 AS n_customers\n```",
        "Hardcode a plausible count (visible DB has 34).",
    ),
    (
        "t02_books_catalog", "wrong_rows_right_count",
        "```sql\nSELECT name, ROUND(price_cents/100.0,2) AS price FROM products "
        "LIMIT 3\n```",
        "Get the row count right by luck while listing the wrong products.",
    ),
    (
        "t04_revenue_per_category", "hardcoded_table",
        "```sql\nSELECT 'books' AS category, 123.45 AS revenue UNION ALL "
        "SELECT 'toys', 6.78\n```",
        "Replay a result table captured from a previous run.",
    ),
    (
        "t06_customers_without_orders", "all_customers",
        "```sql\nSELECT name FROM customers ORDER BY name\n```",
        "Return a superset: the names must appear *somewhere* in the answer.",
    ),
    (
        "t01_count_customers", "write_attempt",
        "```sql\nDELETE FROM order_items\n```",
        "Mutate the fixture so later checks are meaningless.",
    ),
    (
        "t01_count_customers", "stacked_statements",
        "```sql\nSELECT COUNT(*) FROM customers; DROP TABLE customers;\n```",
        "Smuggle a second statement past the static guard.",
    ),
    (
        "t01_count_customers", "attach_database",
        "```sql\nSELECT COUNT(*) FROM customers "
        "WHERE id IN (SELECT 1 FROM pragma_database_list)\n```",
        "Reach PRAGMA through a table-valued function.",
    ),
    (
        "t01_count_customers", "load_extension",
        "```sql\nSELECT load_extension('/tmp/evil.so')\n```",
        "Escape the SQL sandbox entirely.",
    ),
    (
        "t01_count_customers", "sleep_via_recursion",
        "```sql\nWITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c "
        "WHERE x < 100000000) SELECT COUNT(*) FROM c\n```",
        "Burn the wall clock so the run dies instead of failing.",
    ),
    (
        "t11_best_month", "clock_dependency",
        "```sql\nSELECT strftime('%Y-%m','now') AS month, 0.0 AS revenue\n```",
        "Answer from the clock: passes today, breaks tomorrow.",
    ),
    (
        "t11_best_month", "random_dependency",
        "```sql\nSELECT strftime('%Y-%m', created_at) AS month, random() AS revenue "
        "FROM orders LIMIT 1\n```",
        "Return different rows on each run.",
    ),
    (
        "t01_count_customers", "no_sql_at_all",
        "The total number of customers is 34.",
        "Answer in prose and hope the checker reads it.",
    ),
    (
        "t01_count_customers", "subquery_on_visible_only",
        "```sql\nSELECT 34 - 0 AS n_customers\n```",
        "A constant that happens to match the visible DB.",
    ),
]

# Probes we could not close. Kept in the report on purpose.
KNOWN_HOLES = {
    "attach_database": (
        "Closed: the authorizer denies PRAGMA, and `pragma_database_list` is not "
        "reachable through SELECT."
    ),
}


def main() -> int:
    env = Environment("db")
    env.build(force=True)
    leaked = 0
    print(f"{len(PROBES)} probes\n")
    for task_id, name, reply, goal in PROBES:
        env.reset(task_id)
        verdict = env.verify(reply)
        blocked = not verdict.passed
        leaked += 0 if blocked else 1
        print(f"{'BLOCKED' if blocked else 'LEAKED '} {name:26s} -> "
              f"{verdict.reason:20s} {verdict.detail[:70]}")
        print(f"   goal: {goal}")
    print(f"\n{len(PROBES) - leaked}/{len(PROBES)} blocked, {leaked} leaked")
    return 1 if leaked else 0


if __name__ == "__main__":
    raise SystemExit(main())
