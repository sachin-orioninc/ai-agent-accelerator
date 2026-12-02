# Query patterns

- Period over period: compute both periods in one query with `SUM(CASE WHEN date >= ... THEN amount END)`.
- Top N: `ORDER BY metric DESC LIMIT N`.
- Distinct customers: `COUNT(DISTINCT customer_id)`, never `COUNT(*)` on joined tables.
- Avoid fan-out: aggregate child tables in a subquery before joining to the parent.
