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
    'SELECT * FROM "configurations"',
    "ATTACH DATABASE 'data/cotrack.db' AS x",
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
    ("WITH g AS (SELECT name FROM garages) SELECT COUNT(*) FROM g", 1),
    ("WITH RECURSIVE m AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM m WHERE n < 3) SELECT MAX(n) FROM m", 3),
])
def test_allowed_queries_still_work(sql, expected):
    rows, _, error = cotrack.run_ai_sql(sql, 1)
    assert error is None
    assert rows[0][0] == expected


def _insert(db, table, values):
    """Inserisce una riga riempiendo le colonne obbligatorie non indicate."""
    row = dict(values)
    for _, name, col_type, notnull, default, pk in db.execute(f"PRAGMA table_info({table})"):
        if name not in row and notnull and default is None and not (pk and col_type == "INTEGER"):
            row[name] = f"{table}-{len(row)}-{values}" if col_type == "TEXT" else 1
    db.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))


def test_every_table_exposes_only_the_rows_of_the_user(db):
    existing = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    scoped = {t: s for t, s in cotrack.AI_SQL_SCOPES.items() if s and t in existing}
    db.execute("INSERT INTO users (username, password_hash) VALUES ('b@example.com', 'x')")
    for table in reversed(scoped):
        db.execute(f"DELETE FROM {table}")
    owners = (1, 2)
    for table, (column, parent) in scoped.items():
        columns = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
        for owner in owners:
            # Ogni riga ha id = id del proprietario, cosi' tutta la catena dei padri e' riconoscibile
            values = {column: owner}
            if "id" in columns:
                values["id"] = owner
            _insert(db, table, values)
    db.commit()

    for table, (column, _) in scoped.items():
        for owner in owners:
            rows, _, error = cotrack.run_ai_sql(f"SELECT {column} FROM {table}", owner)
            assert error is None, table
            assert [str(r[0]) for r in rows] == [str(owner)], table
        rows, _, error = cotrack.run_ai_sql(f"SELECT * FROM {table}", 999)
        assert error is None and rows == [], table


def test_scopes_reference_only_already_scoped_parents():
    seen = {"users"}
    for table, scope in cotrack.AI_SQL_SCOPES.items():
        assert scope is None or scope[1] in seen, table
        seen.add(table)


def test_query_does_not_modify_the_real_db(db):
    before = list(map(tuple, db.execute("SELECT * FROM garages")))
    cotrack.run_ai_sql("SELECT * FROM garages", 1)
    assert list(map(tuple, db.execute("SELECT * FROM garages"))) == before
