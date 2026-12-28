import pytest

import app as cotrack


@pytest.fixture(autouse=True)
def rows(db):
    db.execute("INSERT INTO users (username, password_hash) VALUES ('a@example.com', 'SECRET')")
    db.execute("INSERT INTO garages (name, user_id) VALUES ('Casa', 1)")
    db.commit()


@pytest.mark.parametrize("sql", [
    "SELECT * FROM users",
    'SELECT * FROM "users"',
    "SELECT * FROM [users]",
    "SELECT * FROM `users`",
    "SELECT * FROM (users)",
    'SELECT * FROM main."users"',
    "SELECT * FROM garages, users",
    'SELECT COUNT(*) FROM "users"',
    'SELECT (SELECT password_hash FROM "users") FROM garages',
    'WITH garages AS (SELECT * FROM "users") SELECT * FROM garages',
    'WITH u AS (SELECT * FROM "users") SELECT * FROM u',
    'SELECT name FROM garages UNION SELECT password_hash FROM "users"',
    'SELECT * FROM "sqlite_master"',
    'SELECT * FROM "configurations"',
    "SELECT * FROM garages, pragma_table_info('users')",
    "DELETE FROM garages",
])
def test_forbidden_queries_are_rejected(sql):
    rows, _, error = cotrack.run_ai_sql(sql, 1)
    assert rows is None
    assert error


@pytest.mark.parametrize("sql, expected", [
    ("SELECT name FROM garages", "Casa"),
    ("SELECT COUNT(*) FROM garages", 1),
    ("SELECT UPPER(g.name) FROM garages g LEFT JOIN vehicles v ON v.garage_id = g.id", "CASA"),
    ("WITH g AS (SELECT name FROM garages) SELECT name FROM g ORDER BY name", "Casa"),
    ("SELECT n FROM (SELECT name AS n, COUNT(*) FROM garages GROUP BY name)", "Casa"),
    ("WITH RECURSIVE m AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM m WHERE n < 3) SELECT MAX(n) FROM m", 3),
])
def test_allowed_queries_still_work(sql, expected):
    rows, _, error = cotrack.run_ai_sql(sql, 1)
    assert error is None
    assert rows[0][0] == expected
