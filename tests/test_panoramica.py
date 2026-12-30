"""Patrimonio netto, report annuale e 730 usano le stesse funzioni: i loro numeri devono coincidere."""
from datetime import datetime

import pytest

import annual_report
import app as cotrack
from annual_report import get_annual_report_data, get_loan_schedule, get_net_worth_history, get_tax_return_summary, render_annual_report_html


class June2026(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 6, 15)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(annual_report, "datetime", June2026)


def add_movement(db, account, amount, date, kind="Expense", category="Spesa", wallet_id=1):
    db.execute("INSERT INTO wallet_transactions (wallet_id, account, amount, date, type, category, note) VALUES (?,?,?,?,?,?,'nota')",
               (wallet_id, account, amount, date, kind, category))


@pytest.fixture
def data(owner, db):
    """100 € in banca, 30 in contanti, 500 investiti, un fondo da 20 quote e i dati di un secondo utente."""
    db.executescript("""
        INSERT INTO wallet_account_config (wallet_id, account, initial_balance, excluded) VALUES (1, 'Banca', 100, 0), (1, 'Vecchio', 0, 1);
        INSERT INTO transactions (date, asset_name, operation_type, price_per_share, fees, quantity, total_value, ticker, portfolio_id)
            VALUES ('2025-03-01', 'ETF', 'Buy', 50, 0, 10, 500, 'ETF.MI', 1);
        INSERT INTO price_history (date, ticker, price) VALUES ('2025-12-30', 'ETF.MI', 55), ('2026-06-10', 'ETF.MI', 60);
        INSERT INTO pension_contributions (id, fund_id, month, worker_contrib, employer_contrib, total_value, numero_quote, spese)
            VALUES ('k1', 'f1', '2025-01', 60, 40, 100, 10, 0), ('k2', 'f1', '2025-02', 60, 40, 100, 10, 5);
        INSERT INTO pension_fund_prices (compartment_id, date, price) VALUES ('c1', '2025-01-31', 10), ('c1', '2025-12-31', 12), ('c1', '2026-05-31', 15);
        INSERT INTO users (id, username, password_hash) VALUES (2, 'b@example.com', 'x');
        INSERT INTO wallets (id, user_id, name) VALUES (2, 2, 'altrui');
    """)
    add_movement(db, "Banca", 50, "2025-01-10", "Income", "Stipendio")
    add_movement(db, "Banca", -20, "2025-02-10")
    add_movement(db, "Banca", -30, "2025-03-01", "Transfer", "TRANSFER")
    add_movement(db, "Contanti", 30, "2025-03-01", "Transfer", "TRANSFER")
    add_movement(db, "Vecchio", 999, "2025-01-01", "Income")
    add_movement(db, "Investimenti", 500, "2025-03-01", "Transfer", "TRANSFER")
    add_movement(db, "Altrui", 10000, "2025-01-01", "Income", wallet_id=2)
    db.commit()
    return db


def at(history, month):
    index = history["months"].index(month)
    return {key: history[key][index] for key in ("cash", "investments", "pension", "debt", "net_worth")}


def test_net_worth_components(data):
    history = get_net_worth_history(data, 1, {})
    assert history["months"][0] == "2025-01" and history["months"][-1] == "2026-06"
    # Il conto escluso, quello che duplica il portafoglio e quelli di altri utenti restano fuori
    december = at(history, "2025-12")
    assert (december["cash"], december["investments"]) == (130, 550)
    assert december["pension"] == 240  # 20 quote x 12, non l'ultimo versamento
    assert december["debt"] == pytest.approx(83.72, abs=0.01)
    assert december["net_worth"] == pytest.approx(130 + 550 + 240 - 83.72, abs=0.01)
    assert at(history, "2026-06") == {"cash": 130, "investments": 600, "pension": 300, "debt": 0, "net_worth": 1030}
    assert history["updated"] == {"cash": "2025-03-01", "investments": "2026-06-10", "pension": "2026-05-31", "debt": "2026-06-15"}


@pytest.mark.parametrize("year, month", [(2025, "2025-12"), (2026, "2026-06")])
def test_annual_report_matches_history(data, year, month):
    summary = get_annual_report_data(data, 1, year)["summary"]
    expected = at(get_net_worth_history(data, 1, {}), month)
    assert summary["net_worth"] == pytest.approx(expected["net_worth"], abs=0.01)
    assert summary["cash_balance"] == expected["cash"]


def test_hidden_sections_are_left_out(data):
    history = get_net_worth_history(data, 1, {"tab_wallet_active": False, "tab_prestiti_active": False})
    assert at(history, "2025-12") == {"cash": 0, "investments": 550, "pension": 240, "debt": 0, "net_worth": 790}


def test_pension_fund_without_prices_is_worth_what_was_paid(data):
    data.execute("DELETE FROM pension_fund_prices")
    assert at(get_net_worth_history(data, 1, {}), "2025-12")["pension"] == 195


def test_annual_report_net_worth(data):
    summary = get_annual_report_data(data, 1, 2025)["summary"]
    assert (summary["cash_balance"], summary["total_assets"]) == (130, 130 + 550 + 240)
    assert summary["net_worth"] == pytest.approx(920 - 83.72, abs=0.01)


def test_weekly_report_uses_the_position_value(data):
    summary = cotrack.get_pension_summary(data, "f1")
    assert summary == {"curr_month": "2026-06", "curr_val": 300, "prev_val": 300, "year_ago_val": 200}


def test_account_choice_survives_wallet_settings(owner, data):
    url = "/api/wallet/account_config?wallet_id=1"
    cash = lambda: owner.get("/api/overview/net_worth").get_json()["cash"][-1]
    assert owner.post(url, json={"account": "Investimenti", "in_net_worth": True}).status_code == 200
    assert owner.post(url, json={"account": "Banca", "in_net_worth": False}).status_code == 200
    assert cash() == 530
    # Il tab Wallet salva saldo iniziale ed esclusione dello stesso conto
    assert owner.post(url, json={"account": "Investimenti", "initial_balance": 7, "excluded": False}).status_code == 200
    assert cash() == 537
    saved = {row["account"]: row for row in owner.get(url).get_json()}
    assert saved["Banca"]["initial_balance"] == 100


@pytest.mark.parametrize("year, limit, bracket", [(2025, "5.164,57", "scaglione 35%"), (2026, "5.300,00", "scaglione 33%")])
def test_tax_rules_follow_the_tax_year(data, year, limit, bracket):
    html = render_annual_report_html(get_annual_report_data(data, 1, year))
    other = {"5.164,57", "5.300,00", "scaglione 35%", "scaglione 33%"} - {limit, bracket}
    assert limit in html and bracket in html and not any(value in html for value in other)


def test_tax_return_items(data):
    add_movement(data, "Banca", -100, "2025-04-01", category="Farmacia")
    add_movement(data, "Banca", -129.11, "2025-05-01", category="Assistenza sanitaria adulti")
    add_movement(data, "Banca", 50, "2025-06-01", "Income", "Farmacia")  # rimborso
    add_movement(data, "Banca", -70, "2025-07-01", "Transfer", "Farmacia")
    add_movement(data, "Banca", -40, "2024-12-31", category="Farmacia")
    add_movement(data, "Altrui", -500, "2025-04-01", category="Farmacia", wallet_id=2)
    add_movement(data, "Banca", -200, "2025-09-01", category="Scuola")
    items = {item["key"]: item for item in get_tax_return_summary(data, 1, 2025)["items"]}

    assert items["medical"]["amount"] == pytest.approx(179.11)
    assert items["medical"]["benefit"] == pytest.approx(9.5)  # 19% dei 50 € oltre la franchigia
    assert len(items["medical"]["transactions"]) == 3
    assert (items["education"]["amount"], items["education"]["limit"], items["education"]["benefit"]) == (200, 1000, None)
    assert items["sport"]["amount"] == 0
    interest = sum(row["interest"] for row in get_loan_schedule(data, data.execute("SELECT * FROM loans").fetchone()) if row["date"] < "2026")
    assert items["mortgage"]["amount"] == pytest.approx(interest, abs=0.01)
    assert items["mortgage"]["benefit"] == pytest.approx(interest * 0.19, abs=0.01)
    assert (items["pension"]["name"], items["pension"]["amount"], items["pension"]["limit"]) == ("fondo", 200, 5164.57)


def test_tax_return_export(owner, data):
    add_movement(data, "Banca", -1234.5, "2025-04-01", category="Farmacia")
    data.commit()
    body = owner.get("/api/overview/tax_return/export?year=2025").get_data(as_text=True)
    assert body.startswith("\ufeff")
    rows = [line.split(";") for line in body.strip().splitlines()]
    assert rows[1][1:] == ["2025-04-01", "Farmacia", "Banca", "nota", "1234,50"]
    assert rows[-1][-2:] == ["", "200,00"]


@pytest.mark.parametrize("url", ["/api/overview/net_worth", "/api/overview/tax_return", "/api/overview/tax_return/export"])
def test_login_required(client, url):
    assert client.get(url).status_code == 401
