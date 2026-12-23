WITH products AS (
    SELECT region, product, SUM(quantity) AS units,
           SUM(quantity * unit_price_cents) AS revenue_cents
    FROM orders GROUP BY region, product
)
SELECT *, DENSE_RANK() OVER (PARTITION BY region ORDER BY revenue_cents DESC) AS revenue_rank
FROM products
