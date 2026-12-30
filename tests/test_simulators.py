"""Simulatore del ritiro dedicato: il calcolo in JavaScript e il salvataggio dei parametri."""
import json
from pathlib import Path

import pytest
import quickjs

JS = Path(__file__).parent.parent / "static/js"
PARAMS = {"prezzoRid": 0.10, "irpef": 50, "prezzoEnergia": 0.25, "spostamento": 10, "batteria": 2, "costoBatteria": 0}
SUMMER = {"giorni": 30, "immessa": 300, "prelevata": 100}
WINTER = {"giorni": 31, "immessa": 30, "prelevata": 500}


@pytest.fixture(scope="module")
def run():
    context = quickjs.Context()
    context.eval("var window = {};" + (JS / "fotovoltaico.js").read_text(encoding="utf-8"))
    return lambda name, *args: json.loads(context.eval(f"JSON.stringify({name}(...{json.dumps(args)}))"))


def test_rid_compared_with_net_metering(run):
    r = run("simulaRid", [SUMMER, WINTER], 100, PARAMS)
    assert r["rid"] == pytest.approx(330 * 0.05)
    assert r["differenza"] == pytest.approx(16.5 - 100)
    # Ogni kWh usato subito vale il prezzo in bolletta meno il ricavo RID perso
    assert (r["spostati"], r["risparmioSpostati"]) == (pytest.approx(33), pytest.approx(33 * 0.20))
    # D'estate la batteria è limitata dalla capacità (2 kWh x 30), d'inverno dal sole rimasto (27 kWh x 90%)
    assert r["resaBatteria"] == pytest.approx(60 + 24.3)
    assert r["risparmioBatteria"] == pytest.approx(84.3 * 0.25 - 84.3 / 0.9 * 0.05)
    assert r["saldo"] == pytest.approx(r["differenza"] + r["risparmioSpostati"] + r["risparmioBatteria"])


def test_battery_and_shifting_never_exceed_consumption(run):
    r = run("simulaRid", [{**SUMMER, "prelevata": 20}], 0, {**PARAMS, "spostamento": 100, "batteria": 50})
    assert (r["spostati"], r["resaBatteria"]) == (20, 0)


def test_net_metering_average_uses_the_three_years_before_the_switch(run):
    payments = [("scambio_posto", d, a) for d, a in (("2023-12-31", 999), ("2024-06-20", 100), ("2024-11-20", 50), ("2025-06-20", 150),
                                                     ("2026-06-22", 300), ("2027-01-15", 999))] + [("conto_energia", "2025-06-30", 500)]
    items = [dict(zip(("type", "payment_date", "amount"), p)) for p in payments]
    assert run("mediaScambioSulPosto", items, "2027-01") == 200
    assert run("mediaScambioSulPosto", [], "2027-01") == 0


def test_simulator_settings_do_not_touch_the_other_bill_settings(owner):
    url = "/api/bills/config"
    settings = lambda: owner.get(url + "?bills_id=1").get_json()
    assert owner.post(url, json={"bills_id": 1, "gas_unit": "m³", "show_gas": False}).status_code == 200
    assert owner.post(url, json={"bills_id": 1, "rid_params": {"inizio": "2027-01"}}).status_code == 200
    assert (settings()["gas_unit"], settings()["show_gas"], json.loads(settings()["rid_params"])) == ("m³", 0, {"inizio": "2027-01"})
    assert owner.post(url, json={"bills_id": 1, "gas_unit": "Smc"}).status_code == 200
    assert (settings()["gas_unit"], json.loads(settings()["rid_params"])) == ("Smc", {"inizio": "2027-01"})
