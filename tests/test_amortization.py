"""Il piano di ammortamento esiste in tre copie (app.py, annual_report.py, prestiti.js): devono coincidere."""
import itertools
import json
import re
from pathlib import Path

import pytest
import quickjs

from annual_report import calculate_amortization_schedule
from app import calculate_amortization_py

IMPLEMENTATIONS = [calculate_amortization_py, calculate_amortization_schedule]
EXTRA = {"type": "extra", "date": "2024-06-10", "amount": 200.0}
RATE_CHANGE = {"type": "rate_change", "date": "2024-09-01", "amount": 5.0}


@pytest.fixture(params=IMPLEMENTATIONS, ids=["app", "annual_report"])
def amortize(request):
    return request.param


def test_known_french_loan(amortize):
    # 10.000 al 12% annuo in 12 rate: rata 888,49 e interessi totali 661,85
    schedule = amortize(10000, 12, 12, "2024-01-15")
    assert len(schedule) == 12
    assert all(row["installment"] == pytest.approx(888.49, abs=0.005) for row in schedule)
    assert schedule[0]["interest"] == pytest.approx(100)
    assert sum(row["interest"] for row in schedule) == pytest.approx(661.85, abs=0.01)
    assert sum(row["principal"] for row in schedule) == pytest.approx(10000)
    assert schedule[-1]["remaining"] == pytest.approx(0, abs=0.01)


def test_zero_rate_and_additional_charges(amortize):
    schedule = amortize(1200, 0, 12, "2024-01-15", additional_charges=2.5)
    assert [row["installment"] for row in schedule] == [102.5] * 12
    assert sum(row["interest"] for row in schedule) == 0


@pytest.mark.parametrize("payment_day, expected", [
    ("last", ["2024-01-31", "2024-02-29", "2024-03-31", "2024-04-30"]),
    ("30", ["2024-01-30", "2024-02-29", "2024-03-30", "2024-04-30"]),
    ("5", ["2024-01-05", "2024-02-05", "2024-03-05", "2024-04-05"]),
])
def test_payment_dates(amortize, payment_day, expected):
    schedule = amortize(400, 0, 4, "2023-12-31", payment_day=payment_day)
    assert [row["date"] for row in schedule] == expected


def test_extra_payment_shortens_term_or_lowers_installment(amortize):
    extra = [{"type": "extra", "date": "2024-03-10", "amount": 300.0}]
    # Dopo 3 rate da 100 e 300 di rimborso restano 600: 6 rate da 100 oppure 9 da 66,67
    term = amortize(1200, 0, 12, "2023-12-31", payments=extra, strategy="term")
    payment = amortize(1200, 0, 12, "2023-12-31", payments=extra, strategy="payment")
    assert term[2]["remaining"] == payment[2]["remaining"] == pytest.approx(600)
    assert len(term) == 9
    assert len(payment) == 12
    assert payment[3]["installment"] == pytest.approx(66.67, abs=0.005)


def test_rate_change_recalculates_installment(amortize):
    change = [{"type": "rate_change", "date": "2024-07-01", "amount": 0.0}]
    schedule = amortize(10000, 12, 12, "2023-12-31", payments=change)
    assert schedule[5]["interest"] > 0
    assert [row["interest"] for row in schedule[6:]] == [0] * 6
    assert schedule[6]["installment"] == pytest.approx(schedule[5]["remaining"] / 6)


def test_extra_payment_larger_than_debt_closes_the_loan(amortize):
    extra = [{"type": "extra", "date": "2024-02-10", "amount": 5000.0}]
    schedule = amortize(1200, 0, 12, "2023-12-31", payments=extra)
    assert len(schedule) == 2
    assert schedule[-1]["remaining"] == 0


@pytest.fixture(scope="module")
def js_amortize():
    source = (Path(__file__).parent.parent / "static/js/prestiti.js").read_text(encoding="utf-8")
    context = quickjs.Context()
    for name in ("addMonths", "getMonthDiff", "calculateAmortization"):
        context.eval(re.search(rf"^function {name}\(.*?^}}", source, re.S | re.M).group(0))
    context.eval("function run(args) { return JSON.stringify(calculateAmortization(...JSON.parse(args))); }")
    return lambda *args: json.loads(context.get("run")(json.dumps(args)))


@pytest.mark.parametrize("principal, rate, custom, strategy, payments, day", itertools.product(
    (100000, 1234.56), (0, 3.5), (None, 900), ("term", "payment"),
    ([], [EXTRA], [RATE_CHANGE], [EXTRA, RATE_CHANGE]), ("last", "15"),
))
def test_all_implementations_agree(js_amortize, principal, rate, custom, strategy, payments, day):
    args = (principal, rate, 120, "2024-01-31", custom, payments, 2.0, day, strategy)
    expected = calculate_amortization_py(*args)
    assert calculate_amortization_schedule(*args) == expected

    js = js_amortize(principal, rate, 120, "2024-01-31", custom,
                     [p for p in payments if p["type"] == "extra"],
                     [p for p in payments if p["type"] == "rate_change"], 2.0, day, strategy)
    assert len(js) == len(expected)
    for js_row, row in zip(js, expected):
        assert js_row["date"] == row["date"]
        assert js_row["remaining"] == pytest.approx(row["remaining"], abs=1e-6)
        assert js_row["interest"] == pytest.approx(row["interest"], abs=1e-6)
