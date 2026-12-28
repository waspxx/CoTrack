import io

import pytest

import app as cotrack
from helpers import make_pdf


def upload(client, url, *lines, **form):
    return client.post(url, data={"file": (io.BytesIO(make_pdf(*lines)), "x.pdf"), **form})


def ai_replies(monkeypatch, **result):
    monkeypatch.setattr(cotrack, "get_available_ai_providers", lambda: [{"id": "gemini"}])
    monkeypatch.setattr(cotrack, "execute_ai_completion", lambda *a, **k: {"provider": "gemini", "model": "m", **result})


STATEMENT = ("15/03/2025 Rata 350,00", "15.04.2025 Rata 1.234,56", "Rata 15-05-2025 -1,234.56", "Saldo 99,00", "01.06.2025 nota")
PAYMENTS = [("2025-03-15", 350), ("2025-04-15", 1234.56), ("2025-05-15", 1234.56)]


def payments(response):
    return [(t["date"], t["amount"]) for t in response.json["transactions"]]


def test_loan_statement_without_ai(owner):
    assert payments(upload(owner, "/api/loans/parse_statement_pdf", *STATEMENT)) == PAYMENTS


@pytest.mark.parametrize("result", [
    {"success": False, "text": "", "error": "429"}, {"success": True, "text": "non json"}, {"success": True, "text": "{}"},
])
def test_loan_statement_falls_back_when_ai_fails(owner, monkeypatch, result):
    ai_replies(monkeypatch, **result)
    assert payments(upload(owner, "/api/loans/parse_statement_pdf", *STATEMENT)) == PAYMENTS


@pytest.mark.parametrize("text", [
    '[{"date": "2025-01-01", "amount": 5}]', '```json\n[{"date": "2025-01-01", "amount": 5}]\n```',
    '{"transactions": [{"date": "2025-01-01", "amount": 5}]}',
])
def test_loan_statement_with_ai(owner, monkeypatch, text):
    ai_replies(monkeypatch, success=True, text=text)
    assert payments(upload(owner, "/api/loans/parse_statement_pdf", *STATEMENT)) == [("2025-01-01", 5)]


def contributions(response):
    return [tuple(c[k] for k in ("month", "tfr", "worker_contrib", "employer_contrib", "total_value"))
            for c in response.json["contributions"]]


PAYSLIP = ("Marzo 2025", "TFR al 31.03.2025 1.234,56", "Contributo dipendente 50,00", "Contributo azienda 70,00")


def test_pension_payslip(owner):
    assert contributions(upload(owner, "/api/pension_funds/parse_pdf", *PAYSLIP)) == [
        ("2025-03", 1234.56, 50, 70, pytest.approx(1354.56))]


def test_pension_falls_back_when_ai_fails(owner, monkeypatch):
    ai_replies(monkeypatch, success=False, text="", error="429")
    assert contributions(upload(owner, "/api/pension_funds/parse_pdf", *PAYSLIP))[0][1] == 1234.56


def test_pension_statement(owner):
    response = upload(owner, "/api/pension_funds/parse_pdf",
                      "Contributo 1.100,00 Garantito 50,00 70,00 0,00 61,000 20,000 0,00 31/01/2025",
                      "Contributo 200,00 Garantito 10,00 20,00 0,00 11,500 20,000 0,00 30/04/2025",
                      "Contributo 0,00 Garantito 0,00 0,00 0,00 0,000 20,000 0,00 31/05/2025")
    assert response.json["type"] == "statement"
    assert contributions(response) == [("2025-04", 200, 10, 20, 230), ("2025-01", 1100, 50, 70, 1220)]


def test_payroll(owner):
    [salary] = upload(owner, "/api/salaries/parse_pdf", "Periodo: Marzo 2025", "Dipendente: Rossi Maria",
                      "Totale competenze 2.500,00", "Trattenuta IRPEF 400,00", "Netto in busta 1.800,50").json["salaries"]
    assert (salary["month"], salary["person_name"], salary["gross"], salary["net"]) == ("2025-03", "Rossi Maria", 2500, 1800.5)
    assert [(i["label"], i["amount"], i["item_type"]) for i in salary["items"]] == [("IRPEF", 400, "deduction")]


def test_directa_order(owner, db, monkeypatch):
    monkeypatch.setattr(cotrack, "resolve_ticker_from_isin", lambda isin: "TICK.MI")
    order = ("ISIN IE00B4L5Y983", "Tipo di Operazione: Vendita", "3.02.2025 10:00:00 Eseguito 1.000 12.500,00 12,50", "Commissioni: 5,00")
    url = "/api/import_pdf?portfolio_id=1"
    assert upload(owner, url, *order).status_code == 200
    assert upload(owner, url, *order).status_code == 400  # gia' importato
    assert [tuple(r) for r in db.execute("SELECT date, asset_name, ticker, operation_type, quantity, total_value, price_per_share, fees FROM transactions")] == [
        ("2025-02-03", "IE00B4L5Y983", "TICK.MI", "Sell", 1000, 12500, 12.5, 5)]


@pytest.mark.parametrize("url", ["/api/loans/parse_statement_pdf", "/api/pension_funds/parse_pdf", "/api/salaries/parse_pdf",
                                 "/api/import_pdf?portfolio_id=1"])
def test_corrupt_pdf_is_an_error_not_a_crash(owner, url):
    response = owner.post(url, data={"file": (io.BytesIO(b"non un pdf"), "x.pdf")})
    assert response.status_code >= 400 and response.json["errore"]
