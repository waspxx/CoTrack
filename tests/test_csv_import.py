import io
import json

import pytest

import app as cotrack


def upload(client, url, text, mapping=None, **form):
    if mapping:
        form["mapping"] = json.dumps(mapping)
    response = client.post(url, data={"file": (io.BytesIO(text.encode()), "x.csv"), **form})
    assert response.status_code == 200, response.json
    return response


def rows(db, columns, table):
    return [tuple(r) for r in db.execute(f"SELECT {columns} FROM {table} ORDER BY rowid")]


def imported_twice(client, db, table, columns, url, text, mapping=None, **form):
    """Importa due volte lo stesso file: il secondo passaggio non deve aggiungere righe."""
    upload(client, url, text, mapping, **form)
    first = rows(db, columns, table)
    upload(client, url, text, mapping, **form)
    assert rows(db, columns, table) == first
    return first


WALLET = "account, category, amount, date, note, type"


def test_wallet_cotrack_format(owner, db):
    text = "account,category,currency,amount,date,note,type\nConto,Spesa,EUR,-12.50,2025-01-10,pane,Expense\n"
    assert imported_twice(owner, db, "wallet_transactions", WALLET, "/api/wallet/import_csv?wallet_id=1", text, fonte="CoTrack") == [
        ("Conto", "Spesa", -12.5, "2025-01-10", "pane", "Expense")]
    assert rows(db, "macro_category", "wallet_transactions")[0][0]


def test_wallet_bank_format(owner, db):
    text = ("conto;categoria;importo;data;nota;tipo\nConto;Spesa;1.234,56;10/01/2025;a;Spesa\n"
            "Conto;Stipendio;+2,000.10;2025-01-11 08:00:00;b;Entrata\nConto;Giroconto;-5;12-01-2025;c;\n")
    assert imported_twice(owner, db, "wallet_transactions", WALLET, "/api/wallet/import_csv?wallet_id=1", text, fonte="Altro") == [
        ("Conto", "Spesa", -1234.56, "2025-01-10", "a", "Expense"), ("Conto", "Stipendio", 2000.1, "2025-01-11", "b", "Income"),
        ("Conto", "Giroconto", -5, "2025-01-12", "c", "Transfer")]


def test_wallet_custom_mapping(owner, db):
    text = "Quando;Dove;Quanto\n10/01/2025;Conto;-1.234,56\nieri;Conto;5\n"
    mapping = {"date": "Quando", "account": "Dove", "amount": "Quanto"}
    assert imported_twice(owner, db, "wallet_transactions", WALLET, "/api/wallet/import_custom_csv?wallet_id=1", text, mapping) == [
        ("Conto", "", -1234.56, "2025-01-10", "", "Expense")]


def test_investments_cotrack_format(owner, db, monkeypatch):
    monkeypatch.setattr(cotrack, "resolve_ticker_from_isin", lambda isin: "TICK.MI")
    text = ("date,asset_name,operation_type,price_per_share,fees,quantity,total_value,asset_type\n"
            "2025-01-10,IE00B4L5Y983,Buy,10,1,5,51,ETF\n")
    assert imported_twice(owner, db, "transactions", "date, ticker, quantity, total_value", "/api/import_csv?portfolio_id=1", text) == [
        ("2025-01-10", "TICK.MI", 5, 51)]


def test_investments_custom_mapping_computes_missing_total(owner, db):
    text = ("d;a;op;p;f;q;t\n10/01/2025;x;Acquisto;10,00;1,00;5;TK\n11/01/2025;x;Vendita;1.000,00;1,00;5;TK\n")
    mapping = {"date": "d", "asset_name": "a", "operation_type": "op", "price_per_share": "p", "fees": "f", "quantity": "q", "ticker": "t"}
    assert imported_twice(owner, db, "transactions", "date, ticker, operation_type, total_value",
                          "/api/import_custom_csv?portfolio_id=1", text, mapping) == [
        ("2025-01-10", "TK", "Buy", 51), ("2025-01-11", "TK", "Sell", 4999)]


def test_loan_payments(owner, db):
    text = "d;i;t\n10/01/2025;1.234,56;Rata\n11/01/2025;500;Rimborso extra\n12/01/2025;-3;Rata\n"
    assert imported_twice(owner, db, "loan_payments", "date, amount, type", "/api/loans/l1/import_custom_csv", text,
                          {"date": "d", "amount": "i", "type": "t"}) == [
        ("2025-01-10", 1234.56, "regular"), ("2025-01-11", 500, "extra")]


AMOUNTS = [("1.234,56", 1234.56), ("1,234.56", 1234.56), ("1234.56", 1234.56), ("€ 1234,5", 1234.5), ("", 0)]


@pytest.mark.parametrize("text, value", AMOUNTS)
def test_salaries(owner, db, text, value):
    assert imported_twice(owner, db, "salaries", "person_name, month, gross, net", "/api/salaries/import_custom_csv?salary_group_id=1",
                          f"m;p;l;n\n2025-01;Anna;{text};1000\n", {"month": "m", "person_name": "p", "gross": "l", "net": "n"}) == [
        ("Anna", "2025-01", value, 1000)]


@pytest.mark.parametrize("text, value", AMOUNTS)
def test_pension_contributions(owner, db, text, value):
    assert imported_twice(owner, db, "pension_contributions", "month, tfr, worker_contrib, total_value",
                          "/api/pension_funds/import_custom_csv?fund_id=f1",
                          f"m;t;l\n31/01/2025;{text};10\n", {"month": "m", "tfr": "t", "worker_contrib": "l"}) == [
        ("2025-01", value, 10, value + 10)]


BACKUP = "\n".join(['##Refuelling', '"Contachilometri (km)","Data"', '"100000.0","2024-01-01 10:00:00","Metano","1.5","15","10","Sì"',
                    '##Expense', '"100100.0","2024-01-02 10:00:00","4.5","Pedaggio"',
                    '##Service', '"100200.0","2024-01-03 10:00:00","20","Filtro olio"', '"100200.0","2024-01-03 10:00:00","50","Manodopera"'])


def import_backup(client, text):
    return client.post("/api/vehicles/v1/import", json={"csvContent": text}).json["count"]


def test_drivvo_backup(owner, db):
    assert import_backup(owner, BACKUP) == {"refuel": 1, "expense": 1, "service": 1, "duplicates": 0}
    activities = rows(db, "type, odometer, cost, totalCost, liters, isFull, description", "vehicle_activities")
    assert activities[0][:6] == ("refuel", 100000, None, 15, 10, 1)
    assert activities[1][:3] == ("expense", 100100, 4.5)
    assert activities[2][:3] == ("service", 100200, 70) and json.loads(activities[2][6]) == {"Filtro olio": 20, "Manodopera": 50}


@pytest.mark.parametrize("imported, expected", [(100000, 200000), (250000, 250000)])
def test_drivvo_backup_never_lowers_odometer(owner, db, imported, expected):
    owner.post("/api/vehicles/v1/import", json={"csvContent": f'##Expense\n"{imported}","2024-01-02 10:00:00","4.5","Pedaggio"'})
    assert rows(db, "odometer", "vehicles") == [(expected,)]


def test_drivvo_backup_skips_only_identical_activities(owner, db):
    import_backup(owner, BACKUP)
    assert import_backup(owner, BACKUP) == {"refuel": 0, "expense": 0, "service": 0, "duplicates": 3}
    changed = BACKUP.replace('"4.5"', '"4.6"')  # stessa data e km, importo diverso
    assert import_backup(owner, changed) == {"refuel": 0, "expense": 1, "service": 0, "duplicates": 2}


def test_exported_vehicle_can_be_reimported(owner, db):
    import_backup(owner, BACKUP)
    db.execute("""INSERT INTO vehicle_activities (id, vehicleId, type, date, odometer, cost, description)
                  VALUES ('a1', 'v1', 'service', '2025-01-01T10:00', 100300, 70, '{"Filtro olio": 20, "Manodopera": 50}')""")
    db.commit()
    exported = owner.get("/api/vehicles/v1/export").get_data(as_text=True)
    assert import_backup(owner, exported) == {"refuel": 0, "expense": 0, "service": 0, "duplicates": 4}
    before = rows(db, "type, date, odometer, cost, totalCost, description", "vehicle_activities")
    db.execute("DELETE FROM vehicle_activities")
    db.commit()
    import_backup(owner, exported)
    assert sorted(rows(db, "type, date, odometer, cost, totalCost, description", "vehicle_activities")) == sorted(before)


def test_activities_without_odometer_are_imported(owner, db):
    db.executescript("""
        INSERT INTO vehicle_activities (id, vehicleId, type, date, cost, category) VALUES ('a1', 'v1', 'expense', '2025-01-10', 80, 'Bollo');
        INSERT INTO vehicle_activities (id, vehicleId, type, date, totalCost, isFull) VALUES ('a2', 'v1', 'refuel', '2025-01-11', 30, 1);
        INSERT INTO vehicle_activities (id, vehicleId, type, date, cost, description) VALUES ('a3', 'v1', 'service', '2025-01-12', 5, '{"Olio": 5}');
    """)
    exported = owner.get("/api/vehicles/v1/export").get_data(as_text=True)
    assert import_backup(owner, exported)["duplicates"] == 3
    db.execute("DELETE FROM vehicle_activities")
    db.commit()
    assert import_backup(owner, exported) == {"refuel": 1, "expense": 1, "service": 1, "duplicates": 0}
    assert rows(db, "type, odometer", "vehicle_activities") == [("refuel", None), ("expense", None), ("service", None)]
    assert import_backup(owner, '##Expense\n"","","",""\n')["expense"] == 0
    assert rows(db, "odometer", "vehicles") == [(200000,)]
