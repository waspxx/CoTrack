import pytest
import requests

from drivvo_sync import DrivvoSyncService, get_drivvo_service, hash_password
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
    monkeypatch.setenv("DRIVVO_ENABLED", "true")
    service = DrivvoSyncService("a@example.com", hash_password("segreta"))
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


def login_as(client, user_id):
    with client.session_transaction() as session:
        session["user_id"] = user_id


def test_credentials_are_per_user(drivvo, owner, db, monkeypatch):
    monkeypatch.setenv("DRIVVO_EMAIL", "env@example.com")
    monkeypatch.setenv("DRIVVO_PASSWORD", "env")
    db.execute("INSERT INTO users (id, username, password_hash) VALUES (2, 'b@example.com', 'x')")
    db.commit()
    status = lambda: owner.get("/api/drivvo/status").json

    assert status() == {"configured": True, "email": "env@example.com"}  # .env vale per il primo utente
    login_as(owner, 2)
    assert status() == {"configured": False, "email": None}
    assert owner.post("/api/drivvo/config", json={"email": "b@example.com", "password": "mia"}).status_code == 200
    assert status() == {"configured": True, "email": "b@example.com"}
    assert get_drivvo_service(db, 2).password_md5 == hash_password("mia")
    assert "mia" not in [r["value"] for r in db.execute("SELECT value FROM configurations")]
    login_as(owner, 1)
    assert status()["email"] == "env@example.com"

    login_as(owner, 2)
    assert owner.post("/api/drivvo/config", json={"email": "", "password": ""}).status_code == 200
    assert status()["configured"] is False


@pytest.mark.parametrize("body", [{"email": "b@example.com"}, {"password": "x"}, {"email": "b@example.com", "password": "errata"}])
def test_invalid_credentials_are_not_saved(drivvo, owner, db, body):
    drivvo.override["/autenticacao/login"] = Reply({}, 401)
    assert owner.post("/api/drivvo/config", json=body).status_code == 400
    assert db.execute("SELECT COUNT(*) FROM configurations WHERE key LIKE '%drivvo%'").fetchone()[0] == 0


def test_new_activity_uses_the_users_account(drivvo, owner, monkeypatch):
    used = []
    monkeypatch.setattr(DrivvoSyncService, "sync_activity_async", lambda self, entry, **kw: used.append((self.email, entry["id"])))
    owner.post("/api/drivvo/config", json={"email": "mio@example.com", "password": "x"})
    entry = {"garage_id": 1, "id": "act-1", "vehicleId": "v1", "type": "expense", "date": "2025-01-10", "cost": 5}
    assert owner.post("/api/vehicle-entries", json=entry).status_code == 201
    assert used == [("mio@example.com", "act-1")]
