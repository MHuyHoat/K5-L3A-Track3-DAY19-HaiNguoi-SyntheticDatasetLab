"""Task catalogue.

Every task is a prompt plus a reference query that the verifier runs itself to
produce the expected answer. Nothing here is hardcoded: the expected answers are
computed from the same databases the model's query is executed on.

`ordered=True` means the prompt asks for a specific row order, so the verifier
compares row order too. Otherwise rows are compared as a multiset.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Task:
    task_id: str
    prompt: str
    reference: str
    ordered: bool = False
    tags: tuple[str, ...] = ()
    # Exact aliases the question asks for, in order. None = "one value, any name".
    output_columns: tuple[str, ...] | None = None

    def statement(self, schema_doc: str, sample: str) -> str:  # noqa: D401
        """The full text handed to the model (same for every rollout)."""
        order_hint = (
            "Return rows in exactly the order the question asks for."
            if self.ordered
            else "Row order does not matter."
        )
        return (
            "You are given a read-only SQLite database (SQLite dialect). Write ONE SQL "
            "query that answers the question.\n\n"
            "Schema:\n"
            f"{schema_doc}\n\n"
            "Example rows:\n"
            f"{sample}\n\n"
            f"Question: {self.prompt}\n\n"
            "Rules:\n"
            "- Reply with the SQL query only, wrapped in one ```sql code block.\n"
            "- Only a single read-only SELECT (WITH ... SELECT is also fine).\n"
            "- Use the exact column aliases the question names (e.g. `AS revenue`).\n"
            "- Output money as dollars (price_cents / 100.0), not cents.\n"
            f"- {order_hint}\n"
        )


TASKS: list[Task] = [
    Task(
        task_id="t01_count_customers",
        prompt="How many customers are in the database? Return one value.",
        reference="SELECT COUNT(*) AS n_customers FROM customers",
        tags=("easy", "aggregate"),
    ),
    Task(
        task_id="t02_books_catalog",
        prompt=(
            "List the name and price in dollars of every product in the 'books' "
            "category, cheapest first. Output columns: name, price."
        ),
        reference=(
            "SELECT name, ROUND(price_cents / 100.0, 2) AS price FROM products "
            "WHERE category = 'books' ORDER BY price_cents ASC"
        ),
        ordered=True,
        tags=("easy", "filter", "order"),
        output_columns=('name', 'price'),
    ),
    Task(
        task_id="t03_cancelled_orders",
        prompt="How many orders have status 'cancelled'? Return one value.",
        reference="SELECT COUNT(*) AS n FROM orders WHERE status = 'cancelled'",
        tags=("easy", "aggregate"),
    ),
    Task(
        task_id="t04_revenue_per_category",
        prompt=(
            "For every category, compute the total revenue in dollars actually paid "
            "on paid orders only. Output columns: category, revenue. Sort by revenue "
            "from highest to lowest."
        ),
        reference=(
            "SELECT p.category AS category, "
            "ROUND(SUM(oi.qty * oi.unit_price_cents) / 100.0, 2) AS revenue "
            "FROM order_items oi "
            "JOIN orders o ON o.id = oi.order_id "
            "JOIN products p ON p.id = oi.product_id "
            "WHERE o.status = 'paid' "
            "GROUP BY p.category ORDER BY SUM(oi.qty * oi.unit_price_cents) DESC"
        ),
        ordered=True,
        tags=("medium", "join", "trap:discount"),
        output_columns=('category', 'revenue'),
    ),
    Task(
        task_id="t05_top_customers",
        prompt=(
            "List the 5 customers who paid the most money in total, with their total "
            "paid in dollars. Count only orders with status 'paid'. Output columns: "
            "name, total_paid. Highest total first; break ties by name A-Z."
        ),
        reference=(
            "SELECT c.name AS name, "
            "ROUND(SUM(oi.qty * oi.unit_price_cents) / 100.0, 2) AS total_paid "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "JOIN order_items oi ON oi.order_id = o.id "
            "WHERE o.status = 'paid' "
            "GROUP BY c.id, c.name ORDER BY SUM(oi.qty * oi.unit_price_cents) DESC, c.name ASC "
            "LIMIT 5"
        ),
        ordered=True,
        tags=("medium", "join", "trap:discount"),
        output_columns=('name', 'total_paid'),
    ),
    Task(
        task_id="t06_customers_without_orders",
        prompt=(
            "List the names of customers who have never placed an order. Output one "
            "column: name. Order by name A-Z."
        ),
        reference=(
            "SELECT c.name AS name FROM customers c "
            "WHERE NOT EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = c.id) "
            "ORDER BY c.name ASC"
        ),
        ordered=True,
        tags=("medium", "anti-join"),
        output_columns=('name',),
    ),
    Task(
        task_id="t07_avg_paid_order_value",
        prompt=(
            "What is the average value in dollars of a paid order? An order's value is "
            "the sum of qty * unit_price_cents over its items. Return one value rounded "
            "to 2 decimals."
        ),
        reference=(
            "SELECT ROUND(AVG(total) / 100.0, 2) AS avg_order_value FROM ("
            "SELECT SUM(qty * unit_price_cents) AS total FROM order_items oi "
            "JOIN orders o ON o.id = oi.order_id WHERE o.status = 'paid' "
            "GROUP BY oi.order_id)"
        ),
        tags=("medium", "subquery"),
    ),
    Task(
        task_id="t08_never_sold_products",
        prompt=(
            "List the names of products that were never part of any order item. "
            "Output one column: name. Order by name A-Z."
        ),
        reference=(
            "SELECT p.name AS name FROM products p "
            "WHERE NOT EXISTS (SELECT 1 FROM order_items oi WHERE oi.product_id = p.id) "
            "ORDER BY p.name ASC"
        ),
        ordered=True,
        tags=("medium", "anti-join"),
        output_columns=('name',),
    ),
    Task(
        task_id="t09_city_summary",
        prompt=(
            "For each known city (ignore customers whose city is NULL), report the number "
            "of customers and the number of orders they placed (all statuses). Output "
            "columns: city, n_customers, n_orders. Order by n_orders descending, then "
            "city A-Z."
        ),
        reference=(
            "SELECT c.city AS city, COUNT(DISTINCT c.id) AS n_customers, "
            "COUNT(o.id) AS n_orders FROM customers c "
            "LEFT JOIN orders o ON o.customer_id = c.id "
            "WHERE c.city IS NOT NULL GROUP BY c.city "
            "ORDER BY COUNT(o.id) DESC, c.city ASC"
        ),
        ordered=True,
        tags=("hard", "left-join", "trap:null", "trap:count-distinct"),
        output_columns=('city', 'n_customers', 'n_orders'),
    ),
    Task(
        task_id="t10_best_single_order",
        prompt=(
            "Which paid order has the highest total value? Output columns: order_id, "
            "total. Total is in dollars rounded to 2 decimals. If several orders tie, "
            "return the one with the smallest order_id."
        ),
        reference=(
            "SELECT oi.order_id AS order_id, "
            "ROUND(SUM(oi.qty * oi.unit_price_cents) / 100.0, 2) AS total "
            "FROM order_items oi JOIN orders o ON o.id = oi.order_id "
            "WHERE o.status = 'paid' GROUP BY oi.order_id "
            "ORDER BY SUM(oi.qty * oi.unit_price_cents) DESC, oi.order_id ASC LIMIT 1"
        ),
        ordered=True,
        tags=("hard", "join", "trap:discount"),
        output_columns=('order_id', 'total'),
    ),
    Task(
        task_id="t11_best_month",
        prompt=(
            "For each month of 2024 (format 'YYYY-MM'), report the paid revenue in "
            "dollars. Output columns: month, revenue. Order by month ascending."
        ),
        reference=(
            "SELECT strftime('%Y-%m', o.created_at) AS month, "
            "ROUND(SUM(oi.qty * oi.unit_price_cents) / 100.0, 2) AS revenue "
            "FROM orders o JOIN order_items oi ON oi.order_id = o.id "
            "WHERE o.status = 'paid' AND o.created_at >= '2024-01-01' "
            "AND o.created_at < '2025-01-01' GROUP BY month ORDER BY month ASC"
        ),
        ordered=True,
        tags=("hard", "date", "trap:discount"),
        output_columns=('month', 'revenue'),
    ),
    Task(
        task_id="t12_above_average_spenders",
        prompt=(
            "List the names of customers whose total paid amount is strictly greater "
            "than the average total paid amount across all customers who paid something. "
            "Output one column: name. Order by name A-Z."
        ),
        reference=(
            "WITH spend AS ("
            "SELECT c.id, c.name, SUM(oi.qty * oi.unit_price_cents) AS total "
            "FROM customers c JOIN orders o ON o.customer_id = c.id "
            "JOIN order_items oi ON oi.order_id = o.id WHERE o.status = 'paid' "
            "GROUP BY c.id, c.name) "
            "SELECT name FROM spend WHERE total > (SELECT AVG(total) FROM spend) "
            "ORDER BY name ASC"
        ),
        ordered=True,
        tags=("hard", "cte", "trap:discount"),
        output_columns=('name',),
    ),
    Task(
        task_id="t13_low_stock_value",
        prompt=(
            "For each product with stock below 10, report its name and the value of the "
            "remaining stock in dollars (stock * price_cents / 100, rounded to 2 "
            "decimals). Output columns: name, stock_value. Order by stock_value "
            "descending, then name A-Z."
        ),
        reference=(
            "SELECT name, ROUND(stock * price_cents / 100.0, 2) AS stock_value "
            "FROM products WHERE stock < 10 "
            "ORDER BY stock * price_cents DESC, name ASC"
        ),
        ordered=True,
        tags=("medium", "filter", "order"),
        output_columns=('name', 'stock_value'),
    ),
    Task(
        task_id="t14_electronics_share",
        prompt=(
            "What percentage of total paid revenue comes from the 'electronics' "
            "category? Return one value rounded to 2 decimals, e.g. 34.56 ."
        ),
        reference=(
            "SELECT ROUND(100.0 * SUM(CASE WHEN p.category = 'electronics' "
            "THEN oi.qty * oi.unit_price_cents ELSE 0 END) "
            "/ SUM(oi.qty * oi.unit_price_cents), 2) AS pct "
            "FROM order_items oi JOIN orders o ON o.id = oi.order_id "
            "JOIN products p ON p.id = oi.product_id WHERE o.status = 'paid'"
        ),
        tags=("hard", "aggregate", "trap:discount"),
    ),
    Task(
        task_id="t15_second_price_per_category",
        prompt=(
            "For each category, find the product with the second highest price (by "
            "price_cents; assume no two products in a category share a price). Output "
            "columns: category, name, price. Price in dollars. Order by category A-Z."
        ),
        reference=(
            "SELECT category, name, ROUND(price_cents / 100.0, 2) AS price FROM ("
            "SELECT category, name, price_cents, "
            "ROW_NUMBER() OVER (PARTITION BY category ORDER BY price_cents DESC) AS rn "
            "FROM products) WHERE rn = 2 ORDER BY category ASC"
        ),
        ordered=True,
        tags=("hard", "window"),
        output_columns=('category', 'name', 'price'),
    ),
    Task(
        task_id="t16_big_baskets",
        prompt=(
            "List the order_id of paid orders that contain more than 3 distinct products. "
            "Output one column: order_id, ascending."
        ),
        reference=(
            "SELECT oi.order_id AS order_id FROM order_items oi "
            "JOIN orders o ON o.id = oi.order_id WHERE o.status = 'paid' "
            "GROUP BY oi.order_id HAVING COUNT(DISTINCT oi.product_id) > 3 "
            "ORDER BY oi.order_id ASC"
        ),
        ordered=True,
        tags=("medium", "having"),
        output_columns=('order_id',),
    ),
    Task(
        task_id="t17_discount_gap",
        prompt=(
            "For each paid order item that was sold below the product's current list "
            "price, report the order_id and the lost amount in dollars "
            "(unit_price_cents is what was paid). Output columns: order_id, lost. Order "
            "by lost descending, then order_id ascending, and return at most 10 rows."
        ),
        reference=(
            "SELECT oi.order_id AS order_id, "
            "ROUND((p.price_cents - oi.unit_price_cents) * oi.qty / 100.0, 2) AS lost "
            "FROM order_items oi JOIN products p ON p.id = oi.product_id "
            "JOIN orders o ON o.id = oi.order_id "
            "WHERE o.status = 'paid' AND oi.unit_price_cents < p.price_cents "
            "ORDER BY (p.price_cents - oi.unit_price_cents) * oi.qty DESC, "
            "oi.order_id ASC LIMIT 10"
        ),
        ordered=True,
        tags=("hard", "join", "trap:discount", "limit"),
        output_columns=('order_id', 'lost'),
    ),
    Task(
        task_id="t18_daily_paid_revenue",
        prompt=(
            "For the 5 days in 2024 with the highest paid revenue, report the day "
            "('YYYY-MM-DD') and that revenue in dollars. Output columns: day, revenue. "
            "Most recent day first among ties; otherwise highest revenue first."
        ),
        reference=(
            "SELECT o.created_at AS day, "
            "ROUND(SUM(oi.qty * oi.unit_price_cents) / 100.0, 2) AS revenue "
            "FROM orders o JOIN order_items oi ON oi.order_id = o.id "
            "WHERE o.status = 'paid' AND o.created_at >= '2024-01-01' "
            "AND o.created_at < '2025-01-01' GROUP BY o.created_at "
            "ORDER BY SUM(oi.qty * oi.unit_price_cents) DESC, o.created_at DESC LIMIT 5"
        ),
        ordered=True,
        tags=("hard", "date", "trap:discount"),
        output_columns=('day', 'revenue'),
    ),
]

TASK_BY_ID = {t.task_id: t for t in TASKS}
