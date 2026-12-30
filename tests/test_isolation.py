import os
import socket

import pytest

import app as cotrack


def test_app_uses_temporary_db_and_fake_settings():
    assert "cotrack-tests-" in os.path.abspath(cotrack.DATABASE_PATH)
    assert cotrack.app.config["SECRET_KEY"] == "test-secret"
    assert not cotrack.app.config["SMTP_SERVER"]
    assert not cotrack.scheduler.running


def test_network_is_blocked():
    with pytest.raises(RuntimeError):
        socket.create_connection(("127.0.0.1", 9))


# I due test seguenti inseriscono lo stesso utente: il secondo a girare fallirebbe se il DB non venisse ripulito.
@pytest.mark.parametrize("run", [1, 2])
def test_db_is_reset_between_tests(db, run):
    assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    db.execute("INSERT INTO users (username, password_hash) VALUES ('a@example.com', 'x')")
    db.commit()


def test_register_and_login(client):
    credentials = {"username": "a@example.com", "password": "pw"}
    assert client.get("/api/wallet/categories").status_code == 401
    assert client.post("/api/auth/register", json=credentials).status_code == 201
    assert client.post("/api/auth/login", json={**credentials, "password": "no"}).status_code == 401
    assert client.post("/api/auth/login", json=credentials).status_code == 200
    assert client.get("/api/wallet/categories").status_code == 200


@pytest.mark.parametrize("language", ["it", "en"])
def test_home_page_renders(client, language):
    response = client.get("/", headers={"Accept-Language": language})
    assert response.status_code == 200 and "tab-panoramica" in response.get_data(as_text=True)
