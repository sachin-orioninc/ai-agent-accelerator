---
name: sql-analysis-playbook
description: Step-by-step method for answering business questions from a SQL database safely and accurately. Use before writing any SQL query.
---

# SQL analysis playbook

1. **Restate** the business question as a metric, a filter and a time period. Ask one clarifying question if the period or metric is ambiguous.
2. **Discover**: list tables, then describe only the tables you need. Never guess column names.
3. **Query**:
   - SELECT only; one statement; always `LIMIT 200` or aggregate.
   - Prefer aggregates (`COUNT`, `SUM`, `AVG`) over raw rows.
   - Filter by date explicitly; state the time zone if relevant.
4. **Sanity-check**: if a result looks implausible (negative revenue, totals that don't add up), re-check joins and filters before answering.
5. **Answer** in business language with the key number first, then how it was calculated (table names and filters), without dumping SQL unless asked.

See `query-patterns.md` for common patterns.
