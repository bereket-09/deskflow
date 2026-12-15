# Load test

`seed.py` creates a throw-away workspace `loadtest` (never `ops`) with N work items and M users plus session cookies.
`load.py` (python3 stdlib only) simulates users opening the projects list, issue list (100 per page), board, backlog and
states with think time. No k6/locust needed.

## Small local run (what we do on a laptop)

```
docker cp tools/loadtest/seed.py plane-api-1:/tmp/seed.py
docker exec -e LT_ITEMS=300 -e LT_USERS=5 plane-api-1 sh -c 'python manage.py shell < /tmp/seed.py'
docker cp plane-api-1:/tmp/loadtest_sessions.json /tmp/lt_sessions.json
python3 tools/loadtest/load.py --sessions /tmp/lt_sessions.json --users 5 --duration 20 --think 0.3
docker exec -e LT_ACTION=cleanup plane-api-1 sh -c 'python manage.py shell < /tmp/seed.py'
```

## Full run: 50,000 items, 200 concurrent users (on a staging copy, not a laptop)

1. Use a separate stack or database (restore a dump into a scratch Postgres), never production or the working dev DB.
2. `LT_ITEMS=50000 LT_USERS=200` for the seed (bulk inserts in batches of 2000, about a minute).
3. Run the API with gunicorn and several workers, `API_USER_RATE_LIMIT=100000/minute`,
   `DATABASE_CONN_MAX_AGE=60`.
4. `python3 tools/loadtest/load.py --sessions lt_sessions.json --users 200 --duration 300 --think 2 --budget-p95-ms 1000`
   (exit code 1 when any endpoint's p95 exceeds the budget).
5. Budgets to hold: board/backlog for 1,000 items under 1 s, p95 under 1 s at 200 users. When an
   endpoint is slow: `EXPLAIN (ANALYZE, BUFFERS)` its main query, then add the index in a migration of a fork app
   (not plane.db) and rerun.
6. Clean up with `LT_ACTION=cleanup` (or drop the scratch database).

The first local numbers (300 items, 5 users, dev server with autoreload) are in the platform report.
