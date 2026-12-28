import json

import pytest
import requests

import app as cotrack
from helpers import Reply
from scraping.scrape_engine import check_vin_recall, scrape_pension_fund_prices


def table(*rows):
    return "<table>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows) + "</table>"


FOPEN = table(["", "CompartoObbligazionarioGarantito", "CompartoBilanciatoObbligazionario", "CompartoBilanciato Azionario"],
              ["data"], ["", "quota", ""], ["31-12-2025", "14,147", "", "23,268", "", "28,416", ""])
SANITA = "<table></table>" * 2 + table(["", "SCUDO", "GARANTITO", "ESPANSIONE"], ["31/01", "10.5", "11.5", "9.8"])
COMETA = table(["DATA", "QUOTA", "ANDP"], *[[f"{d:02d}/01/2025", f"20,{d:02d}", "x"] for d in range(1, 11)])

# url, pagina, prezzi attesi per il comparto "Garantito"
PAGES = {
    "investing": ("https://it.investing.com/f", "<table><tr><th>Data</th><th>Ultimo</th></tr><tr><td>31.12.2025</td><td>12,345</td></tr></table>",
                  [("2025-12-31", 12.345)]),
    "fonte": ("https://www.fondofonte.it/q", '<div class="toggle-acf">2024</div><div class="toggle-content-acf"><p class="toggle_element_row">'
              "<span>Febbraio</span><span>€ 15,5</span></p></div>", [("2024-02-29", 15.5)]),
    "fonchim": ("https://www.fonchim.it/q", "<html></html>", [("2025-01-31", 17.2)]),
    "fopen": ("https://www.fondofopen.it/valori", FOPEN, [("2025-12-31", 14.147)]),
    "fondosanita": ("https://www.fondosanita.it/q", SANITA, [("2000-01-31", 11.5)]),
    "cometa": ("https://www.cometafondo.it/q", COMETA, [(f"2025-01-{d:02d}", 20 + d / 100) for d in range(1, 11)]),
    "mefop": ("https://x.example/tabella.php", json.dumps([{"data": "31/01/2025", "valore": "13,1"}]), [("2025-01-31", 13.1)]),
    "tabelle annuali": ("https://x.example/a", table(["Data", "Valore quota"], ["31/12/2024", "10,1"]) + table(["Data", "Valore quota"], ["31/01/2025", "10,2"]),
                        [("2024-12-31", 10.1), ("2025-01-31", 10.2)]),
    "tabella generica": ("https://x.example/b", table(["Giorno", "Euro"], ["31/01/2025", "10,2"]), [("2025-01-31", 10.2)]),
    "highcharts": ("https://x.example/c", "<script>data:[[Date.UTC(2025, 0, 31), 10.2],[1738584000000, 10.3]]</script>",
                   [("2025-01-31", 10.2), ("2025-02-03", 10.3)]),
    "sito noto con pagina cambiata": ("https://it.investing.com/g", "<p></p>" + table(["Giorno", "Euro"], ["x", "y"], ["31/01/2025", "10,2"]),
                                      [("2025-01-31", 10.2)]),
}
FONCHIM = [{"comparto": "Stabilità", "quote": {"31/01/2025": "19,9"}}, {"comparto": "Garantito", "quote": {"31/01/2025": "17,2"}}]


@pytest.mark.parametrize("name", PAGES)
def test_prices_are_saved_once(owner, db, monkeypatch, name):
    url, page, expected = PAGES[name]
    monkeypatch.setattr(requests, "get", lambda u, **kw: Reply(FONCHIM if u.endswith("quota.json.php") else page))
    for _ in range(2):
        assert scrape_pension_fund_prices("c1", url, cotrack.get_db_connection) == len(expected)
    saved = db.execute("SELECT date, price FROM pension_fund_prices WHERE compartment_id = 'c1' ORDER BY date")
    assert [tuple(r) for r in saved] == expected


@pytest.mark.parametrize("reply", [Reply("errore", 503), Reply("<html>manutenzione</html>"), requests.Timeout()])
def test_unavailable_page_keeps_saved_prices(owner, db, monkeypatch, reply):
    db.execute("INSERT INTO pension_fund_prices VALUES ('c1', '2025-01-01', 9)")
    db.commit()

    def get(*args, **kwargs):
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(requests, "get", get)
    assert scrape_pension_fund_prices("c1", "https://x.example", cotrack.get_db_connection) == 0
    assert db.execute("SELECT COUNT(*) FROM pension_fund_prices").fetchone()[0] == 1


@pytest.mark.parametrize("reply, status, recall", [
    (Reply('<div class="vcr_VinFound">Richiamo 1</div>'), "found", True),
    (Reply('<div class="vcr_VinNotFound"></div>'), "not_found", False),
    (Reply('<div class="vcr_VinNotValid"></div>'), "invalid_vin", False),
    (Reply('<div class="vcr_ServiceUnavailable"></div>'), "error", False),
    (Reply("", 500), "error", False),
    (requests.exceptions.Timeout(), "error", False),
])
def test_recall_check(monkeypatch, reply, status, recall):
    def post(url, data=None, **kwargs):
        assert data == {"VINToCheck": "TMB123"}
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(requests, "post", post)
    result = check_vin_recall("Škoda", " tmb123 ")
    assert (result["status"], result["has_recall"]) == (status, recall)


@pytest.mark.parametrize("brand, vin, status", [("Skoda", "", "no_vin"), ("Fiat", "ZFA123", "unsupported")])
def test_recall_check_without_request(brand, vin, status):
    assert check_vin_recall(brand, vin)["status"] == status
