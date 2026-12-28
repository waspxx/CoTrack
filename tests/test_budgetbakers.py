import json

import pytest
import requests

from budgetbakers_sync import budgetbakers_service, execute_wallet_triggers
from helpers import Reply

PERIOD = ("2025-01-01", "2025-01-31")


def record(amount, day="2025-01-10", **extra):
    return {"recordDate": f"{day}T10:00:00Z", "accountId": "a1", "categoryId": "k1",
            "amount": {"value": amount, "currencyCode": "EUR"}, **extra}


@pytest.fixture
def api(owner, db, monkeypatch):
    """Pagine di record restituite in ordine; .urls elenca le richieste fatte."""
    db.execute("INSERT INTO configurations (key, value) VALUES ('user_config:1:budgetbakers_token', 'tok')")
    db.commit()

    class Api:
        pages, urls = [], []

    api = Api()
    api.pages, api.urls = [], []

    def get(url, headers=None, **kwargs):
        assert headers["Authorization"] == "Bearer tok"
        if url.endswith("/accounts"):
            return Reply([{"id": "a1", "name": "Conto"}])
        if url.endswith("/categories"):
            return Reply({"categories": [{"id": "k1", "name": "Spesa"}]})
        api.urls.append(url)
        page = api.pages.pop(0)
        if isinstance(page, Exception):
            raise page
        return page if isinstance(page, Reply) else Reply({"records": page})

    monkeypatch.setattr(requests, "get", get)
    return api


def rows(db, columns="*", table="wallet_transactions"):
    return [tuple(r) for r in db.execute(f"SELECT {columns} FROM {table} ORDER BY rowid")]


def test_records_are_mapped(api, db):
    api.pages = [[record(-12.5, note="pane", counterParty="Forno"),
                  record(8, recordType="expense"),
                  record(100, recordType="income", accountId="ignoto"),
                  record(-50, isTransfer=True)]]
    result = budgetbakers_service.sync_wallet(db, 1, 1, *PERIOD)
    assert (result["success"], result["imported"], result["ignored"]) == (True, 4, 0)
    assert rows(db, "account, category, amount, date, note, type") == [
        ("Conto", "Spesa", -12.5, "2025-01-10", "Forno - pane", "Expense"),
        ("Conto", "Spesa", -8, "2025-01-10", "", "Expense"),
        ("Sconosciuto", "Spesa", 100, "2025-01-10", "", "Income"),
        ("Conto", "Spesa", -50, "2025-01-10", "", "Transfer")]


def test_pagination_and_second_sync_imports_nothing(api, db):
    pages = [[record(-i) for i in range(1, 201)], [record(-500)]]
    api.pages = [*pages, *pages]
    assert budgetbakers_service.sync_wallet(db, 1, 1, *PERIOD)["imported"] == 201
    assert "offset=0&" in api.urls[0] and "offset=200&" in api.urls[1]
    again = budgetbakers_service.sync_wallet(db, 1, 1, *PERIOD)
    assert (again["imported"], again["ignored"]) == (0, 201)


@pytest.mark.parametrize("failure", [Reply("unauthorized", 401), requests.Timeout("lento"), Reply("<html>")])
@pytest.mark.parametrize("first_page", [[], [[record(-i) for i in range(1, 201)]]])
def test_failure_is_reported_and_imports_nothing(api, owner, db, failure, first_page):
    api.pages = [*first_page, failure]
    response = owner.post("/api/wallet/budgetbakers/sync", json={"wallet_id": 1, "start_date": PERIOD[0], "end_date": PERIOD[1]})
    assert response.status_code == 400 and response.json["errore"]
    assert rows(db) == []


def test_missing_token(owner, db):
    assert budgetbakers_service.sync_wallet(db, 1, 1, *PERIOD)["success"] is False


def run_trigger(db, tab, config, times=1, amount=-80.0, **match):
    rule = {"source_field": "any", "match_operator": "contains", "match_value": "enel", **match}
    db.execute("""INSERT INTO wallet_triggers (user_id, name, source_field, match_operator, match_value, target_tab, target_config, enabled)
                  VALUES (1, 'regola', ?, ?, ?, ?, ?, 1)""", (*rule.values(), tab, json.dumps(config)))
    transaction = (1, "Conto", "Utenze", "EUR", amount, "2025-01-10", "Bolletta ENEL", "Expense", "x")
    return [execute_wallet_triggers(db, 1, [transaction]) for _ in range(times)]


@pytest.mark.parametrize("tab, config, table, columns, expected", [
    ("stipendi", {"person_name": "Anna"}, "salaries", "person_name, month, gross, net", ("Anna", "2025-01", 80, 80)),
    ("prestiti", {"loan_id": "l1"}, "loan_payments", "loan_id, date, amount, type", ("l1", "2025-01-10", 80, "regular")),
    ("bollette", {"category": "gas"}, "bills", "year, month, gas_price", (2025, 1, 80)),
    ("bollette", {"category": "ssp"}, "bills_solar_incentives", "type, amount, payment_date", ("scambio_posto", 80, "2025-01-10")),
    ("veicoli", {"activity_type": "expense"}, "vehicle_activities", "type, cost, totalCost", ("expense", 80, None)),
    ("veicoli", {"activity_type": "service"}, "vehicle_activities", "type, cost, totalCost", ("service", 80, None)),
    ("veicoli", {"activity_type": "refuel"}, "vehicle_activities", "type, cost, totalCost", ("refuel", None, 80)),
    ("fondopensione", {"contrib_type": "tfr"}, "pension_contributions", "month, tfr, worker_contrib, total_value", ("2025-01", 80, 0, 80)),
])
def test_trigger_writes_once_to_target_tab(owner, db, tab, config, table, columns, expected):
    run_trigger(db, tab, config, times=2)
    assert rows(db, columns, table) == [expected]


@pytest.mark.parametrize("operator, value, field, fires", [
    ("contains", "enel", "note", 1), ("contains", "enel", "category", 0), ("exact", "utenze", "category", 1),
    ("exact", "uten", "category", 0), ("starts_with", "bolletta", "note", 1), ("regex", r"en.l$", "note", 1),
    ("regex", "(", "note", 0),
])
def test_trigger_matching(owner, db, operator, value, field, fires):
    assert run_trigger(db, "prestiti", {}, match_operator=operator, match_value=value, source_field=field) == [fires]
