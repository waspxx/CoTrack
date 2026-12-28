"""Isola i test da .env, DB reale, rete e scheduler. Tutto va predisposto PRIMA di importare app.py."""
import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path

import dotenv
import pytest
from apscheduler.schedulers.background import BackgroundScheduler

ROOT = Path(__file__).resolve().parent.parent
WORKDIR = Path(tempfile.mkdtemp(prefix="cotrack-tests-"))

for name in ("GEMINI_API_KEY", "OPENROUTER_API_KEY", "SMTP_SERVER", "SMTP_USERNAME", "SMTP_PASSWORD",
             "MAIL_DEFAULT_SENDER", "DRIVVO_EMAIL", "DRIVVO_PASSWORD"):
    os.environ.pop(name, None)
os.environ.update(SECRET_KEY="test-secret", HASS_WEBHOOK_TOKEN="test-token", DRIVVO_ENABLED="false",
                  WEEKLY_AI_REPORT_ENABLED="false")


def _blocked(*args, **kwargs):
    raise RuntimeError("Accesso alla rete bloccato nei test")


dotenv.load_dotenv = lambda *args, **kwargs: False
socket.socket.connect = _blocked
socket.getaddrinfo = _blocked
BackgroundScheduler.start = lambda self, *args, **kwargs: None
BackgroundScheduler.shutdown = lambda self, *args, **kwargs: None

# app.py usa il percorso relativo data/cotrack.db: la cartella di lavoro decide quale DB viene creato.
os.chdir(WORKDIR)
sys.path.insert(0, str(ROOT))

import app as cotrack  # noqa: E402

DB_PATH = WORKDIR / "data" / "cotrack.db"
assert Path(cotrack.DATABASE_PATH).resolve() == DB_PATH.resolve()
EMPTY_DB = WORKDIR / "empty.db"
shutil.copyfile(DB_PATH, EMPTY_DB)


def pytest_unconfigure(config):
    os.chdir(ROOT)
    shutil.rmtree(WORKDIR, ignore_errors=True)


@pytest.fixture(autouse=True)
def clean_state():
    """Ogni test parte da un DB appena inizializzato e da contatori di rate limit azzerati."""
    shutil.copyfile(EMPTY_DB, DB_PATH)
    cotrack.limiter.reset()


@pytest.fixture
def db():
    conn = cotrack.get_db_connection()
    yield conn
    conn.close()


@pytest.fixture
def client():
    return cotrack.app.test_client()


@pytest.fixture
def owner(client, db):
    """Client autenticato come utente 1, proprietario di un contenitore per ogni sezione."""
    db.executescript("""
        INSERT INTO users (id, username, password_hash) VALUES (1, 'a@example.com', 'x');
        INSERT INTO portfolios (id, user_id, name) VALUES (1, 1, 'p');
        INSERT INTO wallets (id, user_id, name) VALUES (1, 1, 'w');
        INSERT INTO bills_profiles (id, user_id, name) VALUES (1, 1, 'b');
        INSERT INTO garages (id, user_id, name) VALUES (1, 1, 'g');
        INSERT INTO vehicles (id, brand, model, type, garage_id, odometer) VALUES ('v1', 'Marca', 'Modello', 'car', 1, 200000);
        INSERT INTO loans (id, name, principal, interest_rate, term_months, start_date, user_id)
            VALUES ('l1', 'mutuo', 1000, 1, 12, '2025-01-01', 1);
        INSERT INTO salary_groups (id, name, user_id) VALUES (1, 's', 1);
        INSERT INTO pension_fund_groups (id, name, user_id) VALUES (1, 'pg', 1);
        INSERT INTO pension_funds (id, pension_fund_group_id, name) VALUES ('f1', 1, 'fondo');
        INSERT INTO pension_fund_compartments (id, fund_id, name) VALUES ('c1', 'f1', 'Garantito');
    """)
    with client.session_transaction() as session:
        session["user_id"] = 1
    return client
