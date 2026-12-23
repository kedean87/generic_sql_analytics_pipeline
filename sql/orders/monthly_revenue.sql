WITH monthly AS (
    SELECT substr(order_date, 1, 7) AS month,
           region, COUNT(*) AS order_count,
           SUM(quantity * unit_price_cents) AS revenue_cents
    FROM orders
    GROUP BY 1, 2
), previous AS (
    SELECT *, LAG(revenue_cents) OVER (PARTITION BY region ORDER BY month) AS prior_observed_month_cents
    FROM monthly
)
SELECT *, ROUND(100.0 * (revenue_cents - prior_observed_month_cents)
                / NULLIF(prior_observed_month_cents, 0), 2) AS observed_month_change_pct
FROM previous
