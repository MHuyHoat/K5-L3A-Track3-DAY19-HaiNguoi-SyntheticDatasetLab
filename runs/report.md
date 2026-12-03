# Rollout report

Model `qwen2.5-coder:1.5b`, temperature 0.8, k=12 samples/task, 18 tasks, 216 rollouts.

**Overall pass rate: 58/216 = 26.9%**

| task | pass | rate | both PASS & FAIL? | predicted by 1-p^k-(1-p)^k |
|---|---|---|---|---|
| `t01_count_customers` | 12/12 | 100% | no (all pass) | 0.00 |
| `t02_books_catalog` | 1/12 | 8% | yes | 0.65 |
| `t03_cancelled_orders` | 11/12 | 92% | yes | 0.65 |
| `t04_revenue_per_category` | 2/12 | 17% | yes | 0.89 |
| `t05_top_customers` | 3/12 | 25% | yes | 0.97 |
| `t06_customers_without_orders` | 7/12 | 58% | yes | 1.00 |
| `t07_avg_paid_order_value` | 1/12 | 8% | yes | 0.65 |
| `t08_never_sold_products` | 11/12 | 92% | yes | 0.65 |
| `t09_city_summary` | 1/12 | 8% | yes | 0.65 |
| `t10_best_single_order` | 0/12 | 0% | no (all fail) | 0.00 |
| `t11_best_month` | 2/12 | 17% | yes | 0.89 |
| `t12_above_average_spenders` | 1/12 | 8% | yes | 0.65 |
| `t13_low_stock_value` | 0/12 | 0% | no (all fail) | 0.00 |
| `t14_electronics_share` | 0/12 | 0% | no (all fail) | 0.00 |
| `t15_second_price_per_category` | 1/12 | 8% | yes | 0.65 |
| `t16_big_baskets` | 5/12 | 42% | yes | 1.00 |
| `t17_discount_gap` | 0/12 | 0% | no (all fail) | 0.00 |
| `t18_daily_paid_revenue` | 0/12 | 0% | no (all fail) | 0.00 |

- Tasks showing **both** PASS and FAIL: **12/18**
- Expected from the measured per-task rates: **9.28**
- Tasks all-pass: 1, all-fail: 5

## Rejection reasons

| reason | count |
|---|---|
| `sql_error` | 80 |
| `wrong_result` | 67 |
| `ok` | 58 |
| `shape_mismatch` | 10 |
| `wrong_on_heldout` | 1 |
