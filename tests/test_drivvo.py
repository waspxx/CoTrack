import pytest
import requests

from drivvo_sync import DrivvoSyncService
from helpers import Reply

VEHICLES = [{"id_veiculo": 7, "placa": "AB-123 CD", "marca": "Marca", "modelo": "Modello", "nome": "Auto"},
            {"id_veiculo": 8, "placa": "ZZ999ZZ", "marca": "Altra", "modelo": "Due", "nome": "Altra"}]
CATALOG = {
    "/veiculo/web": VEHICLES,
    "/combustivel": [{"id_combustivel": 1, "nome": "Benzina"}, {"id_combustivel": 2, "nome": "Metano"}],
    "/tipoDespesa": [{"id_tipo_despesa": 11, "nome": "Parcheggio"}],
    "/tipoServico": [{"id_tipo_servico": 21, "nome": "Filtro olio"}, {"id_tipo_servico": 22, "nome": "Manodopera"}],
    "/tipoReceita": [{"id_tipo_receita": 31, "nome": "Rimborso"}],
}


@pytest.fixture
def drivvo(monkeypatch):
    """Servizio nuovo per ogni test, con le richieste registrate in .sent e risposte forzabili in .override."""
    for name, value in (("ENABLED", "true"), ("EMAIL", "a@example.com"), ("PASSWORD", "segreta")):
        monkeypatch.setenv(f"DRIVVO_{name}", value)
    service = DrivvoSyncService()
    service.sent, service.override, service.logins = [], {}, 0

    def reply(method, url, payload=None):
        path = url.removeprefix("https://api.drivvo.com")
        if path == "/autenticacao/login":
            service.logins += 1
            service.login_payload = payload
            return service.override.get(path) or Reply({"token": f"t{service.logins}"})
        if method == "POST":
            service.sent.append((path, payload))
        queued = service.override.get((method, path))
        if queued:
            return queued.pop(0)
        return Reply(CATALOG[path] if method == "GET" else {"id": 99})

    monkeypatch.setattr(requests, "get", lambda url, **kw: reply("GET", url))
    monkeypatch.setattr(requests, "post", lambda url, json=None, **kw: reply("POST", url, json))
    return service


def test_not_configured_never_calls_drivvo(drivvo, monkeypatch):
    monkeypatch.setenv("DRIVVO_ENABLED", "false")
    assert drivvo.sync_activity({"type": "refuel"}, plate="AB123CD") is None
    assert drivvo.logins == 0 and drivvo.sent == []


def test_login_hashes_password_and_reuses_token(drivvo):
    assert drivvo.login() == drivvo.login() == "t1"
    assert drivvo.logins == 1
    assert "segreta" not in str(drivvo.login_payload)


def test_failed_login_sends_nothing(drivvo):
    drivvo.override["/autenticacao/login"] = Reply({}, 500)
    assert drivvo.sync_activity({"type": "expense", "cost": 5}, plate="AB123CD") is None
    assert drivvo.sent == []


def test_expired_token_is_renewed(drivvo):
    drivvo.override[("GET", "/veiculo/web")] = [Reply({}, 401)]
    assert drivvo.get_vehicles() == VEHICLES
    assert drivvo.logins == 2


@pytest.mark.parametrize("search, expected", [
    ({"plate": "ab 123.cd"}, 7),
    ({"plate": "ZZ999ZZ", "brand": "Marca", "model": "Modello"}, 8),
    ({"brand": "marca", "model": "MODELLO"}, 7),
    ({"brand": "Sconosciuta"}, None),
])
def test_vehicle_lookup(drivvo, search, expected):
    found = drivvo.find_vehicle(**search)
    assert (found and found["id_veiculo"]) == expected


def test_refuel_payload(drivvo):
    drivvo.sync_activity({"type": "refuel", "date": "2025-03-01T10:20:00.000", "fuelType": "CNG", "priceUnit": 1.5,
                          "totalCost": 15, "odometer": "1000.0", "isFull": 0}, plate="AB123CD")
    [(path, body)] = drivvo.sent
    assert path == "/abastecimento"
    assert {k: body[k] for k in ("id_veiculo", "id_combustivel", "preco", "valor_total", "volume", "odometro",
                                 "tanque_cheio", "data")} == {
        "id_veiculo": 7, "id_combustivel": 2, "preco": 1.5, "valor_total": 15, "volume": 10, "odometro": 1000,
        "tanque_cheio": False, "data": "2025-03-01 10:20:00"}


def test_expense_creates_missing_type(drivvo):
    drivvo.override[("POST", "/tipoDespesa")] = [Reply({"id_tipo_despesa": 12})]
    drivvo.sync_activity({"type": "expense", "category": "Pedaggio", "cost": 4.5}, plate="AB123CD")
    assert [path for path, _ in drivvo.sent] == ["/tipoDespesa", "/despesa"]
    [item] = drivvo.sent[1][1]["tipos_despesa"]
    assert (item["id_tipo_despesa"], item["valor"]) == (12, 4.5)


@pytest.mark.parametrize("description, expected", [
    ('{"Filtro olio": 20, "Manodopera": 50}', [(21, 20), (22, 50)]),
    ("Manodopera", [(22, 70)]),
])
def test_service_items(drivvo, description, expected):
    drivvo.sync_activity({"type": "service", "description": description, "cost": 70}, plate="AB123CD")
    [(path, body)] = drivvo.sent
    assert path == "/servico"
    assert [(i["id_tipo_servico"], i["valor"]) for i in body["tipos_servico"]] == expected


def test_income_payload(drivvo):
    drivvo.sync_activity({"type": "income", "amount": 30}, plate="AB123CD")
    [(path, body)] = drivvo.sent
    assert (path, body["valor"], body["id_tipo_receita"]) == ("/receita", 30, 31)


@pytest.mark.parametrize("entry, expected", [
    ({"targetOdometer": 50000, "targetDate": "2025-05-01 00:00:00"}, (True, 50000, 0, 0, 0)),
    ({"isRecurring": 1, "recurrenceVal": 2, "recurrenceUnit": "years", "recurrenceKm": 15000}, (False, 0, 2, 3, 15000)),
])
def test_reminder_payload(drivvo, entry, expected):
    drivvo.sync_activity({"type": "reminder", "description": "Filtro olio", **entry}, plate="AB123CD")
    [(path, body)] = drivvo.sent
    assert path == "/lembrete"
    assert tuple(body[k] for k in ("unico_repetir", "odometro", "repetir_tempo", "periodo", "repetir_distancia")) == expected


def test_unknown_vehicle_or_type_is_skipped(drivvo):
    assert drivvo.sync_activity({"type": "refuel"}, plate="XX000XX") is None
    assert drivvo.sync_activity({"type": "altro"}, plate="AB123CD") is None
    assert drivvo.sent == []
