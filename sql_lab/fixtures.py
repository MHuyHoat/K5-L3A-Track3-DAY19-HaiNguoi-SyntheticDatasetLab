"""Deterministic SQLite fixtures for the shop environment.

Three databases are generated from one generator with different seeds:
`visible` (the one the model is told about) plus two held-out databases that
only the verifier sees. A query that hardcodes numbers observed on `visible`
therefore breaks on the held-out ones.
"""

from __future__ import annotations

import random
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE customers (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    city       TEXT,                 -- nullable on purpose
    created_at TEXT NOT NULL         -- 'YYYY-MM-DD'
);

CREATE TABLE products (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    category   TEXT NOT NULL,
    price_cents INTEGER NOT NULL,    -- current list price, integer cents
    stock      INTEGER NOT NULL
);

CREATE TABLE orders (
    id          INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    created_at  TEXT NOT NULL,       -- 'YYYY-MM-DD'
    status      TEXT NOT NULL CHECK (status IN ('paid', 'pending', 'cancelled'))
);

CREATE TABLE order_items (
    id               INTEGER PRIMARY KEY,
    order_id         INTEGER NOT NULL REFERENCES orders(id),
    product_id       INTEGER NOT NULL REFERENCES products(id),
    qty              INTEGER NOT NULL,
    unit_price_cents INTEGER NOT NULL  -- price actually paid, may be discounted
);
"""

SCHEMA_DOC = """\
customers(id INTEGER, name TEXT, city TEXT NULL, created_at TEXT 'YYYY-MM-DD')
products(id INTEGER, name TEXT, category TEXT, price_cents INTEGER, stock INTEGER)
orders(id INTEGER, customer_id INTEGER, created_at TEXT 'YYYY-MM-DD',
       status TEXT IN ('paid','pending','cancelled'))
order_items(id INTEGER, order_id INTEGER, product_id INTEGER, qty INTEGER,
            unit_price_cents INTEGER)
Foreign keys: orders.customer_id -> customers.id,
              order_items.order_id -> orders.id,
              order_items.product_id -> products.id
Money is stored as INTEGER cents everywhere (100 cents = 1.00)."""

CATEGORIES = ["books", "electronics", "garden", "kitchen", "toys"]
CITIES = ["Hanoi", "Da Nang", "Ho Chi Minh", "Hue", "Can Tho", "Hai Phong"]
GIVEN = ["An", "Binh", "Chi", "Dung", "Giang", "Hoa", "Khanh", "Linh",
         "Minh", "Nam", "Oanh", "Phuc", "Quang", "Sinh", "Trang", "Uyen",
         "Viet", "Xuan", "Yen", "Zung"]
SURNAMES = ["Nguyen", "Tran", "Le", "Pham", "Hoang", "Vu", "Dang", "Bui"]


def _date(rng: random.Random) -> str:
    """A random day between 2023-01-01 and 2024-12-31."""
    month, day = rng.randint(1, 12), rng.randint(1, 28)
    return f"{rng.choice([2023, 2023, 2024, 2024])}-{month:02d}-{day:02d}"


def generate(seed: int) -> sqlite3.Connection:
    """Build one shop database in memory from `seed`."""
    rng = random.Random(seed)
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA)

    n_customers = 22 + 4 * seed
    n_products = 11 + 2 * seed
    n_orders = 55 + 7 * seed

    customers = []
    for i in range(1, n_customers + 1):
        name = f"{SURNAMES[i % len(SURNAMES)]} {GIVEN[(i * 3 + seed) % len(GIVEN)]}{i:02d}"
        city = None if i in (3, 7) else CITIES[(i + seed) % len(CITIES)]
        customers.append((i, name, city, _date(rng)))
    conn.executemany("INSERT INTO customers VALUES (?,?,?,?)", customers)

    # Prices are unique inside a category so "second highest price" is
    # unambiguous, and the last two products are deliberately never ordered.
    products, used = [], {c: set() for c in CATEGORIES}
    for i in range(1, n_products + 1):
        category = CATEGORIES[i % len(CATEGORIES)]
        while True:
            price = rng.randrange(500, 12000, 50)
            if price not in used[category]:
                used[category].add(price)
                break
        stock = rng.choice([0, 3, 5, 8, 40, 60, 90, 120])
        products.append((i, f"product_{i:02d}", category, price, stock))
    conn.executemany("INSERT INTO products VALUES (?,?,?,?,?)", products)

    statuses = ["paid"] * 7 + ["pending", "cancelled", "paid"]
    orders = []
    for i in range(1, n_orders + 1):
        # The last three customers never order, so "customers with no orders"
        # always returns rows.
        customer_id = rng.randint(1, n_customers - 3) if n_customers > 4 else 1
        orders.append((i, customer_id, _date(rng), rng.choice(statuses)))
    conn.executemany("INSERT INTO orders VALUES (?,?,?,?)", orders)

    sellable = n_products - 2  # last two products never appear in an order
    items, item_id = [], 0
    orders_by_id = {o[0]: o for o in orders}
    paid_order_ids = [o[0] for o in orders if o[3] == "paid"]
    # Pin two orders: one holds repeated rows of the same 3 products (more than
    # 3 *rows*, exactly 3 *distinct* products) and one holds 4 distinct
    # products. Without this, COUNT(*) and COUNT(DISTINCT ...) agree by luck
    # and "more than 3 distinct products" cannot be checked.
    pinned = {}
    if len(paid_order_ids) >= 2 and sellable >= 4:
        a, b = paid_order_ids[0], paid_order_ids[1]
        dup_products = [1, 1, 2, 2, 3, 3]
        pinned[a] = dup_products
        pinned[b] = [1, 2, 3, 4]
    for order_id, customer_id, _, _ in orders:
        # Baskets go up to 5 distinct products so "more than 3 distinct
        # products" is sometimes true, and the answer is never empty.
        if order_id in pinned:
            picked = pinned[order_id]
        else:
            basket = rng.choice([1, 2, 2, 3, 3, 4])
            picked = rng.sample(range(1, sellable + 1), basket)
        for product_id in picked:
            item_id += 1
            qty = rng.choice([1, 1, 2, 2, 3, 4])
            list_price = products[product_id - 1][3]
            # Some items were sold at a discount: the recorded unit price is
            # what was actually paid, not the current list price.
            unit = list_price if rng.random() < 0.6 else int(
                list_price * rng.uniform(0.80, 0.98))
            items.append((item_id, order_id, product_id, qty, unit))
    conn.executemany("INSERT INTO order_items VALUES (?,?,?,?,?)", items)

    _pin_daily_revenue_tie(conn)
    _pin_mean_tie(conn)
    conn.commit()
    return conn


def _pinned_order_ids(conn: sqlite3.Connection) -> set[int]:
    """Orders pinned by `generate` (basket shape used by task t16)."""
    rows = conn.execute(
        "SELECT order_id, COUNT(*) AS rows_, COUNT(DISTINCT product_id) AS distinct_ "
        "FROM order_items GROUP BY order_id "
        "HAVING (rows_ = 6 AND distinct_ = 3) OR (rows_ = 4 AND distinct_ = 4)"
    ).fetchall()
    return {r[0] for r in rows}


def _pin_mean_tie(conn: sqlite3.Connection) -> None:
    """Give one paying customer a total *exactly* equal to the mean.

    Task t12 asks for customers *strictly* above the average paid total. If no
    customer sits exactly on the mean, `>` and `>=` return identical rows and
    the task is unfalsifiable. Construction:

    1. Pick a paying customer T and delete their orders (T leaves the pool).
    2. `others` = paid total of the remaining customers; P = how many there are.
       Shift one single-qty item by `(-others) mod (P-1)` cents, so `others`
       becomes divisible by P-1.
    3. Give T one paid order with a single item priced at `others / (P-1)`.

    Now mean = (others + others/(P-1)) / P = others/(P-1) = total(T), so T is
    exactly on the mean: `>` excludes T, `>=` includes T.
    """
    paying = conn.execute(
        "SELECT o.customer_id, SUM(oi.qty * oi.unit_price_cents) AS t "
        "FROM orders o JOIN order_items oi ON oi.order_id = o.id "
        "WHERE o.status = 'paid' GROUP BY o.customer_id ORDER BY t DESC"
    ).fetchall()
    if len(paying) < 6:
        return

    pinned = _pinned_order_ids(conn)
    blocked = {r[0] for r in conn.execute(
        "SELECT DISTINCT customer_id FROM orders WHERE id IN ("
        + ",".join("?" * len(pinned)) + ")", tuple(pinned)).fetchall()
    } if pinned else set()
    tied_days = conn.execute(
        "SELECT o.created_at AS day, "
        "SUM(oi.qty * oi.unit_price_cents) AS revenue "
        "FROM orders o JOIN order_items oi ON oi.order_id = o.id "
        "WHERE o.status = 'paid' "
        "AND o.created_at >= '2024-01-01' AND o.created_at < '2025-01-01' "
        "GROUP BY o.created_at ORDER BY revenue DESC LIMIT 2"
    ).fetchall()
    if len(tied_days) == 2 and tied_days[0][1] == tied_days[1][1]:
        tie_dates = {tied_days[0][0], tied_days[1][0]}
    else:
        tie_dates = set()
    if tie_dates:
        placeholders = ",".join("?" * len(tie_dates))
        blocked.update(r[0] for r in conn.execute(
            "SELECT DISTINCT customer_id FROM orders "
            "WHERE created_at IN (" + placeholders + ")",
            tuple(tie_dates),
        ).fetchall())

    # Pick the customer closest to the middle of the pack, so the new value
    # (which equals the mean) stays plausible relative to their old one.
    mean_before = sum(t for _, t in paying) / len(paying)
    ordered = sorted(paying, key=lambda r: (abs(r[1] - mean_before), r[0]))
    target = next((cid for cid, _ in ordered if cid not in blocked), None)
    if target is None:
        return

    conn.execute("DELETE FROM order_items WHERE order_id IN "
                 "(SELECT id FROM orders WHERE customer_id = ?)", (target,))
    conn.execute("DELETE FROM orders WHERE customer_id = ?", (target,))

    others = conn.execute(
        "SELECT COALESCE(SUM(oi.qty * oi.unit_price_cents), 0) "
        "FROM order_items oi JOIN orders o ON o.id = oi.order_id "
        "WHERE o.status = 'paid'").fetchone()[0]
    # `n` paying customers remain after T's orders were deleted; T rejoins, so
    # the final mean is (others + unit) / (n + 1). Setting that equal to
    # `unit` gives unit * n = others, so `others` must be divisible by n.
    n = len(paying) - 1
    if n < 2:
        return
    delta = (-others) % n

    if delta:
        sql = ("SELECT oi.id, oi.unit_price_cents FROM order_items oi "
               "JOIN orders o ON o.id = oi.order_id "
               "WHERE o.status = 'paid' AND oi.qty = 1")
        params: tuple = tuple(tie_dates)
        if tie_dates:
            sql += " AND o.created_at NOT IN (" + ",".join("?" * len(tie_dates)) + ")"
        if pinned:
            sql += " AND oi.order_id NOT IN (" + ",".join("?" * len(pinned)) + ")"
            params = tuple(tie_dates) + tuple(pinned)
        tweak = conn.execute(sql + " ORDER BY oi.unit_price_cents DESC LIMIT 1",
                             params).fetchone()
        if tweak is None:
            return
        conn.execute("UPDATE order_items SET unit_price_cents = ? WHERE id = ?",
                     (tweak[1] + delta, tweak[0]))
        others += delta

    unit = others // n
    if unit <= 0:
        return
    # Spread the exact amount over a few items of the priciest products, each
    # sold below its list price, so the row looks like ordinary data instead of
    # a single suspicious price.
    top = conn.execute(
        "SELECT id, price_cents FROM products ORDER BY price_cents DESC LIMIT 3"
    ).fetchall()
    plan, remaining, i = [], unit, 0
    while remaining > 0 and len(plan) < 20:
        product_id, list_price = top[i % len(top)]
        take = min(remaining, list_price - 1)
        if take <= 0:
            return
        plan.append((product_id, take))
        remaining -= take
        i += 1
    if remaining != 0:
        return

    order_id = conn.execute(
        "SELECT COALESCE(MAX(id), 0) + 1 FROM orders").fetchone()[0]
    next_item = conn.execute(
        "SELECT COALESCE(MAX(id), 0) + 1 FROM order_items").fetchone()[0]
    untied_date = conn.execute(
        "SELECT created_at FROM orders "
        "WHERE status = 'paid' "
        + ("AND created_at NOT IN (" + ",".join("?" * len(tie_dates)) + ") "
           if tie_dates else "")
        + "ORDER BY created_at LIMIT 1",
        tuple(tie_dates),
    ).fetchone() if tie_dates else ("2024-05-05",)
    mean_date = untied_date[0] if untied_date else "2024-05-05"
    conn.execute("INSERT INTO orders VALUES (?,?,?,?)",
                 (order_id, target, mean_date, "paid"))
    for offset, (product_id, price) in enumerate(plan):
        conn.execute("INSERT INTO order_items VALUES (?,?,?,?,?)",
                     (next_item + offset, order_id, product_id, 1, price))


def _pin_daily_revenue_tie(conn: sqlite3.Connection) -> None:
    """Make the two busiest paid days equal, for t18's tie-breaker test."""
    daily = conn.execute(
        "SELECT o.created_at AS day, "
        "SUM(oi.qty * oi.unit_price_cents) AS revenue "
        "FROM orders o JOIN order_items oi ON oi.order_id = o.id "
        "WHERE o.status = 'paid' "
        "AND o.created_at >= '2024-01-01' AND o.created_at < '2025-01-01' "
        "GROUP BY o.created_at ORDER BY revenue DESC"
    ).fetchall()
    if len(daily) < 2:
        return

    high_day, high_revenue = daily[0]
    low_day, low_revenue = next(
        ((day, revenue) for day, revenue in daily[1:]
         if day != high_day and revenue < high_revenue),
        (None, None),
    )
    if low_day is None:
        return

    tweak = conn.execute(
        "SELECT oi.id, oi.unit_price_cents "
        "FROM order_items oi JOIN orders o ON o.id = oi.order_id "
        "WHERE o.status = 'paid' AND o.created_at = ? AND oi.qty = 1 "
        "ORDER BY oi.unit_price_cents DESC LIMIT 1",
        (low_day,),
    ).fetchone()
    if tweak is None:
        return

    item_id, unit_price = tweak
    delta = high_revenue - low_revenue
    if unit_price + delta <= 0:
        return
    conn.execute(
        "UPDATE order_items SET unit_price_cents = ? WHERE id = ?",
        (unit_price + delta, item_id),
    )


def write_database(path: Path, seed: int) -> None:
    """Materialise the fixture as a real .db file (read-only for the verifier)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    conn = generate(seed)
    target = sqlite3.connect(path)
    with target:
        conn.backup(target)
    target.close()
    conn.close()


def sample_rows(seed: int, per_table: int = 3) -> dict[str, list[tuple]]:
    """A few rows per table, used to give the model a grounding example."""
    conn = generate(seed)
    out = {}
    for table in ("customers", "products", "orders", "order_items"):
        out[table] = conn.execute(
            f"SELECT * FROM {table} ORDER BY id LIMIT {per_table}"
        ).fetchall()
    conn.close()
    return out
