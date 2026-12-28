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
