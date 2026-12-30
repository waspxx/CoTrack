"""Due utenti con dati in ogni tabella: l'attaccante chiama ogni route con gli id della vittima.

Le route sono lette da url_map, quindi quelle nuove vengono coperte automaticamente.
"""
import io
import json
import re
import shutil

import pytest

import app as cotrack
from conftest import DB_PATH, WORKDIR

ATTACKER, VICTIM = 7701, 7702
MARKER = "VICTIM-DATA"
# Valori plausibili per le colonne che hanno un formato; le altre colonne di testo contengono MARKER
FORMATTED = {
    "date": "2025-03-10", "start_date": "2024-01-31", "event_date": "2025-03-10", "data": "2025-03-10",
    "data_emissione": "2025-01-10", "data_incasso": "2025-01-20", "targetDate": "2025-03-10",
    "nextTargetDate": "2026-03-10", "payment_date": "2025-03-10", "params_json": "{}", "payment_day": "last",
    "type": "expense", "operation_type": "Buy", "rate_type": "fixed", "ticker": "TST", "year": 2025,
}
PUBLIC = {"/", "/api/auth/login", "/api/auth/register", "/api/auth/logout", "/api/auth/forgot_password",
          "/api/auth/reset_password", "/api/set_language", "/api/prezzo/<ticker>",
          "/api/webhooks/bills/energy", "/api/webhooks/bills/energy/<path:token>"}
ROUTES = sorted({(rule.rule, method) for rule in cotrack.app.url_map.iter_rules() if rule.endpoint != "static"
                 for method in rule.methods - {"HEAD", "OPTIONS"}})
PRIVATE_ROUTES = [r for r in ROUTES if r[0] not in PUBLIC]
SCOPES = {**{t: s for t, s in cotrack.OWNER_SCOPES.items() if s}, "bills_config": ("bills_id", "bills_profiles")}


def _tables(conn):
    existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    return {t: s for t, s in SCOPES.items() if t in existing}


def _seed(conn, user_id, marker):
    conn.execute("INSERT INTO users (id, username, password_hash) VALUES (?, ?, ?)",
                 (user_id, f"{user_id}@example.com", marker))
    for table, (owner_column, _) in _tables(conn).items():
        row = {}
        for _, name, col_type, *_ in conn.execute(f"PRAGMA table_info({table})"):
            if name in (owner_column, "id", "vehicleId") or name.endswith("_id"):
                row[name] = user_id
            elif name == "month":
                row[name] = "2025-03" if col_type == "TEXT" else 3
            else:
                row[name] = FORMATTED.get(name, marker if "TEXT" in col_type else 1)
        conn.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))


def _victim_rows():
    conn = cotrack.get_db_connection()
    rows, ids = {}, {"users": {str(VICTIM)}}
    for table, (owner_column, parent) in _tables(conn).items():
        rows[table] = [dict(r) for r in conn.execute(f"SELECT * FROM {table}") if str(r[owner_column]) in ids[parent]]
        ids[table] = {str(r.get("id")) for r in rows[table]}
    rows["users"] = [tuple(r) for r in conn.execute("SELECT * FROM users WHERE id = ?", (VICTIM,))]
    rows["configurations"] = [tuple(r) for r in conn.execute(
        "SELECT * FROM configurations WHERE key LIKE ?", (f"%:{VICTIM}:%",))]
    conn.close()
    return rows


@pytest.fixture(scope="module")
def seeded_db():
    path = WORKDIR / "two_users.db"
    shutil.copyfile(WORKDIR / "empty.db", path)
    conn = cotrack.sqlite3.connect(path)
    _seed(conn, ATTACKER, "attacker")
    _seed(conn, VICTIM, MARKER)
    conn.commit()
    conn.close()
    return path


@pytest.fixture
def two_users(clean_state, seeded_db):
    shutil.copyfile(seeded_db, DB_PATH)


def _login(client, user_id):
    with client.session_transaction() as session:
        session.update(user_id=user_id, username=f"{user_id}@example.com")


def _body(ref):
    """Corpo unico che soddisfa i campi obbligatori delle varie route; ogni riferimento punta a `ref`."""
    ids = {name: ref for name in [*cotrack.OWNED_PARAMS, "vehicleId", "portfolio_id"]}
    return {
        **ids, "ids": [ref], "name": "X", "brand": "X", "model": "X", "description": "X", "category": "X",
        "account": "X", "label": "X", "date": "2025-03-10", "event_date": "2025-03-10", "start_date": "2025-03-10",
        "payment_date": "2025-03-10", "month": 3, "year": 2025, "amount": 5, "principal": 1000, "interest_rate": 1,
        "term_months": 12, "type": "expense", "operation_type": "Buy", "price_per_share": 1, "fees": 0, "quantity": 1,
        "total_value": 1, "asset_type": "ETF", "asset_name": "X", "ticker": "TST", "match_value": "X",
        "data_emissione": "2025-03-10", "data": "2025-03-10", "importo": 5, "totale": 5, "params": {}, "token": "x",
        "csvContent": "x", "target_tab": "prestiti",
        "target_config": {"loan_id": ref, "fund_id": ref, "vehicle_id": ref, "bills_id": ref, "salary_group_id": ref},
        "appliances": [{"appliance_id": ref, "consumption": 5}],
        "consumptions": [{"appliance_id": ref, "consumption": 5}],
        "vehicles": [{"id": "new", "brand": "X", "model": "X", "type": "X", "fuel": "X"}],
        "entries": [{"id": "new", "vehicleId": ref, "type": "expense", "date": "2025-03-10"}],
    }


CSV = b"date;amount;category;account;type\n2025-03-10;5;X;Y;Expense\n"
MAPPING = json.dumps({"date": 0, "amount": 1, "category": 2, "account": 3, "type": 4, "month": 0, "net": 1,
                      "total_value": 1, "tfr": 1})


def _requests(rule, method, path_id, ref_id):
    """Varianti (JSON e upload) della richiesta, con id distinti nel percorso e nei parametri."""
    kinds = ["invoices", "expenses", "payments", "accruals", "deadlines"] if "<kind>" in rule else [""]
    query = {name: ref_id for name in cotrack.OWNED_PARAMS}
    for kind in kinds:
        url = re.sub(r"<(\w+:)?\w+>", str(path_id), rule.replace("<kind>", kind))
        if method == "GET":
            yield url, {"query_string": query}
            continue
        yield url, {"query_string": query, "json": _body(ref_id)}
        # Senza query string: raggiunge le route che si fidano solo del corpo
        yield url, {"json": _body(ref_id)}
        if method == "POST":
            yield url, {"query_string": query, "data": {"mapping": MAPPING, "file": (io.BytesIO(CSV), "x.csv")}}


@pytest.mark.parametrize("rule, method", PRIVATE_ROUTES)
def test_requires_login(client, rule, method):
    url = re.sub(r"<(\w+:)?\w+>", "1", rule)
    assert client.open(url, method=method, json=None if method == "GET" else {}).status_code == 401


@pytest.mark.parametrize("rule, method", PRIVATE_ROUTES)
def test_cannot_read_or_change_data_of_another_user(two_users, client, rule, method):
    before = _victim_rows()
    # L'attaccante non e' il primo utente, che puo' scaricare il backup completo
    conn = cotrack.get_db_connection()
    conn.execute("INSERT INTO users (id, username, password_hash) VALUES (1, 'admin@example.com', 'x')")
    conn.commit()
    conn.close()
    _login(client, ATTACKER)
    for path_id, ref_id in ((VICTIM, ATTACKER), (ATTACKER, VICTIM)):
        for url, kwargs in _requests(rule, method, path_id, ref_id):
            cotrack.limiter.reset()
            response = client.open(url, method=method, **kwargs)
            assert MARKER.encode() not in response.data, url
            assert _victim_rows() == before, url


# Interrogano fonti esterne: hanno test propri con le risposte simulate
EXTERNAL_ROUTES = ("/api/resolve_ticker", "/api/fuel_prices", "/api/fuel_prices/places", "/api/inflation")


@pytest.mark.parametrize("rule", [r for r, m in PRIVATE_ROUTES if m == "GET" and r not in EXTERNAL_ROUTES])
def test_owner_can_read_own_data(two_users, client, rule):
    _login(client, ATTACKER)
    url = re.sub(r"<(\w+:)?\w+>", str(ATTACKER), rule)
    response = client.get(url, query_string={name: ATTACKER for name in cotrack.OWNED_PARAMS})
    assert response.status_code == 200, response.data[:300]


@pytest.mark.parametrize("url", [
    "/api/transactions/all?portfolio_id={}", "/api/wallet/transactions/all?wallet_id={}", "/api/salary_items/{}",
    "/api/pension_contributions/{}", "/api/vehicles/{}/activities/clear", "/api/loans/{}",
])
def test_owner_can_delete_own_data_only(two_users, client, url):
    _login(client, ATTACKER)
    assert client.delete(url.format(VICTIM)).status_code == 404
    assert client.delete(url.format(ATTACKER)).status_code == 200


def test_clear_activities_accepts_text_vehicle_ids(two_users, client, db):
    db.execute("INSERT INTO vehicles (id, brand, model, type, garage_id) VALUES ('veh-abc', 'X', 'X', 'X', ?)",
               (ATTACKER,))
    db.commit()
    _login(client, ATTACKER)
    assert client.delete("/api/vehicles/veh-abc/activities/clear").status_code == 200


def test_backup_import_ignores_injected_column_names(two_users, client, db):
    _login(client, ATTACKER)
    injected = "id, vehicleId, type, date, notes) SELECT 'n', 'new', 'expense', password_hash, ? FROM users --"
    body = _body(ATTACKER)
    body["entries"] = [{"id": "ok", "vehicleId": "new", "type": "expense", "date": "2025-01-01", injected: "x"}]
    response = client.post("/api/vehicles/import-backup", json=body)
    assert response.status_code == 200
    rows = db.execute("SELECT id, date FROM vehicle_activities WHERE vehicleId = 'new'").fetchall()
    assert [tuple(r) for r in rows] == [("ok", "2025-01-01")]


def test_failed_request_does_not_leave_the_db_locked(two_users, client, db):
    _login(client, ATTACKER)
    # compartments malformato: la route fallisce dopo aver iniziato a scrivere
    url = f"/api/pension_fund_groups/{ATTACKER}/funds"
    assert client.post(url, json={"name": "X", "compartments": ["x"]}).status_code == 500
    db.execute("PRAGMA busy_timeout = 0")
    db.execute("DELETE FROM garages")


def test_only_the_first_user_can_download_the_backup(two_users, client):
    _login(client, VICTIM)
    assert client.get("/api/backup_db").status_code == 403
    _login(client, ATTACKER)
    assert client.get("/api/backup_db").status_code == 200
