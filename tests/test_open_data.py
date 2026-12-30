"""Prezzi dei carburanti (MIMIT) e inflazione (Eurostat): le fonti esterne sono simulate."""
import datetime

import pytest
import requests

import app as cotrack
from helpers import Reply

TODAY = datetime.date.today()
FRESH, STALE = (day.strftime("%d/%m/%Y 08:00:00") for day in (TODAY, TODAY - datetime.timedelta(days=60)))
HEADER = "Estrazione del 2026-12-29\n"
STATIONS = HEADER + """idImpianto|Gestore|Bandiera|Tipo Impianto|Nome Impianto|Indirizzo|Comune|Provincia|Latitudine|Longitudine
1|G|Eni|Stradale|N|VIA UNO 1|BOLOGNA|BO|44.50|11.34
2|G|Q8|Stradale|N|VIA DUE 2|CASALECCHIO DI RENO|BO|44.47|11.27
3|G|Eni|Stradale|N|VIA TRE 3|MODENA|MO|44.64|10.92
4|G|Eni|Stradale|N|riga|spezzata
5|G|Esso|Stradale|N|VIA CINQUE 5|BOLOGNA|BO|0|0
"""
PRICES = HEADER + f"""idImpianto|descCarburante|prezzo|isSelf|dtComu
1|Metano|1.500|0|{FRESH}
1|Metano|1.450|1|{FRESH}
1|Metano|1.000|1|{STALE}
2|Metano|1.400|0|{FRESH}
3|Metano|1.300|0|{FRESH}
2|Metano|n.d.|1|{FRESH}
2|Gasolio|1.700|1|{FRESH}
"""


@pytest.fixture
def web(monkeypatch):
    """Risponde alle fonti esterne e conta le richieste; web['down'] simula un sito irraggiungibile."""
    state = {"calls": [], "down": False}

    def get(url, **kwargs):
        state["calls"].append(url)
        if state["down"]:
            raise requests.ConnectionError("irraggiungibile")
        if "eurostat" in url:
            return Reply({"dimension": {"time": {"category": {"index": {"2025-01": 0, "2025-02": 1, "2025-03": 2}}}}, "value": {"0": 99.5, "1": 100.1}})
        return Reply(STATIONS if "anagrafica" in url else PRICES)

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(cotrack, "_fuel_cache", {"time": 0})
    monkeypatch.setattr(cotrack, "_inflation_next_check", 0)
    return state


def search(client, **params):
    return client.get("/api/fuel_prices", query_string={"fuel": "Metano", "place": "Bologna (BO)", "radius": 20, **params})


def test_cheapest_stations_within_radius(owner, web):
    stations = search(owner).get_json()
    assert [(s["brand"], s["price"], s["self_service"]) for s in stations] == [("Q8", 1.4, False), ("Eni", 1.45, True)]
    assert stations[0]["distance"] == pytest.approx(6.5, abs=0.3) and stations[1]["distance"] == 0
    assert stations[0]["updated"] == TODAY.isoformat()
    assert [s["price"] for s in search(owner, radius=50).get_json()] == [1.3, 1.4, 1.45]
    assert [s["price"] for s in search(owner, fuel="Diesel").get_json()] == [1.7]
    assert len(web["calls"]) == 3  # anagrafica e prezzi per ciascun carburante: il resto viene dalla memoria
    assert owner.get("/api/fuel_prices/places").get_json() == ["BOLOGNA (BO)", "CASALECCHIO DI RENO (BO)", "MODENA (MO)"]


@pytest.mark.parametrize("params, status", [({"fuel": "Elettrico"}, 400), ({"place": "Atlantide (XX)"}, 404), ({"place": ""}, 404)])
def test_invalid_searches(owner, web, params, status):
    response = search(owner, **params)
    assert response.status_code == status and response.get_json()["errore"]


def test_source_down_is_reported_and_retried(owner, web):
    web["down"] = True
    assert search(owner).status_code == 502
    web["down"] = False
    assert search(owner).status_code == 200


def test_inflation_is_stored_and_fetched_once_a_day(owner, web):
    expected = {"2025-01": 99.5, "2025-02": 100.1}
    assert owner.get("/api/inflation").get_json() == expected
    assert owner.get("/api/inflation").get_json() == expected
    assert len(web["calls"]) == 1


def test_inflation_survives_a_source_failure(owner, web, db):
    db.execute("INSERT INTO inflation_index VALUES ('2024-12', 98)")
    db.commit()
    web["down"] = True
    assert owner.get("/api/inflation").get_json() == {"2024-12": 98}


@pytest.mark.parametrize("url", ["/api/fuel_prices", "/api/fuel_prices/places", "/api/inflation"])
def test_login_required(client, url):
    assert client.get(url).status_code == 401
