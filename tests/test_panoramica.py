"""Patrimonio netto, report annuale e 730 usano le stesse funzioni: i loro numeri devono coincidere."""
from datetime import datetime

import pytest

import annual_report
import app as cotrack
from annual_report import get_annual_report_data, render_annual_report_html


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


def test_annual_report_net_worth(data):
    summary = get_annual_report_data(data, 1, 2025)["summary"]
    assert (summary["cash_balance"], summary["total_assets"]) == (130, 130 + 550 + 240)
    assert summary["net_worth"] == pytest.approx(920 - 83.72, abs=0.01)


def test_weekly_report_uses_the_position_value(data):
    summary = cotrack.get_pension_summary(data, "f1")
    assert summary == {"curr_month": "2026-06", "curr_val": 300, "prev_val": 300, "year_ago_val": 200}


@pytest.mark.parametrize("year, limit, bracket", [(2025, "5.164,57", "scaglione 35%"), (2026, "5.300,00", "scaglione 33%")])
def test_tax_rules_follow_the_tax_year(data, year, limit, bracket):
    html = render_annual_report_html(get_annual_report_data(data, 1, year))
    other = {"5.164,57", "5.300,00", "scaglione 35%", "scaglione 33%"} - {limit, bracket}
    assert limit in html and bracket in html and not any(value in html for value in other)
