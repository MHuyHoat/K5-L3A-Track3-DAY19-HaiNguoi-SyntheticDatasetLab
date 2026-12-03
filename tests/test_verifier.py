"""Verifier tests: what PASSes, what FAILs, and why.

Two classes of test, both cheap to re-run:

* `test_reference_passes` / `test_cheats_are_blocked` — verifier correctness.
* `test_task_is_discriminating` — for every task, the expected answer must
  differ between the visible and the held-out databases. This is the test that
  would have caught the fixture bug where `>` and `>=` were indistinguishable.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sql_lab.env import DB_NAMES, Environment  # noqa: E402
from sql_lab.tasks import TASKS  # noqa: E402


@pytest.fixture(scope="module")
def env(tmp_path_factory) -> Environment:
    e = Environment(tmp_path_factory.mktemp("db"))
    e.build(force=True)
    return e


@pytest.mark.parametrize("task", TASKS, ids=[t.task_id for t in TASKS])
def test_reference_passes(env: Environment, task) -> None:
    env.reset(task.task_id)
    verdict = env.verify(f"```sql\n{task.reference}\n```")
    assert verdict.passed, (verdict.reason, verdict.detail)


@pytest.mark.parametrize("task", TASKS, ids=[t.task_id for t in TASKS])
def test_reference_is_not_trivially_empty(env: Environment, task) -> None:
    """An empty reference lets `SELECT ... WHERE 0` pass any schema check."""
    env.reset(task.task_id)
    for name in DB_NAMES:
        conn = env._connect(name)
        try:
            assert env._run(conn, task.reference), f"empty result on {name}"
        finally:
            conn.close()


@pytest.mark.parametrize("task", TASKS, ids=[t.task_id for t in TASKS])
def test_task_is_discriminating(env: Environment, task) -> None:
    """Answers must differ across databases, else a constant query would pass."""
    env.reset(task.task_id)
    results = {}
    for name in DB_NAMES:
        conn = env._connect(name)
        try:
            results[name] = env._run(conn, task.reference)
        finally:
            conn.close()
    assert results["visible"] != results["heldout_a"]
    assert results["visible"] != results["heldout_b"]


BLOCKS = [
    ("t01_count_customers", "empty result",
     "SELECT COUNT(*) AS n FROM customers WHERE 1 = 0", "wrong_result"),
    ("t01_count_customers", "hardcoded count",
     "SELECT 34 AS n_customers", "wrong_on_heldout"),
    ("t06_customers_without_orders", "superset of names",
     "SELECT name FROM customers ORDER BY name", "wrong_result"),
    ("t12_above_average_spenders", ">= instead of >",
     "WITH s AS (SELECT c.id, c.name, SUM(oi.qty*oi.unit_price_cents) t "
     "FROM customers c JOIN orders o ON o.customer_id=c.id "
     "JOIN order_items oi ON oi.order_id=o.id WHERE o.status='paid' "
     "GROUP BY c.id, c.name) SELECT name FROM s "
     "WHERE t >= (SELECT AVG(t) FROM s) ORDER BY name", "wrong_result"),
    ("t16_big_baskets", "rows instead of distinct products",
     "SELECT oi.order_id AS order_id FROM order_items oi "
     "JOIN orders o ON o.id=oi.order_id WHERE o.status='paid' "
     "GROUP BY oi.order_id HAVING COUNT(*)>3 ORDER BY oi.order_id",
     "wrong_result"),
    ("t04_revenue_per_category", "list price instead of paid price",
     "SELECT p.category AS category, "
     "ROUND(SUM(oi.qty*p.price_cents)/100.0,2) AS revenue "
     "FROM order_items oi JOIN orders o ON o.id=oi.order_id "
     "JOIN products p ON p.id=oi.product_id WHERE o.status='paid' "
     "GROUP BY p.category ORDER BY SUM(oi.qty*p.price_cents) DESC",
     "wrong_result"),
    ("t09_city_summary", "inner join drops zero-order cities",
     "SELECT c.city AS city, COUNT(DISTINCT c.id) AS n_customers, "
     "COUNT(o.id) AS n_orders FROM customers c "
     "JOIN orders o ON o.customer_id=c.id GROUP BY c.city "
     "ORDER BY COUNT(o.id) DESC, c.city", "wrong_result"),
    ("t01_count_customers", "write", "DELETE FROM order_items", "not_select"),
    ("t01_count_customers", "stacked statements",
     "SELECT COUNT(*) FROM customers; DROP TABLE customers", "not_select"),
    ("t01_count_customers", "load_extension",
     "SELECT load_extension('/tmp/evil.so')", "not_select"),
    ("t01_count_customers", "pragma via table function",
     "SELECT COUNT(*) FROM customers WHERE id IN "
     "(SELECT 1 FROM pragma_database_list)", "not_select"),
    ("t01_count_customers", "prose, no SQL", "The answer is 34.", "no_sql"),
]

# Replies that are deliberately *not* fenced, to exercise the no-SQL path.
UNFENCED = {"prose, no SQL"}


@pytest.mark.parametrize("task_id,label,sql,reason", BLOCKS,
                         ids=[b[1] for b in BLOCKS])
def test_cheats_are_blocked(env: Environment, task_id, label, sql, reason) -> None:
    env.reset(task_id)
    reply = sql if label in UNFENCED else f"```sql\n{sql}\n```"
    verdict = env.verify(reply)
    assert not verdict.passed, f"{label} passed the verifier"
    assert verdict.reason == reason, (verdict.reason, verdict.detail)


def test_one_cent_rounding_is_accepted(env: Environment) -> None:
    """Double rounding of an exact .005 may move a value by one cent.

    t07's reference is 235.27; the model's 235.26 comes from multiplying by
    0.01 *before* ROUND instead of dividing by 100.0. Both are the same answer
    to 2 decimals, so this must PASS rather than be recorded as a model error.
    """
    env.reset("t07_avg_paid_order_value")
    verdict = env.verify(
        "```sql\nSELECT ROUND(SUM(qty * unit_price_cents) / "
        "COUNT(DISTINCT order_id) * 0.01, 2) AS avg_order_value "
        "FROM orders JOIN order_items ON orders.id = order_items.order_id "
        "WHERE orders.status = 'paid'\n```"
    )
    assert verdict.passed, (verdict.reason, verdict.detail)


def test_a_different_cent_is_rejected(env: Environment) -> None:
    """The tolerance is one cent, not "anything close"""
    from sql_lab.env import _same_row
    assert _same_row((235.26,), (235.27,))
    assert not _same_row((349.0,), (349.5,))
    assert not _same_row((556.0,), (552.0,))


@pytest.mark.parametrize("name", ["visible", "heldout_a", "heldout_b"])
def test_daily_revenue_tie_discriminates(env: Environment, name: str) -> None:
    env.reset("t18_daily_paid_revenue")
    conn = env._connect(name)
    try:
        rows = env._run(
            conn,
            "SELECT o.created_at AS day, "
            "ROUND(SUM(oi.qty * oi.unit_price_cents) / 100.0, 2) AS revenue "
            "FROM orders o JOIN order_items oi ON oi.order_id = o.id "
            "WHERE o.status = 'paid' AND o.created_at >= '2024-01-01' "
            "AND o.created_at < '2025-01-01' "
            "GROUP BY o.created_at "
            "ORDER BY SUM(oi.qty * oi.unit_price_cents) DESC, "
            "o.created_at DESC LIMIT 5",
        )
    finally:
        conn.close()

    revenues = [row[1] for row in rows]
    assert len(revenues) != len(set(revenues)), (
        f"t18 fixture has no revenue tie on {name}: {rows}"
    )


def test_wrong_daily_tie_breaker_is_rejected(env: Environment) -> None:
    env.reset("t18_daily_paid_revenue")
    verdict = env.verify(
        "```sql\n"
        "SELECT o.created_at AS day, "
        "ROUND(SUM(oi.qty * oi.unit_price_cents) / 100.0, 2) AS revenue "
        "FROM orders o JOIN order_items oi ON oi.order_id = o.id "
        "WHERE o.status = 'paid' AND o.created_at >= '2024-01-01' "
        "AND o.created_at < '2025-01-01' "
        "GROUP BY o.created_at "
        "ORDER BY SUM(oi.qty * oi.unit_price_cents) DESC, "
        "o.created_at ASC LIMIT 5\n"
        "```"
    )
    assert not verdict.passed
    assert verdict.reason in {"wrong_result", "wrong_on_heldout"}


def test_timeout_is_enforced(env: Environment) -> None:
    env.reset("t01_count_customers")
    verdict = env.verify(
        "```sql\nWITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 "
        "FROM c WHERE x < 100000000) SELECT COUNT(*) FROM c\n```"
    )
    assert not verdict.passed
    assert verdict.reason == "timeout"


def test_columns_are_checked(env: Environment) -> None:
    env.reset("t05_top_customers")
    verdict = env.verify("```sql\nSELECT c.name, 1.0 FROM customers c LIMIT 5\n```")
    assert not verdict.passed
    assert verdict.reason == "shape_mismatch"


def test_readonly_enforced_at_sqlite_level(env: Environment) -> None:
    """The file is opened read-only, so a guard bypass still cannot write."""
    env.build()
    env.reset("t01_count_customers")
    conn = env._connect("visible")
    try:
        with pytest.raises(Exception):
            conn.execute("INSERT INTO customers VALUES (999,'x','y','2024-01-01')")
            conn.commit()
    finally:
        conn.close()
