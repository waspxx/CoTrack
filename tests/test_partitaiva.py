from datetime import datetime

import pytest

from partitaiva import (
    coerce_params, compute_summary, default_params, generate_deadlines, params_for_year, parse_tax_brackets,
)

TODAY = datetime(2025, 6, 15)


def invoice(total, issued="2025-01-10", collected="2025-01-20", **extra):
    return {"totale": total, "data_emissione": issued, "data_incasso": collected, **extra}


def summary(regime="forfettario", params=None, invoices=(), expenses=(), payments=(), accruals=(), year=2025, **kw):
    return compute_summary({"id": 1, "regime": regime}, params or {}, invoices, expenses, payments, accruals,
                           year, today=TODAY, **kw)


def test_forfettario_full_calculation():
    result = summary(
        invoices=[invoice(10000), invoice(20000, collected="2025-03-01")],
        expenses=[{"data": "2025-02-01", "importo": 1000, "deducibile_pct": 100}],
        payments=[{"data": "2025-06-30", "tipo": "inps", "stato": "pagato", "importo": 3400},
                  {"data": "2025-06-30", "tipo": "inps", "stato": "da_pagare", "importo": 9999}],
        accruals=[{"data": "2025-02-01", "importo": 5000}],
    )
    # Reddito 30.000 x 78% = 23.400; imposta (23.400 - 3.400 versati) x 15%; contributi 23.400 x 26,07%
    assert result["income"]["gross_income"] == 23400
    assert result["income"]["tax_base"] == 20000
    assert result["income"]["tax_due"] == 3000
    assert result["contributions"]["due"] == 6100.38
    assert result["contributions"]["remaining"] == 2700.38
    assert result["accrual"]["gap"] == 4100.38
    assert result["net"]["net"] == 19899.62


def test_ordinario_uses_deductible_expenses_and_brackets():
    result = summary(
        regime="ordinario", params={"tax_brackets": "28000:23,50000:35,0:43", "contributions_rate": 0},
        invoices=[invoice(70000)],
        expenses=[{"data": "2025-02-01", "importo": 20000, "deducibile_pct": 50}],
    )
    # Imponibile 60.000: 28.000 x 23% + 22.000 x 35% + 10.000 x 43%
    assert result["income"]["gross_income"] == 60000
    assert result["income"]["tax_due"] == 18440
    assert result["net"]["net"] == 31560


def test_cash_and_accrual_accounting_across_years():
    invoices = [invoice(1000, "2024-12-20", "2025-01-10"), invoice(500, "2025-12-20", None)]
    assert summary(invoices=invoices)["revenue"]["relevant"] == 1000
    assert summary(invoices=invoices, params={"accounting_method": "accrual"})["revenue"]["relevant"] == 500
    assert summary(invoices=invoices)["revenue"]["open_receivables_total"] == 500
    assert summary(invoices=invoices, year=2024)["revenue"]["collected"] == 0


def test_losses_never_produce_negative_tax():
    result = summary(params={"prior_losses": 50000}, invoices=[invoice(10000)])
    assert result["income"]["tax_base"] < 0
    assert result["income"]["tax_due"] == 0


@pytest.mark.parametrize("params, expected_base, expected_due", [
    ({"contributions_rate": 10}, 7800, 780),
    ({"contributions_rate": 10, "contributions_fixed": 18000}, 18000, 1800),
    ({"contributions_rate": 10, "contributions_max_base": 5000}, 5000, 500),
    ({"contributions_rate": 10, "contributions_reduction": 35}, 7800, 507),
])
def test_contribution_base_limits_and_reduction(params, expected_base, expected_due):
    result = summary(params=params, invoices=[invoice(10000)])["contributions"]
    assert (result["base"], result["due"]) == (expected_base, expected_due)


@pytest.mark.parametrize("total, reached, exceeded, immediate", [
    (59499.99, [], False, False),
    (59500, [70], False, False),
    (85000, [70, 85, 95], False, False),
    (85000.01, [70, 85, 95], True, False),
    (100000, [70, 85, 95], True, True),
])
def test_threshold_boundaries(total, reached, exceeded, immediate):
    result = summary(invoices=[invoice(total)])["thresholds"]
    assert [a["level"] for a in result["alerts"] if a["reached"]] == reached
    assert result["threshold_exceeded"] is exceeded
    assert result["immediate_exit_reached"] is immediate


def test_projection_uses_last_three_months():
    invoices = [invoice(1000, collected="2025-01-20")]
    invoices += [invoice(3000, collected=f"2025-{month}-10") for month in ("04", "05", "06")]
    result = summary(invoices=invoices)["thresholds"]
    assert result["months_remaining"] == 6
    assert result["average_monthly_recent"] == 3000
    assert result["projection"] == 28000


def test_projection_counts_months_without_revenue():
    result = summary(invoices=[invoice(3000, collected="2025-05-10")])["thresholds"]
    assert result["average_monthly_recent"] == 1000  # aprile e giugno a zero
    assert result["projection"] == 9000


def test_advances_and_balance():
    advance = {"data": "2025-06-30", "tipo": "imposta_sostitutiva", "periodo": "acconto", "stato": "pagato",
               "importo": 500}
    result = summary(params={"contributions_rate": 0}, invoices=[invoice(10000)], payments=[advance],
                     prior_year_totals={"tax_due": 600, "contributions_due": 400})["advances"]
    assert (result["due"], result["installment_amount"]) == (1000, 500)
    assert result["balance_due"] == 670  # 10.000 x 78% x 15% - 500
    assert summary()["advances"]["first_year"] is True
    assert summary(prior_year_totals={"tax_due": 99.99})["advances"]["due"] == 0


def test_generated_deadlines():
    rows = generate_deadlines({}, 2025, advances_due=1000, balance_due=670)
    assert [(r["data"], r["tipo"], r["importo"]) for r in rows] == [
        ("2025-06-30", "acconto", 500), ("2025-11-30", "acconto", 500), ("2026-06-30", "saldo", 670)]
    assert generate_deadlines({}, 2025, advances_due=0, balance_due=-10) == []


def test_params_by_year_and_coercion():
    by_year = {2022: {"substitute_tax_rate": 5}, 2024: {"substitute_tax_rate": "15"}}
    assert [params_for_year(by_year, y)["substitute_tax_rate"] for y in (2020, 2022, 2023, 2024, 2030)] == [
        5, 5, 5, 15, 15]
    assert params_for_year({}, 2025) == default_params()
    coerced = coerce_params({"vat_rate": "abc", "unknown": 1})
    assert coerced["vat_rate"] == 22
    assert "unknown" not in coerced


def test_tax_brackets_are_sorted_and_invalid_chunks_ignored():
    assert parse_tax_brackets("0:43; 50000:35, x, 28000:23, 10:y") == [(28000, 23), (50000, 35), (0, 43)]


def test_vat_is_not_income():
    result = summary(regime="ordinario", invoices=[invoice(1220, imponibile=1000, iva=220)])
    assert result["income"]["gross_income"] == 1000
    assert result["revenue"]["collected"] == sum(result["revenue"]["by_client"].values()) == 1000


def test_vat_advance_does_not_reduce_tax_balance():
    advance = {"data": "2025-12-27", "tipo": "iva", "periodo": "acconto", "stato": "pagato", "importo": 500}
    assert summary(regime="ordinario", payments=[advance])["advances"]["balance_due"] == 0
