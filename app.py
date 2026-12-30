import os
from dotenv import load_dotenv

load_dotenv()

from flask import Flask, g, has_request_context, render_template, request, jsonify, make_response, send_file, session
from flask_babel import Babel, _, format_currency
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import requests
from bs4 import BeautifulSoup
import re
import pandas as pd
import os
import yfinance as yf
from datetime import datetime
import json
import math
import statistics
import csv
from io import StringIO
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import threading
import secrets
from datetime import timedelta
from apscheduler.schedulers.background import BackgroundScheduler
import atexit
import hmac

try:
    from google import genai
except ImportError:
    genai = None

try:
    import PyPDF2
except ImportError:
    PyPDF2 = None

try:
    import justetf_scraping
except ImportError:
    justetf_scraping = None

from drivvo_sync import DrivvoSyncService, get_drivvo_service, hash_password
from budgetbakers_sync import budgetbakers_service, execute_wallet_triggers
from wallet_taxonomy import get_macro_category, get_category_group, WALLET_TAXONOMY, MACRO_CATEGORIES, CATEGORY_TO_GROUP, get_taxonomy_hierarchy
from scraping.scrape_engine import check_vin_recall, fetch_fuel_prices, fetch_fuel_stations, fetch_inflation_index, parse_price
from annual_report import (
    get_annual_report_data, get_net_worth_history, get_pension_deductible_limit, get_pension_fund_history,
    get_pension_value, get_tax_return_summary, render_annual_report_html, send_annual_report_email
)
from partitaiva import (
    PARAM_DEFS, PAYMENT_TYPES, REGIMES,
    coerce_params, compute_summary, default_params, generate_deadlines, params_for_year,
)

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') # Obbligatoria per i form con Flask-WTF
# Configurazione del database SQLite
app.config['GEMINI_API_KEY'] = os.environ.get('GEMINI_API_KEY')
app.config['GEMINI_MODEL_PRIMARY'] = os.environ.get('GEMINI_MODEL_PRIMARY', 'gemini-4-hydrogen')
app.config['GEMINI_MODEL_FALLBACK'] = os.environ.get('GEMINI_MODEL_FALLBACK', 'gemini-3.5-flash-lite')
app.config['AI_PROVIDER'] = os.environ.get('AI_PROVIDER', 'gemini').lower().strip()
app.config['OPENROUTER_API_KEY'] = os.environ.get('OPENROUTER_API_KEY')
app.config['OPENROUTER_MODEL'] = os.environ.get('OPENROUTER_MODEL', 'google/gemini-2.5-flash')
app.config['OPENROUTER_BASE_URL'] = os.environ.get('OPENROUTER_BASE_URL', 'https://openrouter.ai/api/v1').rstrip('/')
app.config['BABEL_DEFAULT_LOCALE'] = 'en'
app.config['BABEL_SUPPORTED_LOCALES'] = ['en', 'it']
app.config['SMTP_SERVER'] = os.environ.get('SMTP_SERVER')
app.config['SMTP_PORT'] = int(os.environ.get('SMTP_PORT', 587))
app.config['SMTP_USERNAME'] = os.environ.get('SMTP_USERNAME')
app.config['SMTP_PASSWORD'] = os.environ.get('SMTP_PASSWORD')
app.config['MAIL_DEFAULT_SENDER'] = os.environ.get('MAIL_DEFAULT_SENDER')
app.config['HASS_WEBHOOK_TOKEN'] = os.environ.get('HASS_WEBHOOK_TOKEN')
app.config['WEEKLY_AI_REPORT_ENABLED'] = os.environ.get('WEEKLY_AI_REPORT_ENABLED', 'false').lower() in ('true', '1', 'yes')

def get_locale():
    if 'language' in session:
        return session['language']
    return request.accept_languages.best_match(app.config['BABEL_SUPPORTED_LOCALES'])

babel = Babel(app, locale_selector=get_locale)

@app.context_processor
def inject_locale():
    return dict(get_locale=get_locale)
DB_FOLDER = 'data'
DB_NAME = 'cotrack.db'
DATABASE_PATH = os.path.join(DB_FOLDER, DB_NAME)

try:
    from flask_limiter import Limiter
except ImportError:
    Limiter = None

def get_client_ip():
    if request.headers.get('X-Forwarded-For'):
        return request.headers.get('X-Forwarded-For').split(',')[0].strip()
    return request.remote_addr or '127.0.0.1'

if Limiter:
    limiter = Limiter(
        key_func=get_client_ip,
        app=app,
        default_limits=[],
        storage_uri="memory://"
    )
else:
    class DummyLimiter:
        def limit(self, *args, **kwargs):
            def decorator(f):
                return f
            return decorator
    limiter = DummyLimiter()

@app.errorhandler(429)
def ratelimit_handler(e):
    return jsonify({"errore": _("Too many requests. Please try again later.")}), 429

import time

# Istanza globale per tvdatafeed e cache in memoria per minimizzare le richieste
tv_instance = None
tv_lock = threading.Lock()
tv_cache = {}
CACHE_TTL = 300  # Tempo di validità della cache in secondi (5 minuti)

def get_tv_hist_cached(ticker):
    global tv_instance
    now = time.time()
    if ticker in tv_cache and (now - tv_cache[ticker][1]) < CACHE_TTL:
        cached_val = tv_cache[ticker][0]
        if cached_val is not None and not cached_val.empty:
            return cached_val

    with tv_lock:
        # Ricontrolla la cache dopo aver acquisito il lock
        now = time.time()
        if ticker in tv_cache and (now - tv_cache[ticker][1]) < CACHE_TTL:
            cached_val = tv_cache[ticker][0]
            if cached_val is not None and not cached_val.empty:
                return cached_val

        for attempt in range(2):
            try:
                if tv_instance is None:
                    from tvDatafeed import TvDatafeed
                    tv_instance = TvDatafeed()

                from tvDatafeed import Interval
                # Scarichiamo 5000 barre, usate poi sia per il prezzo attuale che per lo storico
                data = tv_instance.get_hist(symbol=ticker, exchange='OTCB', interval=Interval.in_daily, n_bars=5000)
                if data is not None and not data.empty and 'close' in data.columns:
                    tv_cache[ticker] = (data, time.time())
                    return data
                else:
                    tv_instance = None
            except Exception as e:
                print(f"Errore tvdatafeed tentativo {attempt + 1} per {ticker}: {e}")
                tv_instance = None
            if attempt == 0:
                time.sleep(0.5)

    return None

def get_borsa_italiana_bond_price(isin: str):
    """Recupera la quotazione ufficiale più recente per un BTP o obbligazione da Borsa Italiana."""
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
    mot_urls = [
        f'https://www.borsaitaliana.it/borsa/obbligazioni/mot/btp/scheda/{isin}.html?lang=it',
        f'https://www.borsaitaliana.it/borsa/obbligazioni/mot/bot/scheda/{isin}.html?lang=it',
        f'https://www.borsaitaliana.it/borsa/obbligazioni/mot/cct/scheda/{isin}.html?lang=it',
    ]
    tlx_url = f'https://www.borsaitaliana.it/borsa/obbligazioni/eurotlx/scheda/{isin}.html?lang=it'
    urls = (mot_urls + [tlx_url]) if isin.upper().startswith('IT') else ([tlx_url] + mot_urls)
    for url in urls:
        try:
            r = requests.get(url, headers=headers, timeout=5)
            if r.status_code == 200 and 'scheda' in r.url:
                soup = BeautifulSoup(r.text, 'html.parser')
                el = soup.select_one('span.-formatPrice')
                if el:
                    val_str = el.get_text(strip=True).replace('.', '').replace(',', '.')
                    price = float(val_str)
                    date_match = re.search(r'(\d{2}/\d{2}/\d{2})', r.text)
                    if date_match:
                        d, m, y = date_match.group(1).split('/')
                        date_str = f'20{y}-{m}-{d}'
                    else:
                        date_str = datetime.today().strftime('%Y-%m-%d')
                    return price, date_str
        except Exception:
            continue
    return None, None

# --- CACHE PER JUSTETF SCRAPING ---
etf_overview_cache = None

def get_ticker_from_isin(isin_code):
    global etf_overview_cache
    if justetf_scraping is None:
        return None
        
    if etf_overview_cache is None:
        try:
            # Carica l'overview degli ETF (può impiegare qualche secondo al primo avvio)
            etf_overview_cache = justetf_scraping.load_overview()
        except Exception as e:
            print(f"Errore nel caricamento di justetf_scraping: {e}")
            etf_overview_cache = pd.DataFrame()
            
    if not etf_overview_cache.empty and isin_code in etf_overview_cache.index:
        ticker = etf_overview_cache.loc[isin_code, 'ticker']
        return str(ticker.iloc[0]) if isinstance(ticker, pd.Series) else str(ticker)
    return None

# --- CACHE RISOLUZIONE TICKER (in-memory, per sessione server) ---
_ticker_resolve_cache = {}

def _get_default_exchange() -> str:
    """Legge l'exchange di default configurato nel DB (chiave 'default_exchange').
    Fallback: '.MI' per retrocompatibilità."""
    try:
        conn = get_db_connection()
        row = conn.execute("SELECT value FROM configurations WHERE key = 'default_exchange'").fetchone()
        conn.close()
        if row and row['value']:
            return row['value']
    except Exception:
        pass
    return '.MI'

def resolve_ticker_from_isin(isin_code: str, preferred_exchange: str = None) -> str:
    """Risolve un ISIN nel ticker Yahoo Finance più appropriato.

    Pipeline (in ordine di priorità):
    1. ISIN italiano (IT*) → restituisce l'ISIN grezzo (tvdatafeed lo gestisce)
    2. Cache in-memory → evita richieste di rete duplicate nella stessa sessione server
    3. justetf_scraping → ticker base ETF + suffisso exchange (più affidabile per ETF UCITS)
    4. Yahoo Finance Search API → usato per azioni e ETF non trovati da justetf
    5. ISIN grezzo → fallback finale

    Args:
        isin_code: es. 'IE00BK5BQT80'
        preferred_exchange: suffisso Yahoo override, es. '.AS', '.L', '.DE'.
                            Se None, usa il valore configurato nel DB (default '.MI').
    Returns:
        Ticker Yahoo pronto all'uso, es. 'VWCE.MI', 'AAPL', 'IWDA.L'
    """
    isin_code = isin_code.strip().upper()

    # Non è un ISIN (12 caratteri alfanumerici) → è già un ticker, restituiamo invariato
    if not re.match(r'^[A-Z]{2}[A-Z0-9]{10}$', isin_code):
        return isin_code

    # ISIN italiani (BTP, titoli di stato, ecc.) → gestiti da tvdatafeed con ISIN grezzo
    if isin_code.startswith('IT'):
        return isin_code

    suffix = preferred_exchange or _get_default_exchange()
    cache_key = f"{isin_code}|{suffix}"

    # Cache hit
    if cache_key in _ticker_resolve_cache:
        return _ticker_resolve_cache[cache_key]

    result = isin_code  # fallback finale

    # --- Livello 1: justetf_scraping (ottimale per ETF UCITS europei) ---
    ticker_base = get_ticker_from_isin(isin_code)
    if ticker_base:
        result = f"{ticker_base}{suffix}"
    else:
        # --- Livello 2: Yahoo Finance Search (azioni, ETF non EU/non UCITS) ---
        try:
            url = (f'https://query2.finance.yahoo.com/v1/finance/search'
                   f'?q={isin_code}&quotesCount=8&newsCount=0')
            r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=5)
            if r.status_code == 200:
                quotes = r.json().get('quotes', [])
                if quotes:
                    symbols = [q.get('symbol', '') for q in quotes if q.get('symbol')]
                    # Prima cerca un simbolo col suffisso preferito
                    matched = next((s for s in symbols if s.endswith(suffix)), None)
                    result = matched if matched else symbols[0]
        except Exception as e:
            print(f"Yahoo search fallita per {isin_code}: {e}")

    _ticker_resolve_cache[cache_key] = result
    return result

# --- 1. CONFIGURAZIONE DATABASE ---
def get_db_connection():
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row 
    if has_request_context():
        g.setdefault('db_connections', []).append(conn)
    return conn

@app.teardown_request
def close_db_connections(exc=None):
    """Chiude le connessioni rimaste aperte se una route fallisce: terrebbero il DB bloccato in scrittura."""
    for conn in g.pop('db_connections', []):
        conn.close()

def init_db():
    # Assicura che la cartella del DB esista
    os.makedirs(DB_FOLDER, exist_ok=True)
    conn = get_db_connection()

    # Auto-migration from Italian to English schema
    try:
        conn.execute("ALTER TABLE transazioni RENAME TO transactions")
        conn.execute("ALTER TABLE utenti RENAME TO users")
        conn.execute("ALTER TABLE portafogli RENAME TO portfolios")
        conn.execute("ALTER TABLE configurazioni RENAME TO configurations")
        conn.execute("ALTER TABLE storico_prezzi RENAME TO price_history")
        conn.execute("ALTER TABLE wallet_transazioni RENAME TO wallet_transactions")
        conn.execute("ALTER TABLE wallet_conti_config RENAME TO wallet_account_config")
        
        conn.execute("ALTER TABLE transactions RENAME COLUMN dataOperazione TO date")
        conn.execute("ALTER TABLE transactions RENAME COLUMN nomeEtf TO asset_name")
        conn.execute("ALTER TABLE transactions RENAME COLUMN tipoOperazione TO operation_type")
        conn.execute("ALTER TABLE transactions RENAME COLUMN prezzoQuota TO price_per_share")
        conn.execute("ALTER TABLE transactions RENAME COLUMN costoCommissioni TO fees")
        conn.execute("ALTER TABLE transactions RENAME COLUMN numeroQuote TO quantity")
        conn.execute("ALTER TABLE transactions RENAME COLUMN totaleOperazione TO total_value")
        conn.execute("ALTER TABLE transactions RENAME COLUMN tipoAsset TO asset_type")
        conn.execute("ALTER TABLE transactions RENAME COLUMN portafoglio_id TO portfolio_id")
        
        conn.execute("ALTER TABLE portfolios RENAME COLUMN utente_id TO user_id")
        conn.execute("ALTER TABLE portfolios RENAME COLUMN nome TO name")
        
        conn.execute("ALTER TABLE password_resets RENAME COLUMN utente_id TO user_id")
        conn.execute("ALTER TABLE password_resets RENAME COLUMN scadenza TO expires_at")
        
        conn.execute("ALTER TABLE configurations RENAME COLUMN chiave TO key")
        conn.execute("ALTER TABLE configurations RENAME COLUMN valore TO value")
        
        conn.execute("ALTER TABLE price_history RENAME COLUMN data TO date")
        conn.execute("ALTER TABLE price_history RENAME COLUMN prezzo TO price")
        
        conn.execute("ALTER TABLE wallet_transactions RENAME COLUMN portafoglio_id TO portfolio_id")
        conn.execute("ALTER TABLE wallet_transactions RENAME COLUMN data_operazione TO date")
        
        conn.execute("ALTER TABLE wallet_account_config RENAME COLUMN portafoglio_id TO portfolio_id")
        conn.execute("ALTER TABLE wallet_account_config RENAME COLUMN conto TO account")
        conn.execute("ALTER TABLE wallet_account_config RENAME COLUMN saldo_iniziale TO initial_balance")
        conn.execute("ALTER TABLE wallet_account_config RENAME COLUMN escluso TO excluded")
        
        conn.execute("UPDATE transactions SET operation_type = 'Buy' WHERE operation_type = 'Acquisto'")
        conn.execute("UPDATE transactions SET operation_type = 'Sell' WHERE operation_type = 'Vendita'")
        conn.execute("UPDATE transactions SET operation_type = 'Dividend' WHERE operation_type = 'Dividendo'")
        conn.execute("UPDATE transactions SET asset_type = 'Single Stocks' WHERE asset_type = 'Azioni singole'")
        conn.execute("UPDATE transactions SET asset_type = 'Single Bonds' WHERE asset_type = 'Obbligazioni Singole'")
        conn.execute("UPDATE transactions SET asset_type = 'Gold' WHERE asset_type = 'Oro'")
        conn.execute("UPDATE transactions SET asset_type = 'Cash' WHERE asset_type = 'Liquidità'")
    except sqlite3.OperationalError:
        pass

    conn.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            asset_name TEXT NOT NULL,
            operation_type TEXT NOT NULL,
            price_per_share REAL NOT NULL,
            fees REAL NOT NULL,
            quantity REAL NOT NULL,
            total_value REAL NOT NULL,
            asset_type TEXT,
            ticker TEXT,
            portfolio_id INTEGER
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS portfolios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS password_resets (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            expires_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS configurations (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS price_history (
            date TEXT NOT NULL,
            ticker TEXT NOT NULL,
            price REAL NOT NULL,
            PRIMARY KEY (date, ticker)
        )
    ''')
    
    # Migrazione automatica da CSV a DB (se presente)
    csv_path = os.path.join(DB_FOLDER, 'price_history.csv')
    if os.path.exists(csv_path):
        try:
            df_csv = pd.read_csv(csv_path, index_col=0, parse_dates=True)
            records = [(date.strftime('%Y-%m-%d'), str(ticker), float(price)) 
                       for date, row in df_csv.iterrows() if pd.notna(date) 
                       for ticker, price in row.items() if pd.notna(price)]
            if records:
                conn.executemany('INSERT OR IGNORE INTO price_history (date, ticker, price) VALUES (?, ?, ?)', records)
            os.rename(csv_path, csv_path + ".migrated")
        except Exception as e:
            print(f"Errore migrazione CSV storico: {e}")

    # Nuove tabelle per la separazione
    conn.execute('''
        CREATE TABLE IF NOT EXISTS wallets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS bills_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS garages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')

    # Popolamento iniziale copiando da portfolios (mantenendo gli stessi ID)
    migration_done = conn.execute("SELECT value FROM configurations WHERE key = 'migration_portfolio_to_tabs_done'").fetchone()
    if not migration_done:
        conn.execute("INSERT OR IGNORE INTO wallets (id, user_id, name) SELECT id, user_id, name FROM portfolios")
        conn.execute("INSERT OR IGNORE INTO bills_profiles (id, user_id, name) SELECT id, user_id, name FROM portfolios")
        conn.execute("INSERT OR IGNORE INTO garages (id, user_id, name) SELECT id, user_id, name FROM portfolios")
        conn.execute("INSERT OR REPLACE INTO configurations (key, value) VALUES ('migration_portfolio_to_tabs_done', '1')")

    # Modifiche alle tabelle correlate per usare i nuovi ID
    try:
        conn.execute("ALTER TABLE wallet_transactions RENAME COLUMN portfolio_id TO wallet_id")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE wallet_account_config RENAME COLUMN portfolio_id TO wallet_id")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE bills RENAME COLUMN portfolio_id TO bills_id")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE bills_config RENAME COLUMN portfolio_id TO bills_id")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles RENAME COLUMN portfolio_id TO garage_id")
    except sqlite3.OperationalError:
        pass

    conn.execute('''
        CREATE TABLE IF NOT EXISTS wallet_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            wallet_id INTEGER NOT NULL,
            account TEXT,
            category TEXT,
            currency TEXT,
            amount REAL,
            date TEXT,
            note TEXT,
            type TEXT,
            macro_category TEXT,
            FOREIGN KEY (wallet_id) REFERENCES wallets (id)
        )
    ''')
    try:
        conn.execute("ALTER TABLE wallet_transactions ADD COLUMN macro_category TEXT")
    except sqlite3.OperationalError:
        pass
    # Migration: realign stored macro categories after taxonomy changes
    try:
        righe = conn.execute("SELECT id, category, macro_category FROM wallet_transactions WHERE category IS NOT NULL AND category != ''").fetchall()
        for r in righe:
            macro_corretta = get_macro_category(r['category'])
            if (r['macro_category'] or '') != macro_corretta:
                conn.execute("UPDATE wallet_transactions SET macro_category = ? WHERE id = ?", (macro_corretta, r['id']))
    except sqlite3.OperationalError:
        pass
    conn.execute('''
        CREATE TABLE IF NOT EXISTS wallet_account_config (
            wallet_id INTEGER NOT NULL,
            account TEXT NOT NULL,
            initial_balance REAL DEFAULT 0,
            excluded INTEGER DEFAULT 0,
            PRIMARY KEY (wallet_id, account),
            FOREIGN KEY (wallet_id) REFERENCES wallets (id)
        )
    ''')
    try:
        # NULL = scelta automatica (vedi get_cash_accounts in annual_report.py)
        conn.execute("ALTER TABLE wallet_account_config ADD COLUMN in_net_worth INTEGER")
    except sqlite3.OperationalError:
        pass
    conn.execute('''
        CREATE TABLE IF NOT EXISTS wallet_events (
            id          TEXT PRIMARY KEY,
            wallet_id   INTEGER NOT NULL,
            event_date  TEXT NOT NULL,
            title       TEXT NOT NULL,
            notes       TEXT,
            account     TEXT,
            FOREIGN KEY (wallet_id) REFERENCES wallets (id) ON DELETE CASCADE
        )
    ''')
    conn.execute("CREATE INDEX IF NOT EXISTS idx_wallet_events_wallet ON wallet_events(wallet_id)")
    conn.execute('''
        CREATE TABLE IF NOT EXISTS wallet_triggers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            source_field TEXT NOT NULL DEFAULT 'any',
            match_operator TEXT NOT NULL DEFAULT 'contains',
            match_value TEXT NOT NULL,
            target_tab TEXT NOT NULL,
            target_config TEXT NOT NULL DEFAULT '{}',
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS bills (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bills_id INTEGER NOT NULL,
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            water_price REAL DEFAULT 0,
            water_consumption REAL DEFAULT 0,
            electricity_price REAL DEFAULT 0,
            electricity_consumption REAL DEFAULT 0,
            gas_price REAL DEFAULT 0,
            gas_consumption REAL DEFAULT 0,
            waste_price REAL DEFAULT 0,
            solar_production REAL DEFAULT 0,
            grid_feed_in REAL DEFAULT 0,
            FOREIGN KEY (bills_id) REFERENCES bills_profiles (id),
            UNIQUE(bills_id, year, month)
        )
    ''')
    try:
        conn.execute("ALTER TABLE bills ADD COLUMN waste_price REAL DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE bills ADD COLUMN solar_production REAL DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE bills ADD COLUMN grid_feed_in REAL DEFAULT 0")
    except sqlite3.OperationalError:
        pass

    conn.execute('''
        CREATE TABLE IF NOT EXISTS bills_appliances (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bills_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            category TEXT DEFAULT 'other',
            icon TEXT DEFAULT '🔌',
            sum_to_total INTEGER DEFAULT 0,
            FOREIGN KEY (bills_id) REFERENCES bills_profiles (id) ON DELETE CASCADE
        )
    ''')
    try:
        conn.execute("ALTER TABLE bills_appliances ADD COLUMN sum_to_total INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    conn.execute('''
        CREATE TABLE IF NOT EXISTS bills_appliance_consumptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bills_id INTEGER NOT NULL,
            appliance_id INTEGER NOT NULL,
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            consumption REAL DEFAULT 0,
            FOREIGN KEY (bills_id) REFERENCES bills_profiles (id) ON DELETE CASCADE,
            FOREIGN KEY (appliance_id) REFERENCES bills_appliances (id) ON DELETE CASCADE,
            UNIQUE(bills_id, appliance_id, year, month)
        )
    ''')
    conn.execute("CREATE INDEX IF NOT EXISTS idx_bills_appliances_bills_id ON bills_appliances(bills_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_bills_app_cons_lookup ON bills_appliance_consumptions(bills_id, year, month)")
    conn.execute('''
        CREATE TABLE IF NOT EXISTS bills_config (
            bills_id INTEGER PRIMARY KEY,
            water_unit TEXT DEFAULT 'm³',
            electricity_unit TEXT DEFAULT 'kWh',
            gas_unit TEXT DEFAULT 'Smc',
            show_electricity INTEGER DEFAULT 1,
            show_gas INTEGER DEFAULT 1,
            show_water INTEGER DEFAULT 1,
            show_waste INTEGER DEFAULT 1,
            show_conto_energia INTEGER DEFAULT 1,
            show_scambio_posto INTEGER DEFAULT 1,
            show_rid INTEGER DEFAULT 1,
            FOREIGN KEY (bills_id) REFERENCES bills_profiles (id)
        )
    ''')
    for col in ['show_electricity', 'show_gas', 'show_water', 'show_waste', 'show_conto_energia', 'show_scambio_posto', 'show_rid']:
        try:
            conn.execute(f"ALTER TABLE bills_config ADD COLUMN {col} INTEGER DEFAULT 1")
        except sqlite3.OperationalError:
            pass
    try:
        # Parametri del simulatore RID, in JSON
        conn.execute("ALTER TABLE bills_config ADD COLUMN rid_params TEXT")
    except sqlite3.OperationalError:
        pass
    conn.execute('''
        CREATE TABLE IF NOT EXISTS inflation_index (
            month TEXT PRIMARY KEY,
            value REAL NOT NULL
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS bills_solar_incentives (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bills_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            description TEXT NOT NULL,
            amount REAL NOT NULL DEFAULT 0,
            payment_date TEXT NOT NULL,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (bills_id) REFERENCES bills_profiles (id) ON DELETE CASCADE
        )
    ''')
    conn.execute("CREATE INDEX IF NOT EXISTS idx_bills_solar_inc_lookup ON bills_solar_incentives(bills_id, payment_date)")

    # Vehicles table
    conn.execute('''
        CREATE TABLE IF NOT EXISTS vehicles (
            id TEXT PRIMARY KEY,
            brand TEXT NOT NULL,
            model TEXT NOT NULL,
            type TEXT NOT NULL,
            fuel TEXT,
            plate TEXT,
            year INTEGER,
            odometer REAL,
            tankSize REAL,
            garage_id INTEGER NOT NULL,
            archived INTEGER DEFAULT 0,
            batteryCapacity REAL,
            batteryCapacityUnit TEXT DEFAULT 'Wh',
            batteryVoltage REAL,
            batteryAmpHours REAL,
            vin TEXT,
            engineCapacity INTEGER,
            powerKw REAL,
            horsePower INTEGER,
            fiscalHp INTEGER,
            euroClass TEXT,
            recall_status TEXT,
            recall_details TEXT,
            last_recall_check TEXT,
            FOREIGN KEY (garage_id) REFERENCES garages (id) ON DELETE CASCADE
        )
    ''')

    # Loan groups table
    conn.execute('''
        CREATE TABLE IF NOT EXISTS loan_groups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            user_id INTEGER NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        )
    ''')

    # Loans table
    conn.execute('''
        CREATE TABLE IF NOT EXISTS loans (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            principal REAL NOT NULL,
            interest_rate REAL NOT NULL,
            term_months INTEGER NOT NULL,
            start_date TEXT NOT NULL,
            monthly_payment REAL,
            user_id INTEGER NOT NULL,
            loan_group_id INTEGER,
            rate_type TEXT DEFAULT 'fixed',
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
            FOREIGN KEY (loan_group_id) REFERENCES loan_groups (id) ON DELETE SET NULL
        )
    ''')
    try:
        conn.execute("ALTER TABLE loans ADD COLUMN rate_type TEXT DEFAULT 'fixed'")
    except sqlite3.OperationalError:
        pass
    for col, coldef in (('additional_charges', 'REAL DEFAULT 0.0'), ('payment_day', "TEXT DEFAULT 'last'")):
        try:
            conn.execute(f"ALTER TABLE loans ADD COLUMN {col} {coldef}")
        except sqlite3.OperationalError:
            pass

    # Loan payments table
    conn.execute('''
        CREATE TABLE IF NOT EXISTS loan_payments (
            id TEXT PRIMARY KEY,
            loan_id TEXT NOT NULL,
            date TEXT NOT NULL,
            amount REAL NOT NULL,
            type TEXT NOT NULL,
            notes TEXT,
            FOREIGN KEY (loan_id) REFERENCES loans (id) ON DELETE CASCADE
        )
    ''')

    # Vehicle activities table
    conn.execute('''
        CREATE TABLE IF NOT EXISTS vehicle_activities (
            id TEXT PRIMARY KEY,
            vehicleId TEXT NOT NULL,
            type TEXT NOT NULL,
            date TEXT NOT NULL,
            odometer REAL,
            notes TEXT,
            
            fuelType TEXT,
            priceUnit REAL,
            totalCost REAL,
            liters REAL,
            isFull INTEGER,
            
            fuel2 TEXT,
            priceUnit2 REAL,
            totalCost2 REAL,
            liters2 REAL,
            isFull2 INTEGER,
            
            fuel3 TEXT,
            priceUnit3 REAL,
            totalCost3 REAL,
            liters3 REAL,
            isFull3 INTEGER,
            
            consumption TEXT,
            distance REAL,
            gasStation TEXT,
            driver TEXT,
            reason TEXT,
            paymentMethod TEXT,
            
            category TEXT,
            cost REAL,
            location TEXT,
            
            description TEXT,
            provider TEXT,
            
            amount REAL,
            
            startLocation TEXT,
            endLocation TEXT,
            purpose TEXT,
            
            triggerType TEXT,
            targetDate TEXT,
            targetOdometer REAL,
            missedPrevious INTEGER DEFAULT 0,
            isRecurring INTEGER DEFAULT 0,
            recurrenceKm REAL,
            recurrenceVal INTEGER,
            recurrenceUnit TEXT,
            
            batteryStart INTEGER,
            batteryEnd INTEGER,
            batteryCapacity REAL,
            batteryCapacityUnit TEXT,
            nextTargetDate TEXT,
            
            FOREIGN KEY (vehicleId) REFERENCES vehicles(id) ON DELETE CASCADE
        )
    ''')
 
    # Ensure vehicle_activities has missedPrevious and recurring columns for existing databases
    try:
        conn.execute("ALTER TABLE vehicle_activities ADD COLUMN missedPrevious INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicle_activities ADD COLUMN isRecurring INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicle_activities ADD COLUMN recurrenceKm REAL")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicle_activities ADD COLUMN recurrenceVal INTEGER")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicle_activities ADD COLUMN recurrenceUnit TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicle_activities ADD COLUMN batteryStart INTEGER")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicle_activities ADD COLUMN batteryEnd INTEGER")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicle_activities ADD COLUMN batteryCapacity REAL")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicle_activities ADD COLUMN batteryCapacityUnit TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicle_activities ADD COLUMN nextTargetDate TEXT")
    except sqlite3.OperationalError:
        pass

    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN archived INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN batteryCapacity REAL")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN batteryCapacityUnit TEXT DEFAULT 'Wh'")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN batteryVoltage REAL")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN batteryAmpHours REAL")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN vin TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN engineCapacity INTEGER")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN powerKw REAL")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN horsePower INTEGER")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN fiscalHp INTEGER")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN euroClass TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN recall_status TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN recall_details TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE vehicles ADD COLUMN last_recall_check TEXT")
    except sqlite3.OperationalError:
        pass

    try:
        conn.execute("ALTER TABLE loans ADD COLUMN loan_group_id INTEGER")
    except sqlite3.OperationalError:
        pass

    try:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_vehicles_garage_id ON vehicles(garage_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_vehicle_activities_vehicleId ON vehicle_activities(vehicleId)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_loans_user_id ON loans(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_loan_payments_loan_id ON loan_payments(loan_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_loans_loan_group_id ON loans(loan_group_id)")
    except sqlite3.OperationalError:
        pass

    # ── SALARIES ──────────────────────────────────────────────────────────
    conn.execute('''
        CREATE TABLE IF NOT EXISTS salary_groups (
            id   INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT    NOT NULL,
            user_id INTEGER NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS salaries (
            id                       TEXT    PRIMARY KEY,
            salary_group_id          INTEGER NOT NULL,
            person_name              TEXT    NOT NULL,
            month                    TEXT    NOT NULL,
            gross                    REAL    NOT NULL DEFAULT 0,
            net                      REAL    NOT NULL DEFAULT 0,
            notes                    TEXT,
            rimborso_spese           REAL    NOT NULL DEFAULT 0,
            conguaglio_fiscale       REAL    NOT NULL DEFAULT 0,
            premio_produzione_lordo  REAL    NOT NULL DEFAULT 0,
            premio_produzione_netto  REAL    NOT NULL DEFAULT 0,
            tfr_liquidato            REAL    NOT NULL DEFAULT 0,
            tredicesima              INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (salary_group_id) REFERENCES salary_groups (id) ON DELETE CASCADE
        )
    ''')

    # Migration: add new salary columns if they don't exist (for existing databases)
    for col, coldef in [
        ('rimborso_spese',          'REAL NOT NULL DEFAULT 0'),
        ('conguaglio_fiscale',      'REAL NOT NULL DEFAULT 0'),
        ('premio_produzione_lordo', 'REAL NOT NULL DEFAULT 0'),
        ('premio_produzione_netto', 'REAL NOT NULL DEFAULT 0'),
        ('tfr_liquidato',           'REAL NOT NULL DEFAULT 0'),
        ('tredicesima',             'INTEGER NOT NULL DEFAULT 0'),
    ]:
        try:
            conn.execute(f'ALTER TABLE salaries ADD COLUMN {col} {coldef}')
        except Exception:
            pass

    conn.execute('''
        CREATE TABLE IF NOT EXISTS salary_items (
            id         TEXT PRIMARY KEY,
            salary_id  TEXT NOT NULL,
            label      TEXT NOT NULL,
            amount     REAL NOT NULL DEFAULT 0,
            item_type  TEXT NOT NULL DEFAULT 'deduction',
            FOREIGN KEY (salary_id) REFERENCES salaries (id) ON DELETE CASCADE
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS salary_events (
            id              TEXT PRIMARY KEY,
            salary_group_id INTEGER NOT NULL,
            person_name     TEXT NOT NULL,
            event_date      TEXT NOT NULL,
            title           TEXT NOT NULL,
            notes           TEXT,
            FOREIGN KEY (salary_group_id) REFERENCES salary_groups (id) ON DELETE CASCADE
        )
    ''')
    conn.execute("CREATE INDEX IF NOT EXISTS idx_salary_events_group ON salary_events(salary_group_id)")

    # ── PARTITA IVA ───────────────────────────────────────────────────────
    conn.execute('''
        CREATE TABLE IF NOT EXISTS piva_groups (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            name    TEXT    NOT NULL,
            user_id INTEGER NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS piva_activities (
            id              TEXT PRIMARY KEY,
            piva_group_id   INTEGER NOT NULL,
            name            TEXT NOT NULL,
            holder          TEXT,
            regime          TEXT NOT NULL DEFAULT 'forfettario',
            ateco_code      TEXT,
            opened_on       TEXT,
            active          INTEGER NOT NULL DEFAULT 1,
            notes           TEXT,
            FOREIGN KEY (piva_group_id) REFERENCES piva_groups (id) ON DELETE CASCADE
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS piva_params (
            id          TEXT PRIMARY KEY,
            activity_id TEXT NOT NULL,
            year        INTEGER NOT NULL,
            params_json TEXT NOT NULL DEFAULT '{}',
            UNIQUE (activity_id, year),
            FOREIGN KEY (activity_id) REFERENCES piva_activities (id) ON DELETE CASCADE
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS piva_invoices (
            id              TEXT PRIMARY KEY,
            activity_id     TEXT NOT NULL,
            numero          TEXT,
            data_emissione  TEXT,
            cliente         TEXT,
            imponibile      REAL NOT NULL DEFAULT 0,
            rivalsa         REAL NOT NULL DEFAULT 0,
            bollo           REAL NOT NULL DEFAULT 0,
            iva             REAL NOT NULL DEFAULT 0,
            totale          REAL NOT NULL DEFAULT 0,
            data_incasso    TEXT,
            stato           TEXT NOT NULL DEFAULT 'emessa',
            categoria       TEXT,
            notes           TEXT,
            FOREIGN KEY (activity_id) REFERENCES piva_activities (id) ON DELETE CASCADE
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS piva_expenses (
            id             TEXT PRIMARY KEY,
            activity_id    TEXT NOT NULL,
            data           TEXT,
            importo        REAL NOT NULL DEFAULT 0,
            fornitore      TEXT,
            categoria      TEXT,
            deducibile_pct REAL NOT NULL DEFAULT 0,
            ricorrente     TEXT,
            notes          TEXT,
            FOREIGN KEY (activity_id) REFERENCES piva_activities (id) ON DELETE CASCADE
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS piva_payments (
            id          TEXT PRIMARY KEY,
            activity_id TEXT NOT NULL,
            data        TEXT,
            importo     REAL NOT NULL DEFAULT 0,
            tipo        TEXT NOT NULL DEFAULT 'altro',
            periodo     TEXT,
            stato       TEXT NOT NULL DEFAULT 'da_pagare',
            notes       TEXT,
            FOREIGN KEY (activity_id) REFERENCES piva_activities (id) ON DELETE CASCADE
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS piva_accruals (
            id          TEXT PRIMARY KEY,
            activity_id TEXT NOT NULL,
            data        TEXT,
            importo     REAL NOT NULL DEFAULT 0,
            destination TEXT,
            notes       TEXT,
            FOREIGN KEY (activity_id) REFERENCES piva_activities (id) ON DELETE CASCADE
        )
    ''')

    # ``generated`` distingue le scadenze derivate dai parametri da quelle inserite a mano,
    # così la rigenerazione non tocca le righe manuali.
    conn.execute('''
        CREATE TABLE IF NOT EXISTS piva_deadlines (
            id          TEXT PRIMARY KEY,
            activity_id TEXT NOT NULL,
            data        TEXT,
            descrizione TEXT,
            importo     REAL NOT NULL DEFAULT 0,
            stato       TEXT NOT NULL DEFAULT 'da_pagare',
            reminder    TEXT,
            generated   INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (activity_id) REFERENCES piva_activities (id) ON DELETE CASCADE
        )
    ''')

    try:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_piva_activities_group ON piva_activities(piva_group_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_piva_params_activity ON piva_params(activity_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_piva_invoices_activity ON piva_invoices(activity_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_piva_expenses_activity ON piva_expenses(activity_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_piva_payments_activity ON piva_payments(activity_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_piva_accruals_activity ON piva_accruals(activity_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_piva_deadlines_activity ON piva_deadlines(activity_id)")
    except sqlite3.OperationalError:
        pass

    # ── PENSION FUNDS ─────────────────────────────────────────────────────
    conn.execute('''
        CREATE TABLE IF NOT EXISTS pension_fund_groups (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            name    TEXT    NOT NULL,
            user_id INTEGER NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS pension_funds (
            id                   TEXT PRIMARY KEY,
            pension_fund_group_id INTEGER NOT NULL,
            name                 TEXT NOT NULL,
            provider             TEXT,
            fund_type            TEXT NOT NULL DEFAULT 'category',
            notes                TEXT,
            FOREIGN KEY (pension_fund_group_id) REFERENCES pension_fund_groups (id) ON DELETE CASCADE
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS pension_contributions (
            id               TEXT    PRIMARY KEY,
            fund_id          TEXT    NOT NULL,
            month            TEXT    NOT NULL,
            tfr              REAL    NOT NULL DEFAULT 0,
            worker_contrib   REAL    NOT NULL DEFAULT 0,
            employer_contrib REAL    NOT NULL DEFAULT 0,
            total_value      REAL    NOT NULL DEFAULT 0,
            notes            TEXT,
            numero_quote     REAL    NOT NULL DEFAULT 0,
            valore_quota     REAL    NOT NULL DEFAULT 0,
            spese            REAL    NOT NULL DEFAULT 0,
            FOREIGN KEY (fund_id) REFERENCES pension_funds (id) ON DELETE CASCADE
        )
    ''')

    # Creation of pension fund compartments and prices tables
    conn.execute('''
        CREATE TABLE IF NOT EXISTS pension_fund_compartments (
            id             TEXT    PRIMARY KEY,
            fund_id        TEXT    NOT NULL,
            name           TEXT    NOT NULL,
            investing_link TEXT,
            start_date     TEXT,
            FOREIGN KEY (fund_id) REFERENCES pension_funds (id) ON DELETE CASCADE
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS pension_fund_prices (
            compartment_id TEXT    NOT NULL,
            date           TEXT    NOT NULL,
            price          REAL    NOT NULL,
            PRIMARY KEY (compartment_id, date),
            FOREIGN KEY (compartment_id) REFERENCES pension_fund_compartments (id) ON DELETE CASCADE
        )
    ''')

    # Migration: add new columns if they don't exist
    for col, coldef in [
        ('numero_quote', 'REAL NOT NULL DEFAULT 0'),
        ('valore_quota', 'REAL NOT NULL DEFAULT 0'),
        ('spese',        'REAL NOT NULL DEFAULT 0'),
    ]:
        try:
            conn.execute(f'ALTER TABLE pension_contributions ADD COLUMN {col} {coldef}')
        except Exception:
            pass

    # Migration: ensure every pension fund has at least a default compartment
    try:
        funds = conn.execute("SELECT id, name FROM pension_funds").fetchall()
        for f in funds:
            comp_count = conn.execute("SELECT COUNT(*) FROM pension_fund_compartments WHERE fund_id=?", (f['id'],)).fetchone()[0]
            if comp_count == 0:
                import time
                cid = f"pfc-{int(time.time()*1000)}"
                conn.execute("INSERT INTO pension_fund_compartments (id, fund_id, name, investing_link, start_date) VALUES (?, ?, ?, NULL, NULL)",
                             (cid, f['id'], f['name']))
    except Exception as e:
        print("Error migrating pension fund compartments:", e)


    try:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_salaries_group ON salaries(salary_group_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_salary_items_salary ON salary_items(salary_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_pension_funds_group ON pension_funds(pension_fund_group_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_pension_contributions_fund ON pension_contributions(fund_id)")
    except sqlite3.OperationalError:
        pass

    conn.commit()
    conn.close()

init_db()

# --- TASK SCHEDULATI (REPORT SETTIMANALE) ---
def generate_snapshot_for_portfolio(portfolio_id):
    conn = get_db_connection()
    transactions = conn.execute('SELECT * FROM transactions WHERE portfolio_id = ? ORDER BY date ASC', (portfolio_id,)).fetchall()
    conn.close()
    if not transactions:
        return None

    transactions_dict = [dict(row) for row in transactions]
    portfolio = {}
    total_dividends = 0.0
    isin_to_ticker = {}

    for t in transactions_dict:
        isin = t['asset_name'].strip().upper()
        ticker = t['ticker'].strip().upper() if t.get('ticker') else isin
        isin_to_ticker[isin] = ticker

        if isin not in portfolio:
            portfolio[isin] = {'shares': 0.0, 'cost': 0.0}

        if t['operation_type'] in ['Acquisto', 'Buy']:
            portfolio[isin]['shares'] += t['quantity']
            portfolio[isin]['cost'] += t['total_value']
        elif t['operation_type'] in ['Vendita', 'Sell']:
            if portfolio[isin]['shares'] > 0:
                pmc = portfolio[isin]['cost'] / portfolio[isin]['shares']
                portfolio[isin]['shares'] -= t['quantity']
                portfolio[isin]['cost'] = portfolio[isin]['shares'] * pmc
        elif t['operation_type'] in ['Dividendo', 'Dividend']:
            total_dividends += t['total_value']

    invested_capital = 0.0
    current_value = 0.0
    allocation = []

    for isin, pos in portfolio.items():
        if pos['shares'] <= 0: continue
        invested_capital += pos['cost']
        fetch_ticker = isin_to_ticker[isin]
        
        prezzo_reale = None
        if re.match(r'^[A-Z]{2}[A-Z0-9]{10}$', fetch_ticker):
             data_btp = get_tv_hist_cached(fetch_ticker)
             if data_btp is not None and not data_btp.empty and 'close' in data_btp.columns:
                 prezzo_reale = float(data_btp['close'].iloc[-1])
             else:
                 p_bi, _ = get_borsa_italiana_bond_price(fetch_ticker)
                 if p_bi is not None:
                     prezzo_reale = float(p_bi)
        else:
             try:
                 url_yahoo = f"https://query1.finance.yahoo.com/v8/finance/chart/{fetch_ticker}"
                 risposta = requests.get(url_yahoo, headers={'User-Agent': 'Mozilla/5.0'})
                 if risposta.status_code == 200:
                     prezzo_reale = risposta.json()['chart']['result'][0]['meta']['regularMarketPrice']
             except Exception:
                 pass

        if prezzo_reale is None:
            conn_fallback = get_db_connection()
            row = conn_fallback.execute(
                'SELECT price FROM price_history WHERE ticker = ? ORDER BY date DESC LIMIT 1',
                (fetch_ticker,)
            ).fetchone()
            conn_fallback.close()
            if row and row['price'] is not None:
                prezzo_reale = float(row['price'])
        
        position_value = prezzo_reale * pos['shares'] if prezzo_reale is not None else pos['cost']
        current_value += position_value
        allocation.append(f"{fetch_ticker}: &euro;{position_value:,.2f}")

    capital_gain = current_value - invested_capital
    total_gain = capital_gain + total_dividends
    return_pct = (capital_gain / invested_capital * 100) if invested_capital > 0 else 0.0

    return {
        'invested': f"&euro;{invested_capital:,.2f}",
        'value': f"&euro;{current_value:,.2f}",
        'return_pct': f"{return_pct:.2f}",
        'gain': f"&euro;{total_gain:,.2f}",
        'allocation': "<br>".join(allocation)
    }

def get_portfolio_snapshot_at_date(portfolio_id, target_date=None):
    conn = get_db_connection()
    if target_date:
        transactions = conn.execute(
            'SELECT * FROM transactions WHERE portfolio_id = ? AND date <= ? ORDER BY date ASC',
            (portfolio_id, target_date)
        ).fetchall()
    else:
        transactions = conn.execute(
            'SELECT * FROM transactions WHERE portfolio_id = ? ORDER BY date ASC',
            (portfolio_id,)
        ).fetchall()
    
    if not transactions:
        conn.close()
        return None

    transactions_dict = [dict(row) for row in transactions]
    portfolio = {}
    total_dividends = 0.0
    isin_to_ticker = {}

    for t in transactions_dict:
        isin = t['asset_name'].strip().upper()
        ticker = t['ticker'].strip().upper() if t.get('ticker') else isin
        isin_to_ticker[isin] = ticker

        if isin not in portfolio:
            portfolio[isin] = {'shares': 0.0, 'cost': 0.0}

        if t['operation_type'] in ['Acquisto', 'Buy']:
            portfolio[isin]['shares'] += t['quantity']
            portfolio[isin]['cost'] += t['total_value']
        elif t['operation_type'] in ['Vendita', 'Sell']:
            if portfolio[isin]['shares'] > 0:
                pmc = portfolio[isin]['cost'] / portfolio[isin]['shares']
                portfolio[isin]['shares'] -= t['quantity']
                portfolio[isin]['cost'] = portfolio[isin]['shares'] * pmc
        elif t['operation_type'] in ['Dividendo', 'Dividend']:
            total_dividends += t['total_value']

    invested_capital = 0.0
    current_value = 0.0
    allocation = {}

    for isin, pos in portfolio.items():
        if pos['shares'] <= 0: continue
        invested_capital += pos['cost']
        fetch_ticker = isin_to_ticker[isin]
        
        prezzo_reale = None
        if target_date:
            row = conn.execute(
                'SELECT price FROM price_history WHERE ticker = ? AND date <= ? ORDER BY date DESC LIMIT 1',
                (fetch_ticker, target_date)
            ).fetchone()
            if row:
                prezzo_reale = row['price']
        else:
            if re.match(r'^[A-Z]{2}[A-Z0-9]{10}$', fetch_ticker):
                 data_btp = get_tv_hist_cached(fetch_ticker)
                 if data_btp is not None and not data_btp.empty and 'close' in data_btp.columns:
                     prezzo_reale = float(data_btp['close'].iloc[-1])
                 else:
                     p_bi, _ = get_borsa_italiana_bond_price(fetch_ticker)
                     if p_bi is not None:
                         prezzo_reale = float(p_bi)
            else:
                 try:
                     url_yahoo = f"https://query1.finance.yahoo.com/v8/finance/chart/{fetch_ticker}"
                     risposta = requests.get(url_yahoo, headers={'User-Agent': 'Mozilla/5.0'})
                     if risposta.status_code == 200:
                         prezzo_reale = risposta.json()['chart']['result'][0]['meta']['regularMarketPrice']
                 except Exception:
                     pass
        
        if prezzo_reale is None:
            row = conn.execute(
                'SELECT price FROM price_history WHERE ticker = ? ORDER BY date DESC LIMIT 1',
                (fetch_ticker,)
            ).fetchone()
            if row and row['price'] is not None:
                prezzo_reale = float(row['price'])

        if prezzo_reale is None:
            prezzo_reale = pos['cost'] / pos['shares'] if pos['shares'] > 0 else 0.0
            
        position_value = prezzo_reale * pos['shares']
        current_value += position_value
        allocation[fetch_ticker] = position_value

    conn.close()

    capital_gain = current_value - invested_capital
    total_gain = capital_gain + total_dividends
    return_pct = (capital_gain / invested_capital * 100) if invested_capital > 0 else 0.0

    return {
        'invested': invested_capital,
        'value': current_value,
        'return_pct': return_pct,
        'gain': total_gain,
        'allocation': allocation
    }

def markdown_to_html(md_text):
    import re
    html = md_text
    
    # Headers
    html = re.sub(r'### (.*?)(?:\n|$)', r'<h4>\1</h4>', html)
    html = re.sub(r'## (.*?)(?:\n|$)', r'<h3>\1</h3>', html)
    html = re.sub(r'# (.*?)(?:\n|$)', r'<h2>\1</h2>', html)
    
    # Bold / Strong
    html = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', html)
    
    # Italic
    html = re.sub(r'\*(.*?)\*', r'<em>\1</em>', html)
    
    # Unordered Lists
    lines = html.split('\n')
    in_list = False
    for i, line in enumerate(lines):
        striped = line.strip()
        if striped.startswith('- ') or striped.startswith('* '):
            content = striped[2:]
            if not in_list:
                lines[i] = '<ul><li>' + content + '</li>'
                in_list = True
            else:
                lines[i] = '<li>' + content + '</li>'
        else:
            if in_list:
                lines[i-1] = lines[i-1] + '</ul>'
                in_list = False
    if in_list:
        lines[-1] = lines[-1] + '</ul>'
        
    html = '\n'.join(lines)
    html = html.replace('\n', '<br>')
    return html

# Importo con due decimali e migliaia opzionali (350,00 - 1.234,56 - 1,234.56); esclude le date 15.03.2025
MONEY_PATTERN = r'(?<![\d.,])(?:\d{1,3}(?:[.,]\d{3})+|\d+)[.,]\d{2}(?![.,]?\d)'

def strip_markdown_fences(text):
    """Rimuove i blocchi di codice markdown (es. ```json ... ``` o ```markdown ... ```)."""
    if not text:
        return ""
    t = text.strip()
    if t.startswith("```"):
        lines = t.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        t = "\n".join(lines).strip()
    return t

def execute_ai_completion(prompt, user_id=None, system_instruction=None, json_mode=False, max_tokens=None, history=None):
    """
    Esegue una richiesta AI verso il provider attivo per l'utente (o globale).
    Supporta Google Gemini e OpenRouter.
    Restituisce un dizionario:
    {
        'success': bool,
        'text': str,
        'provider': str ('gemini' | 'openrouter' | None),
        'model': str | None,
        'error': str | None
    }
    """
    provider = get_active_ai_provider(user_id)
    if not provider:
        return {
            "success": False,
            "text": "",
            "provider": None,
            "model": None,
            "error": "Nessun provider AI disponibile. Configura GEMINI_API_KEY o OPENROUTER_API_KEY nel file .env."
        }

    # 1. OPENROUTER
    if provider == 'openrouter':
        api_key = (app.config.get('OPENROUTER_API_KEY') or os.environ.get('OPENROUTER_API_KEY') or '').strip()
        if not api_key:
            return {
                "success": False,
                "text": "",
                "provider": "openrouter",
                "model": None,
                "error": "Chiave API OpenRouter non configurata."
            }
        model = app.config.get('OPENROUTER_MODEL', 'google/gemini-2.5-flash')
        base_url = app.config.get('OPENROUTER_BASE_URL', 'https://openrouter.ai/api/v1').rstrip('/')

        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})

        if history:
            for m in history:
                if isinstance(m, dict) and 'role' in m and 'content' in m:
                    r = m['role'] if m['role'] in ('user', 'assistant', 'system') else 'user'
                    messages.append({"role": r, "content": str(m['content'])})

        messages.append({"role": "user", "content": prompt})

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:5001",
            "X-Title": "CoTrack"
        }
        payload = {
            "model": model,
            "messages": messages,
            "temperature": 0.2
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if max_tokens:
            payload["max_tokens"] = max_tokens

        try:
            res = requests.post(f"{base_url}/chat/completions", headers=headers, json=payload, timeout=60)
            if res.status_code != 200:
                err_body = res.text[:500]
                return {
                    "success": False,
                    "text": "",
                    "provider": "openrouter",
                    "model": model,
                    "error": f"OpenRouter HTTP {res.status_code}: {err_body}"
                }
            data = res.json()
            reply_text = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            return {
                "success": True,
                "text": reply_text,
                "provider": "openrouter",
                "model": model,
                "error": None
            }
        except Exception as e:
            return {
                "success": False,
                "text": "",
                "provider": "openrouter",
                "model": model,
                "error": f"Errore chiamata OpenRouter: {str(e)}"
            }

    # 2. GOOGLE GEMINI
    if provider == 'gemini':
        if genai is None:
            return {
                "success": False,
                "text": "",
                "provider": "gemini",
                "model": None,
                "error": "Google Generative AI SDK non installato."
            }
        api_key = (app.config.get('GEMINI_API_KEY') or os.environ.get('GEMINI_API_KEY') or '').strip()
        if not api_key:
            return {
                "success": False,
                "text": "",
                "provider": "gemini",
                "model": None,
                "error": "GEMINI_API_KEY non configurata."
            }

        client = genai.Client(api_key=api_key, http_options={'timeout': 60000})
        primary_model = app.config.get('GEMINI_MODEL_PRIMARY', 'gemini-4-hydrogen')
        fallback_model = app.config.get('GEMINI_MODEL_FALLBACK', 'gemini-3.5-flash-lite')

        prompt_parts = []
        if system_instruction:
            prompt_parts.append(f"Istruzioni di sistema:\n{system_instruction}\n")
        if history:
            prompt_parts.append("Cronologia conversazione:")
            for m in history:
                role_label = "Utente" if m.get('role') == 'user' else "Assistente"
                prompt_parts.append(f"{role_label}: {m.get('content', '')}")
            prompt_parts.append("\nRichiesta corrente:")
        prompt_parts.append(prompt)
        full_prompt = "\n".join(prompt_parts)

        used_model = primary_model
        try:
            response = client.models.generate_content(
                model=primary_model,
                contents=full_prompt
            )
        except Exception as primary_e:
            print(f"Errore modello primario Gemini ({primary_model}): {primary_e}. Tentativo fallback con {fallback_model}...")
            try:
                used_model = fallback_model
                response = client.models.generate_content(
                    model=fallback_model,
                    contents=full_prompt
                )
            except Exception as fb_e:
                return {
                    "success": False,
                    "text": "",
                    "provider": "gemini",
                    "model": used_model,
                    "error": f"Errore Gemini: {str(fb_e)}"
                }

        reply_text = getattr(response, 'text', '') or ''
        return {
            "success": True,
            "text": reply_text,
            "provider": "gemini",
            "model": used_model,
            "error": None
        }

    return {
        "success": False,
        "text": "",
        "provider": provider,
        "model": None,
        "error": f"Provider AI non riconosciuto: {provider}"
    }

# Tabelle interrogabili dall'AI -> (colonna, tabella padre) che ne determina il proprietario.
# I padri precedono i figli; None = dati di mercato comuni a tutti gli utenti.
# Una tabella senza proprietario ricostruibile (es. saldi_conto) non va esposta.
AI_SQL_SCOPES = {
    'portfolios': ('user_id', 'users'),
    'transactions': ('portfolio_id', 'portfolios'),
    'price_history': None,
    'wallets': ('user_id', 'users'),
    'wallet_transactions': ('wallet_id', 'wallets'),
    'wallet_account_config': ('wallet_id', 'wallets'),
    'wallet_events': ('wallet_id', 'wallets'),
    'wallet_triggers': ('user_id', 'users'),
    'bills_profiles': ('user_id', 'users'),
    'bills': ('bills_id', 'bills_profiles'),
    'bills_appliances': ('bills_id', 'bills_profiles'),
    'bills_appliance_consumptions': ('bills_id', 'bills_profiles'),
    'bills_solar_incentives': ('bills_id', 'bills_profiles'),
    'garages': ('user_id', 'users'),
    'vehicles': ('garage_id', 'garages'),
    'vehicle_activities': ('vehicleId', 'vehicles'),
    'drivvo_vehicles': ('portfolio_id', 'portfolios'),
    'drivvo_activities': ('vehicleId', 'drivvo_vehicles'),
    'loan_groups': ('user_id', 'users'),
    'loans': ('user_id', 'users'),
    'loan_payments': ('loan_id', 'loans'),
    'salary_groups': ('user_id', 'users'),
    'salaries': ('salary_group_id', 'salary_groups'),
    'salary_events': ('salary_group_id', 'salary_groups'),
    'pension_fund_groups': ('user_id', 'users'),
    'pension_funds': ('pension_fund_group_id', 'pension_fund_groups'),
    'pension_contributions': ('fund_id', 'pension_funds'),
    'pension_fund_compartments': ('fund_id', 'pension_funds'),
    'pension_fund_prices': ('compartment_id', 'pension_fund_compartments'),
    'piva_groups': ('user_id', 'users'),
    'piva_activities': ('piva_group_id', 'piva_groups'),
    'piva_accruals': ('activity_id', 'piva_activities'),
    'piva_deadlines': ('activity_id', 'piva_activities'),
    'piva_expenses': ('activity_id', 'piva_activities'),
    'piva_invoices': ('activity_id', 'piva_activities'),
    'piva_params': ('activity_id', 'piva_activities'),
    'piva_payments': ('activity_id', 'piva_activities'),
}
AI_SQL_TABLES = set(AI_SQL_SCOPES)

# --- PROPRIETA' DELLE RISORSE ---
OWNER_SCOPES = {**AI_SQL_SCOPES, 'salary_items': ('salary_id', 'salaries')}

# Nome del parametro (URL, query string o riferimenti annidati nel JSON) -> tabella della risorsa
OWNED_PARAMS = {
    'portfolio_id': 'portfolios', 'wallet_id': 'wallets', 'transaction_id': 'wallet_transactions',
    'trigger_id': 'wallet_triggers', 'bills_id': 'bills_profiles', 'bill_id': 'bills',
    'appliance_id': 'bills_appliances', 'incentive_id': 'bills_solar_incentives', 'garage_id': 'garages',
    'vehicle_id': 'vehicles', 'entry_id': 'vehicle_activities', 'loan_group_id': 'loan_groups',
    'loan_id': 'loans', 'payment_id': 'loan_payments', 'salary_group_id': 'salary_groups',
    'salary_id': 'salaries', 'item_id': 'salary_items', 'fund_id': 'pension_funds',
    'contrib_id': 'pension_contributions', 'comp_id': 'pension_fund_compartments', 'activity_id': 'piva_activities',
}


def get_resource_owner(conn, table, row_id):
    """Risale la catena dei padri fino all'utente proprietario. None se la risorsa non esiste."""
    while table != 'users':
        column, parent = OWNER_SCOPES[table]
        row = conn.execute(f"SELECT {column} FROM {table} WHERE id = ?", (row_id,)).fetchone()
        if not row:
            return None
        table, row_id = parent, row[0]
    return row_id


def _json_resource_refs(body):
    """Riferimenti nel corpo JSON che la singola route non verifica."""
    if not isinstance(body, dict):
        return []
    # Un record puo' essere spostato sotto un altro padre
    refs = [('vehicles', body.get('vehicleId')), ('loan_groups', body.get('loan_group_id'))]
    config = body.get('target_config')
    if isinstance(config, str):
        try:
            config = json.loads(config)
        except ValueError:
            config = None
    nested = [config]
    for key in ('appliances', 'consumptions'):
        if isinstance(body.get(key), list):
            nested += body[key]
    for item in nested:
        if isinstance(item, dict):
            refs += [(OWNED_PARAMS[k], v) for k, v in item.items() if k in OWNED_PARAMS]
    return refs


@app.before_request
def enforce_resource_ownership():
    """Blocca l'accesso alle risorse di altri utenti, qualunque sia la route."""
    if 'user_id' not in session:
        return None
    params = [*request.args.items(multi=True), *(request.view_args or {}).items()]
    refs = [(OWNED_PARAMS[k], v) for k, v in params if k in OWNED_PARAMS]
    if request.is_json:
        refs += _json_resource_refs(request.get_json(silent=True))
    refs = [(table, row_id) for table, row_id in refs if row_id not in (None, '')]
    if not refs:
        return None

    conn = get_db_connection()
    try:
        for table, row_id in refs:
            owner = get_resource_owner(conn, table, row_id)
            # In lettura un id inesistente resta gestito dalla route (di solito un elenco vuoto)
            if owner != session['user_id'] and not (owner is None and request.method == 'GET'):
                return jsonify({"errore": _("Record not found or unauthorized")}), 404
    finally:
        conn.close()
    return None

AI_SQL_MAX_ROWS = 200
AI_SQL_MAX_ITERATIONS = 4

# Tabelle P.IVA: l'AI deve aggregare sulle righe di piva_params e non su valori
# fiscali fissi, altrimenti ogni confronto va riallineato a mano all'anno giusto.
PIVA_SQL_NOTE = """
TABELLE PARTITA IVA (piva_*)
- piva_activities.id e' il collegamento di tutte le tabelle figlie (activity_id); piva_groups raggruppa le attivita'.
- piva_invoices.totale e' il totale documento (imponibile + rivalsa + iva + bollo);
  data_incasso vuota o NULL significa fattura non ancora incassata. stato: 'emessa', 'incassata', 'parziale', 'insoluta'.
- piva_params.params_json e' un oggetto JSON con aliquote, soglie e coefficienti validi per quell'anno:
  per il reddito forfettario usa ricavi incassati * profitability_coefficient / 100.
- piva_payments.tipo: 'imposta_sostitutiva', 'irpef', 'inps', 'cassa', 'iva', 'bollo', 'altro'; stato: 'da_pagare', 'pagato'.
"""

# Le colonne tipo/categoria usano valori con maiuscole/minuscole incoerenti nel DB
# (es. wallet_transactions.type = 'Expense', non 'EXPENSE'): senza normalizzare, un filtro
# sbagliato restituisce zero righe e il modello lo presenta come "nessun dato" invece che come errore.
AI_SQL_CASE_INSENSITIVE_COLUMNS = {
    'type', 'category', 'person_name', 'operation_type', 'rate_type', 'fund_type', 'fuel', 'account',
}

AI_SQL_DOMAIN_CARD = """SCHEDA DI DOMINIO CoTrack (regole tassative)

FORMATI DELLE DATE
- salaries.month: 'YYYY-MM' (es. '2024-02')
- bills.year (INTEGER) + bills.month (INTEGER 1-12), separati
- wallet_transactions.date, loan_payments.date: 'YYYY-MM-DD'
- vehicle_activities.date: 'YYYY-MM-DD HH:MM:SS' (include anche l'ora). Per filtrare un anno usa
  date LIKE '<anno>%', dove <anno> e' quello richiesto nella domanda. Non usare mai una data fissa.

VALORI ESATTI DELLE COLONNE (rispettane il case; i confronti sono sensibili al maiuscolo)
- wallet_transactions.type: 'Income', 'Expense', 'Transfer'
- vehicle_activities.type: 'refuel', 'service', 'expense', 'reminder', 'income'
- transactions.operation_type: 'Buy', 'Dividend'
- loans.rate_type: 'fixed'
Non filtrare mai una colonna su un valore che non compare in questo elenco.

REGOLE DI CALCOLO (la colonna del costo dipende dal tipo)
- vehicle_activities: per type='refuel' il costo e' totalCost + totalCost2 + totalCost3;
  per type='service', 'expense', 'income' il costo e' nella colonna cost.
  La colonna totalCost e' NULL/0 per service: usare totalCost per service da' un risultato sbagliato.
  Escludere sempre type='reminder' (non e' una spesa).
- wallet_transactions: gli importi Expense sono negativi, quindi usa ABS(amount).
  Per le entrate filtra type='Income'.

ALTRE NOTE
- salaries e' per persona: person_name vale 'Mattia', 'Elisa', 'Assegno Unico'. Per "stipendio di X" filtra person_name.
- bills: il totale di una bolletta e' electricity_price + gas_price + water_price + waste_price.
- pension_contributions.total_value e' il versamento totale; tfr/worker_contrib/employer_contrib le sue componenti.
- wallet_triggers non ha una colonna 'type': usa trigger_type.

REGOLE DI OUTPUT
- Scrivi UNA sola query SELECT. Nessun commento, nessun punto e virgola finale, nessuna scrittura.
- Usa esclusivamente tabelle e colonne presenti nello schema.
- Se il dato richiesto non esiste, restituisci comunque una SELECT valida: il risultato vuoto verra' mostrato come tale.
- Usa SEMPRE il periodo indicato nella domanda (anno, mese, "dal <anno>"). Non sostituirlo con un
  intervallo diverso e non inventare date: se la domanda dice "dal 2020", il filtro parte dal 2020.
"""

def build_ai_sql_schema():
    """Schema delle tabelle consentite (nome + colonne), da fornire al modello insieme alla scheda di dominio."""
    if not os.path.exists(DATABASE_PATH):
        return ""
    conn = None
    try:
        conn = sqlite3.connect(f"file:{os.path.abspath(DATABASE_PATH)}?mode=ro", uri=True)
        lines = []
        for table in sorted(AI_SQL_TABLES):
            try:
                cols = [d[1] for d in conn.execute(f"PRAGMA table_info({table})")]
            except Exception:
                continue
            if cols:
                lines.append(f"{table}: {', '.join(cols)}")
        return "\n".join(lines)
    except Exception:
        return ""
    finally:
        if conn is not None:
            conn.close()


def build_ai_sql_system_prompt():
    return (
        "Sei un generatore di query SQLite in sola lettura per il database personale CoTrack.\n"
        "Data una domanda dell'utente, produci UNA sola query SELECT che risponda esattamente.\n\n"
        + AI_SQL_DOMAIN_CARD + PIVA_SQL_NOTE +
        "\nSCHEMA DEL DATABASE (usa SOLO queste tabelle e queste colonne, con i nomi esatti):\n"
        + build_ai_sql_schema() +
        "\n\nRispondi SOLO con un oggetto JSON: {\"sql\": \"<query>\"}\n"
    )


def _ai_sql_strip_literals(sql):
    """Sostituisce i letterali stringa con un segnaposto, per validare la struttura senza falsi positivi."""
    return re.sub(r"'(?:[^']|'')*'", "''", sql)


def _ai_sql_normalize(sql):
    """
    Riscrive i confronti sui valori a case incoerente rendendoli case-insensitive.
    Senza questo, un filtro come type='EXPENSE' non trova righe (nel DB e' 'Expense')
    e la query sembra valida pur restituendo un risultato vuoto.
    """
    def repl(m):
        col, value = m.group('col'), m.group('val')
        if col.lower() not in AI_SQL_CASE_INSENSITIVE_COLUMNS:
            return m.group(0)
        return f"UPPER({col}) = UPPER({value})"

    pattern = re.compile(
        r"\b(?P<col>[A-Za-z_][A-Za-z0-9_.]*)\s*(?P<op>=|!=|<>)\s*(?P<val>'(?:[^']|'')*')"
    )
    return pattern.sub(repl, sql)


def validate_ai_sql(sql):
    """Valida una query generata dal modello. Restituisce (query_normalizzata, errore)."""
    if not sql or not sql.strip():
        return None, "Query vuota."

    cleaned = sql.strip().rstrip(';').strip()
    if not cleaned:
        return None, "Query vuota."

    if ';' in cleaned:
        return None, "Sono ammesse solo query singole (nessun ';')."

    structure = _ai_sql_strip_literals(cleaned)
    if '--' in structure or '/*' in structure:
        return None, "I commenti non sono ammessi."

    first_word = re.match(r"\s*([A-Za-z_]+)", structure)
    if not first_word or first_word.group(1).lower() not in ('select', 'with'):
        return None, "Sono ammesse solo query SELECT."

    forbidden = ('insert', 'update', 'delete', 'drop', 'alter', 'create', 'replace', 'attach',
                 'detach', 'pragma', 'vacuum', 'reindex', 'truncate', 'grant', 'revoke', 'begin',
                 'commit', 'rollback', 'savepoint', 'analyze')
    for kw in forbidden:
        if re.search(rf"\b{kw}\b", structure, re.IGNORECASE):
            return None, f"Il comando '{kw.upper()}' non e' ammesso."

    # I nomi definiti in WITH ... AS (...) non sono tabelle ma vanno considerati riferimenti leciti.
    cte_names = {n.lower() for n in re.findall(
        r"(?:\bwith\b(?:\s+recursive)?|,)\s*([A-Za-z_][A-Za-z0-9_]*)\s+as\s*\(",
        structure, re.IGNORECASE)}
    referenced = {t.lower() for t in re.findall(r"\b(?:from|join)\s+([A-Za-z_][A-Za-z0-9_]*)",
                                                structure, re.IGNORECASE)}
    for table in referenced:
        if table not in AI_SQL_TABLES and table not in cte_names:
            return None, f"Tabella non consentita: '{table}'."

    normalized = _ai_sql_normalize(cleaned)
    return normalized, None


def _ai_sql_authorizer(action, arg1, arg2, db_name, source):
    """Consente solo la lettura: niente ATTACH, PRAGMA o scritture, qualunque sia la sintassi usata."""
    allowed = (sqlite3.SQLITE_READ, sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE)
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


def _open_ai_sql_db(user_id):
    """
    Copia in un DB in memoria le sole righe dell'utente e lo restituisce, scollegato dal DB reale:
    la query dell'AI non puo' raggiungere dati altrui perche' non sono presenti.
    """
    conn = sqlite3.connect(':memory:', uri=True)
    try:
        conn.execute("ATTACH DATABASE ? AS src", (f"file:{os.path.abspath(DATABASE_PATH)}?mode=ro",))
        existing = {r[0] for r in conn.execute("SELECT name FROM src.sqlite_master WHERE type = 'table'")}
        for table, scope in AI_SQL_SCOPES.items():
            # Le tabelle drivvo_* esistono solo nei database meno recenti
            if table not in existing:
                continue
            # Nomi di tabelle e colonne arrivano solo da AI_SQL_SCOPES, mai dall'esterno
            query, params = f"CREATE TABLE main.{table} AS SELECT * FROM src.{table}", ()
            if scope:
                column, parent = scope
                if parent == 'users':
                    query, params = f"{query} WHERE {column} = ?", (user_id,)
                else:
                    query = f"{query} WHERE {column} IN (SELECT id FROM main.{parent})"
            conn.execute(query, params)
        conn.commit()
        conn.execute("DETACH DATABASE src")
        conn.set_authorizer(_ai_sql_authorizer)
        return conn
    except Exception:
        conn.close()
        raise


def run_ai_sql(sql, user_id):
    """
    Esegue una query validata sui soli dati dell'utente.
    Restituisce (righe, colonne, errore).
    """
    normalized, error = validate_ai_sql(sql)
    if error:
        return None, None, error

    if not os.path.exists(DATABASE_PATH):
        return None, None, "Database non disponibile."

    conn = None
    try:
        conn = _open_ai_sql_db(user_id)
        conn.row_factory = sqlite3.Row
        # Interrompe le query troppo lunghe invece di occupare un thread a tempo indefinito.
        deadline = time.monotonic() + 5.0
        conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10000)

        cursor = conn.execute(normalized)
        rows = cursor.fetchmany(AI_SQL_MAX_ROWS)
        columns = [d[0] for d in cursor.description] if cursor.description else []
        return rows, columns, None
    except Exception as e:
        return None, None, f"Errore SQL: {e}"
    finally:
        if conn is not None:
            conn.close()


def _ai_sql_openrouter_call(messages, api_key, model, base_url):
    payload = {"model": model, "messages": messages, "temperature": 0}
    res = requests.post(f"{base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {api_key}",
                                 "Content-Type": "application/json",
                                 "HTTP-Referer": "http://localhost:5001",
                                 "X-Title": "CoTrack"},
                        json=payload, timeout=60)
    if res.status_code != 200:
        return None, f"OpenRouter HTTP {res.status_code}: {res.text[:300]}"
    return res.json(), None


def answer_with_sql_tool(prompt, user_id, system_instruction=None, history=None):
    """
    Risponde a una domanda libera generando ed eseguendo query SQL in sola lettura.
    Restituisce un dict con la stessa forma di execute_ai_completion.
    """
    provider = get_active_ai_provider(user_id)
    if provider != 'openrouter':
        return {"success": False, "text": "", "provider": provider, "model": None,
                "error": "Il tool SQL richiede il provider OpenRouter."}

    api_key = (app.config.get('OPENROUTER_API_KEY') or os.environ.get('OPENROUTER_API_KEY') or '').strip()
    if not api_key:
        return {"success": False, "text": "", "provider": "openrouter", "model": None,
                "error": "Chiave API OpenRouter non configurata."}

    model = app.config.get('OPENROUTER_MODEL', 'google/gemini-2.5-flash')
    base_url = app.config.get('OPENROUTER_BASE_URL', 'https://openrouter.ai/api/v1').rstrip('/')

    messages = [{"role": "system", "content": build_ai_sql_system_prompt()}]
    if system_instruction:
        messages.append({"role": "system", "content": system_instruction})
    if history:
        for m in history:
            if isinstance(m, dict) and 'role' in m and 'content' in m:
                role = m['role'] if m['role'] in ('user', 'assistant', 'system') else 'user'
                messages.append({"role": role, "content": str(m['content'])})
    messages.append({"role": "user", "content": prompt})

    for _ in range(AI_SQL_MAX_ITERATIONS):
        data, error = _ai_sql_openrouter_call(messages, api_key, model, base_url)
        if error:
            return {"success": False, "text": "", "provider": "openrouter", "model": model, "error": error}

        content = (data.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
        parsed = None
        try:
            parsed = json.loads(strip_markdown_fences(content))
        except Exception:
            parsed = None

        if isinstance(parsed, dict) and parsed.get("sql"):
            rows, columns, sql_error = run_ai_sql(parsed["sql"], user_id)
            if sql_error is None:
                if not rows:
                    result_text = "La query e' stata eseguita correttamente ma non ha restituito righe."
                else:
                    result_text = " | ".join(columns) + "\n" + "\n".join(
                        " | ".join("" if r[c] is None else str(r[c]) for c in columns) for r in rows)
                messages.append({"role": "assistant", "content": content})
                messages.append({
                    "role": "user",
                    "content": ("Risultato della query:\n" + result_text +
                                "\n\nRispondi ora all'utente in italiano, in modo sintetico e in Markdown, "
                                "usando solo questi dati. Non mostrare la query SQL.")
                })
                final, ferror = _ai_sql_openrouter_call(messages, api_key, model, base_url)
                if ferror:
                    return {"success": False, "text": "", "provider": "openrouter", "model": model, "error": ferror}
                final_text = (final.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
                return {"success": True, "text": final_text, "provider": "openrouter", "model": model, "error": None}

            messages.append({"role": "assistant", "content": content})
            messages.append({"role": "user",
                             "content": f"La query non e' valida: {sql_error}\nCorreggi e restituisci una nuova query."})
            continue

        # Nessuna query: il modello ha risposto direttamente (es. saluto o domanda non pertinente).
        return {"success": True, "text": content, "provider": "openrouter", "model": model, "error": None}

    return {"success": False, "text": "", "provider": "openrouter", "model": model,
            "error": "Impossibile generare una query valida per questa domanda."}

def get_gemini_analysis_html(snapshot, portfolio_id=None, user_id=None):
    if not get_available_ai_providers():
        return "<p>Errore: Nessun provider AI configurato.</p>"
        
    # Standardize snapshot data
    norm = {
        'invested': snapshot.get('invested'),
        'value': snapshot.get('value'),
        'return_pct': snapshot.get('return_pct'),
        'gain': snapshot.get('gain'),
        'allocation': snapshot.get('allocation')
    }
    if isinstance(norm['allocation'], str):
        norm['allocation'] = norm['allocation'].replace('<br>', '\n').replace('\r', '')

    past_snapshot = None
    if portfolio_id:
        try:
            target_date = (datetime.today() - timedelta(days=30)).strftime('%Y-%m-%d')
            past_snapshot = get_portfolio_snapshot_at_date(portfolio_id, target_date)
        except Exception as e:
            print(f"Errore recupero snapshot storico in get_gemini_analysis_html: {e}")

    # Format prompt data concisely to minimize tokens
    prompt_data = (
        f"T1 (Oggi):\n"
        f"- Capitale Investito: {norm['invested']}\n"
        f"- Valore Attuale: {norm['value']}\n"
        f"- Rendimento: {norm['return_pct']}%\n"
        f"- Guadagno: {norm['gain']}\n"
        f"- Allocazione:\n{norm['allocation']}\n"
    )

    if past_snapshot:
        alloc_past = ", ".join([f"{k}: €{v:,.2f}" for k, v in past_snapshot['allocation'].items()])
        prompt_data += (
            f"\nT0 (30 giorni fa):\n"
            f"- Capitale Investito: €{past_snapshot['invested']:,.2f}\n"
            f"- Valore Attuale: €{past_snapshot['value']:,.2f}\n"
            f"- Rendimento: {past_snapshot['return_pct']:.2f}%\n"
            f"- Guadagno: €{past_snapshot['gain']:,.2f}\n"
            f"- Allocazione: {alloc_past}\n"
        )

    prompt = f"""Role: Professional financial advisor (objective analysis only).
Task: Analyze the portfolio snapshot and perform a concise comparison of performance and allocation changes compared to 30 days ago (if T0 data is present).
Guidelines:
- Be extremely concise and direct (max 150 words).
- Avoid introductory boilerplate, generic phrases, or financial disclaimers.
- Focus only on significant performance changes and asset allocation shifts.
- Format response in Markdown (using headers, bold text, bullet points).
- Respond entirely in Italian.

Portfolio Data:
{prompt_data}"""

    res = execute_ai_completion(prompt, user_id=user_id)
    if not res['success']:
        return f"<p>Errore durante l'analisi: {res.get('error')}</p>"

    markdown_text = strip_markdown_fences(res['text']).replace("```markdown", "").replace("```html", "").replace("```", "").strip()
    return markdown_to_html(markdown_text)

def get_user_active_tabs(conn, user_id):
    tabs_keys = [
        'tab_investimenti_active', 'tab_wallet_active', 'tab_bollette_active',
        'tab_veicoli_active', 'tab_prestiti_active', 'tab_stipendi_active', 'tab_fondopensione_active',
        'tab_partitaiva_active'
    ]
    active_tabs = {}
    for key in tabs_keys:
        row = conn.execute(
            "SELECT value FROM configurations WHERE key = ?", 
            (f"user_config:{user_id}:{key}",)
        ).fetchone()
        active_tabs[key] = (row['value'] == 'true') if row else True
    return active_tabs

def get_wallet_summary(conn, wallet_id):
    today = datetime.today()
    date_now = today.strftime('%Y-%m-%d')
    date_7d = (today - timedelta(days=7)).strftime('%Y-%m-%d')
    date_14d = (today - timedelta(days=14)).strftime('%Y-%m-%d')
    date_30d = (today - timedelta(days=30)).strftime('%Y-%m-%d')
    date_60d = (today - timedelta(days=60)).strftime('%Y-%m-%d')
    
    txs = conn.execute(
        "SELECT amount, type, date FROM wallet_transactions WHERE wallet_id = ?",
        (wallet_id,)
    ).fetchall()
    
    def is_expense(t):
        t_type = (t['type'] or '').lower()
        return 'uscita' in t_type or 'spesa' in t_type or 'expense' in t_type or (t['amount'] or 0.0) < 0
        
    w_sum = {
        'inc_7d': 0.0, 'exp_7d': 0.0,
        'inc_prev_7d': 0.0, 'exp_prev_7d': 0.0,
        'inc_30d': 0.0, 'exp_30d': 0.0,
        'inc_prev_30d': 0.0, 'exp_prev_30d': 0.0
    }
    
    for t in txs:
        date_str = t['date']
        if not date_str: continue
        if ' ' in date_str:
            date_str = date_str.split(' ')[0]
        elif 'T' in date_str:
            date_str = date_str.split('T')[0]
            
        amount = abs(t['amount'] or 0.0)
        is_exp = is_expense(t)
        
        # Last 7 days
        if date_7d <= date_str <= date_now:
            if is_exp: w_sum['exp_7d'] += amount
            else: w_sum['inc_7d'] += amount
        # Prev 7 days
        elif date_14d <= date_str < date_7d:
            if is_exp: w_sum['exp_prev_7d'] += amount
            else: w_sum['inc_prev_7d'] += amount
            
        # Last 30 days
        if date_30d <= date_str <= date_now:
            if is_exp: w_sum['exp_30d'] += amount
            else: w_sum['inc_30d'] += amount
        # Prev 30 days
        elif date_60d <= date_str < date_30d:
            if is_exp: w_sum['exp_prev_30d'] += amount
            else: w_sum['inc_prev_30d'] += amount
            
    return w_sum

def get_bills_summary(conn, bills_profile_id):
    rows = conn.execute(
        "SELECT * FROM bills WHERE bills_id = ? ORDER BY year DESC, month DESC",
        (bills_profile_id,)
    ).fetchall()
    
    if not rows:
        return None
        
    b_curr = rows[0]
    waste_curr = b_curr['waste_price'] if 'waste_price' in b_curr.keys() and b_curr['waste_price'] is not None else 0.0
    total_curr = (b_curr['water_price'] or 0.0) + (b_curr['electricity_price'] or 0.0) + (b_curr['gas_price'] or 0.0) + waste_curr
    
    b_prev = None
    if len(rows) > 1:
        b_prev = rows[1]
    
    b_year_ago = None
    for r in rows:
        if r['year'] == b_curr['year'] - 1 and r['month'] == b_curr['month']:
            b_year_ago = r
            break
            
    total_prev = ((b_prev['water_price'] or 0.0) + (b_prev['electricity_price'] or 0.0) + (b_prev['gas_price'] or 0.0) + ((b_prev['waste_price'] or 0.0) if 'waste_price' in b_prev.keys() else 0.0)) if b_prev else None
    total_year_ago = ((b_year_ago['water_price'] or 0.0) + (b_year_ago['electricity_price'] or 0.0) + (b_year_ago['gas_price'] or 0.0) + ((b_year_ago['waste_price'] or 0.0) if 'waste_price' in b_year_ago.keys() else 0.0)) if b_year_ago else None
    
    solar_prod_curr = b_curr['solar_production'] if 'solar_production' in b_curr.keys() and b_curr['solar_production'] is not None else 0.0
    grid_feed_curr = b_curr['grid_feed_in'] if 'grid_feed_in' in b_curr.keys() and b_curr['grid_feed_in'] is not None else 0.0
    self_cons_curr = max(0.0, solar_prod_curr - grid_feed_curr)

    return {
        'curr_year': b_curr['year'],
        'curr_month': b_curr['month'],
        'curr_total': total_curr,
        'curr_details': {
            'water': b_curr['water_price'] or 0.0,
            'elec': b_curr['electricity_price'] or 0.0,
            'gas': b_curr['gas_price'] or 0.0,
            'waste': waste_curr,
            'solar_production': solar_prod_curr,
            'grid_feed_in': grid_feed_curr,
            'self_consumption': self_cons_curr
        },
        'prev_total': total_prev,
        'prev_details': {
            'water': b_prev['water_price'] or 0.0,
            'elec': b_prev['electricity_price'] or 0.0,
            'gas': b_prev['gas_price'] or 0.0,
            'waste': (b_prev['waste_price'] or 0.0) if 'waste_price' in b_prev.keys() else 0.0
        } if b_prev else None,
        'year_ago_total': total_year_ago
    }

def get_vehicle_summary(conn, garage_id):
    today = datetime.today()
    date_now = today.strftime('%Y-%m-%d')
    date_7d = (today - timedelta(days=7)).strftime('%Y-%m-%d')
    date_14d = (today - timedelta(days=14)).strftime('%Y-%m-%d')
    date_30d = (today - timedelta(days=30)).strftime('%Y-%m-%d')
    date_60d = (today - timedelta(days=60)).strftime('%Y-%m-%d')
    
    vehicles = conn.execute(
        "SELECT id, brand, model FROM vehicles WHERE garage_id = ? AND archived = 0",
        (garage_id,)
    ).fetchall()
    
    v_sums = {}
    for v in vehicles:
        activities = conn.execute(
            "SELECT totalCost, totalCost2, totalCost3, date FROM vehicle_activities WHERE vehicleId = ?",
            (v['id'],)
        ).fetchall()
        
        sum_data = {
            'cost_7d': 0.0, 'cost_prev_7d': 0.0,
            'cost_30d': 0.0, 'cost_prev_30d': 0.0
        }
        for act in activities:
            date_str = act['date']
            if not date_str: continue
            if ' ' in date_str:
                date_str = date_str.split(' ')[0]
            elif 'T' in date_str:
                date_str = date_str.split('T')[0]
                
            cost = (act['totalCost'] or 0.0) + (act['totalCost2'] or 0.0) + (act['totalCost3'] or 0.0)
            
            # Last 7 days
            if date_7d <= date_str <= date_now:
                sum_data['cost_7d'] += cost
            # Prev 7 days
            elif date_14d <= date_str < date_7d:
                sum_data['cost_prev_7d'] += cost
                
            # Last 30 days
            if date_30d <= date_str <= date_now:
                sum_data['cost_30d'] += cost
            # Prev 30 days
            elif date_60d <= date_str < date_30d:
                sum_data['cost_prev_30d'] += cost
                
        v_sums[f"{v['brand']} {v['model']}"] = sum_data
    return v_sums

def calculate_amortization_py(principal, annual_rate, term_months, start_date_str, custom_monthly_payment=None, payments=[], additional_charges=0.0, payment_day='last', strategy='term'):
    def get_payment_date_py(date_str, t, p_day):
        try:
            dt = datetime.strptime(date_str, '%Y-%m-%d')
        except ValueError:
            try:
                dt = datetime.strptime(date_str.split(' ')[0], '%Y-%m-%d')
            except Exception:
                return date_str
        
        # Calculate target month
        month = dt.month - 1 + t
        year = dt.year + month // 12
        month = month % 12 + 1
        
        max_day = [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1]
        
        if p_day == 'last' or p_day == 'Ultimo del mese':
            day = max_day
        elif p_day and str(p_day).isdigit():
            day = min(int(p_day), max_day)
        else:
            day = min(dt.day, max_day)
            
        return f"{year:04d}-{month:02d}-{day:02d}"
        
    def get_month_diff_py(d1_str, d2_str):
        try:
            d1 = datetime.strptime(d1_str.split(' ')[0], '%Y-%m-%d')
            d2 = datetime.strptime(d2_str.split(' ')[0], '%Y-%m-%d')
            return (d2.year - d1.year) * 12 + d2.month - d1.month
        except Exception:
            return 0

    extra_payments = [p for p in payments if p['type'] in ('extra', 'Rimborso', 'Rimborso Straordinario')]
    rate_changes = [p for p in payments if p['type'] == 'rate_change']
    
    rate_changes = sorted(rate_changes, key=lambda x: x['date'] or '')
    
    current_annual_rate = annual_rate
    current_monthly_rate = (current_annual_rate / 12) / 100
    
    additional_charges_val = float(additional_charges or 0.0)
    
    base_installment = 0.0
    if custom_monthly_payment and custom_monthly_payment > 0:
        base_installment = custom_monthly_payment
    else:
        if current_monthly_rate == 0:
            base_installment = principal / term_months
        else:
            base_installment = principal * (current_monthly_rate * ((1 + current_monthly_rate) ** term_months)) / (((1 + current_monthly_rate) ** term_months) - 1)
            
    schedule = []
    remaining_principal = principal
    t = 1
    
    extras_by_month = {}
    for p in extra_payments:
        m_index = get_month_diff_py(start_date_str, p['date'])
        if m_index > 0:
            extras_by_month[m_index] = extras_by_month.get(m_index, 0.0) + p['amount']
            
    while remaining_principal > 0.01 and t <= 1200:
        date = get_payment_date_py(start_date_str, t, payment_day)
        
        rate_changed = False
        for rc in rate_changes:
            if rc['date'] <= date and rc['amount'] != current_annual_rate:
                current_annual_rate = rc['amount']
                rate_changed = True
                
        if rate_changed:
            current_monthly_rate = (current_annual_rate / 12) / 100
            remaining_term = term_months - (t - 1)
            if remaining_term > 0 and (not custom_monthly_payment or custom_monthly_payment <= 0):
                if current_monthly_rate == 0:
                    base_installment = remaining_principal / remaining_term
                else:
                    base_installment = remaining_principal * (current_monthly_rate * ((1 + current_monthly_rate) ** remaining_term)) / (((1 + current_monthly_rate) ** remaining_term) - 1)
                    
        interest_portion = remaining_principal * current_monthly_rate
        installment = base_installment
        if remaining_principal + interest_portion < installment:
            installment = remaining_principal + interest_portion
            
        extra_amount = extras_by_month.get(t, 0.0)
        principal_portion = installment - interest_portion
        
        if principal_portion > remaining_principal:
            principal_portion = remaining_principal
            installment = principal_portion + interest_portion
            
        principal_paid_total = principal_portion + extra_amount
        if principal_paid_total > remaining_principal:
            principal_paid_total = remaining_principal
            
        remaining_principal -= principal_paid_total
        if remaining_principal < 0:
            remaining_principal = 0.0
            
        schedule.append({
            'date': date,
            'remaining': remaining_principal,
            'principal': principal_portion,
            'interest': interest_portion,
            'installment': installment + additional_charges_val,
            'extra': extra_amount
        })
        if strategy == 'payment' and extra_amount > 0 and remaining_principal > 0.01:
            remaining_term = term_months - t
            if remaining_term > 0:
                if current_monthly_rate == 0:
                    base_installment = remaining_principal / remaining_term
                else:
                    base_installment = remaining_principal * (current_monthly_rate * ((1 + current_monthly_rate) ** remaining_term)) / (((1 + current_monthly_rate) ** remaining_term) - 1)
        t += 1
        
    return schedule

def get_loan_summary(conn, loan_id):
    l = conn.execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
    if not l:
        return None
        
    pmts = conn.execute("SELECT * FROM loan_payments WHERE loan_id = ?", (loan_id,)).fetchall()
    payments_list = [dict(p) for p in pmts]
    
    schedule = calculate_amortization_py(
        l['principal'], l['interest_rate'], l['term_months'], l['start_date'],
        custom_monthly_payment=l['monthly_payment'], payments=payments_list,
        additional_charges=l['additional_charges'] or 0.0,
        payment_day=l['payment_day'] or 'last'
    )
    
    today_str = datetime.today().strftime('%Y-%m-%d')
    date_7d = (datetime.today() - timedelta(days=7)).strftime('%Y-%m-%d')
    date_30d = (datetime.today() - timedelta(days=30)).strftime('%Y-%m-%d')
    
    def get_remaining_at_date(target_date):
        rem = l['principal']
        for s in schedule:
            if s['date'] <= target_date:
                rem = s['remaining']
            else:
                break
        return rem
        
    rem_today = get_remaining_at_date(today_str)
    rem_7d = get_remaining_at_date(date_7d)
    rem_30d = get_remaining_at_date(date_30d)
    
    return {
        'name': l['name'],
        'rem_today': rem_today,
        'rem_7d': rem_7d,
        'rem_30d': rem_30d
    }

def get_salaries_summary(conn, salary_group_id):
    rows = conn.execute(
        "SELECT * FROM salaries WHERE salary_group_id = ? ORDER BY month DESC",
        (salary_group_id,)
    ).fetchall()
    
    if not rows:
        return None
        
    s_curr = rows[0]
    
    s_prev = None
    if len(rows) > 1:
        s_prev = rows[1]
        
    s_year_ago = None
    try:
        curr_y, curr_m = map(int, s_curr['month'].split('-'))
        target_month_str = f"{curr_y - 1:04d}-{curr_m:02d}"
        for r in rows:
            if r['month'] == target_month_str:
                s_year_ago = r
                break
    except Exception:
        pass
        
    return {
        'person': s_curr['person_name'],
        'curr_month': s_curr['month'],
        'curr_net': s_curr['net'],
        'curr_gross': s_curr['gross'],
        'prev_month': s_prev['month'] if s_prev else None,
        'prev_net': s_prev['net'] if s_prev else None,
        'prev_gross': s_prev['gross'] if s_prev else None,
        'year_ago_net': s_year_ago['net'] if s_year_ago else None
    }

def get_pension_summary(conn, fund_id):
    history = get_pension_fund_history(conn, fund_id)
    months = history['trend_months']
    if not months:
        return None
    return {
        'curr_month': months[-1],
        'curr_val': get_pension_value(history, months[-1]),
        'prev_val': get_pension_value(history, months[-2]) if len(months) > 1 else None,
        'year_ago_val': get_pension_value(history, months[-13]) if len(months) > 12 else None
    }

def get_gemini_holistic_analysis(compiled_data_text, user_id=None):
    if not get_available_ai_providers():
        return "<p>Errore: Nessun provider AI configurato.</p>"
        
    prompt = f"""Role: Professional financial advisor (objective analysis only).
Task: Analyze the user's financial overview and perform a concise comparison of performance and shifts across active accounts compared to the previous week or month.
Guidelines:
- Be extremely concise and direct (max 250 words).
- Avoid introductory boilerplate, generic phrases, or financial disclaimers.
- Focus on significant changes in investments, spending, bills, vehicles, loans, salaries, or pension funds.
- Format response in Markdown (using headers, bold text, bullet points).
- Respond entirely in Italian.

Financial Overview:
{compiled_data_text}"""

    res = execute_ai_completion(prompt, user_id=user_id)
    if not res['success']:
        return f"<p>Errore durante l'analisi: {res.get('error')}</p>"

    markdown_text = strip_markdown_fences(res['text']).replace("```markdown", "").replace("```html", "").replace("```", "").strip()
    return markdown_to_html(markdown_text)

def send_weekly_report():
    if not app.config.get('WEEKLY_AI_REPORT_ENABLED', False):
        print("[SCHEDULER] Weekly AI report is disabled (WEEKLY_AI_REPORT_ENABLED=false). Skipping.")
        return
    with app.app_context():
        conn = get_db_connection()
        users = conn.execute("SELECT * FROM users").fetchall()
        
        for user in users:
            email_destinatario = user['username']
            if not email_destinatario or '@' not in email_destinatario:
                continue
            
            # Detect active tabs
            active_tabs = get_user_active_tabs(conn, user['id'])
            
            # 1. Investments
            investments_data = []
            if active_tabs.get('tab_investimenti_active', True):
                portfolios = conn.execute("SELECT * FROM portfolios WHERE user_id = ?", (user['id'],)).fetchall()
                for p in portfolios:
                    snap_today = get_portfolio_snapshot_at_date(p['id'])
                    if snap_today:
                        snap_7d = get_portfolio_snapshot_at_date(p['id'], (datetime.today() - timedelta(days=7)).strftime('%Y-%m-%d'))
                        snap_30d = get_portfolio_snapshot_at_date(p['id'], (datetime.today() - timedelta(days=30)).strftime('%Y-%m-%d'))
                        investments_data.append({
                            'name': p['name'],
                            'today': snap_today,
                            '7d': snap_7d,
                            '30d': snap_30d
                        })
                        
            # 2. Wallet
            wallet_data = []
            if active_tabs.get('tab_wallet_active', True):
                wallets = conn.execute("SELECT * FROM wallets WHERE user_id = ?", (user['id'],)).fetchall()
                for w in wallets:
                    summary = get_wallet_summary(conn, w['id'])
                    wallet_data.append({
                        'name': w['name'],
                        'summary': summary
                    })
                    
            # 3. Bills
            bills_data = []
            if active_tabs.get('tab_bollette_active', True):
                profiles = conn.execute("SELECT * FROM bills_profiles WHERE user_id = ?", (user['id'],)).fetchall()
                for bp in profiles:
                    summary = get_bills_summary(conn, bp['id'])
                    if summary:
                        bills_data.append({
                            'name': bp['name'],
                            'summary': summary
                        })
                        
            # 4. Vehicles
            vehicles_data = []
            if active_tabs.get('tab_veicoli_active', True):
                garages = conn.execute("SELECT * FROM garages WHERE user_id = ?", (user['id'],)).fetchall()
                for g in garages:
                    summary = get_vehicle_summary(conn, g['id'])
                    if summary:
                        vehicles_data.append({
                            'garage_name': g['name'],
                            'summary': summary
                        })
                        
            # 5. Loans
            loans_data = []
            if active_tabs.get('tab_prestiti_active', True):
                loans = conn.execute("SELECT * FROM loans WHERE user_id = ?", (user['id'],)).fetchall()
                for l in loans:
                    summary = get_loan_summary(conn, l['id'])
                    if summary:
                        loans_data.append(summary)
                        
            # 6. Salaries
            salaries_data = []
            if active_tabs.get('tab_stipendi_active', True):
                groups = conn.execute("SELECT * FROM salary_groups WHERE user_id = ?", (user['id'],)).fetchall()
                for sg in groups:
                    summary = get_salaries_summary(conn, sg['id'])
                    if summary:
                        salaries_data.append({
                            'group_name': sg['name'],
                            'summary': summary
                        })
                        
            # 7. Pension Funds
            pension_data = []
            if active_tabs.get('tab_fondopensione_active', True):
                groups = conn.execute("SELECT * FROM pension_fund_groups WHERE user_id = ?", (user['id'],)).fetchall()
                for pg in groups:
                    funds = conn.execute("SELECT * FROM pension_funds WHERE pension_fund_group_id = ?", (pg['id'],)).fetchall()
                    for f in funds:
                        summary = get_pension_summary(conn, f['id'])
                        if summary:
                            pension_data.append({
                                'fund_name': f['name'],
                                'summary': summary
                            })
            
            has_data = bool(investments_data or wallet_data or bills_data or vehicles_data or loans_data or salaries_data or pension_data)
            if not has_data:
                continue
                
            # Compile text representation for single Gemini call
            compiled_text_parts = []
            
            if investments_data:
                compiled_text_parts.append("--- INVESTIMENTI ---")
                for item in investments_data:
                    name = item['name']
                    t_val = item['today']['value']
                    t_inv = item['today']['invested']
                    t_gain = item['today']['gain']
                    t_ret = item['today']['return_pct']
                    
                    s7_str = "N/A"
                    if item['7d']:
                        s7_str = f"Val={item['7d']['value']:.2f}, Inv={item['7d']['invested']:.2f}, Guad={item['7d']['gain']:.2f}"
                        
                    s30_str = "N/A"
                    if item['30d']:
                        s30_str = f"Val={item['30d']['value']:.2f}, Inv={item['30d']['invested']:.2f}, Guad={item['30d']['gain']:.2f}"
                        
                    compiled_text_parts.append(
                        f"Portafoglio '{name}':\n"
                        f"  Oggi: Val={t_val:.2f}, Inv={t_inv:.2f}, Guad={t_gain:.2f}, Rend={t_ret:.2f}%\n"
                        f"  7gg fa: {s7_str}\n"
                        f"  30gg fa: {s30_str}"
                    )
                    
            if wallet_data:
                compiled_text_parts.append("--- WALLET (ENTRATE/USCITE) ---")
                for item in wallet_data:
                    name = item['name']
                    s = item['summary']
                    compiled_text_parts.append(
                        f"Wallet '{name}':\n"
                        f"  Ultimi 7gg: Entrate={s['inc_7d']:.2f}, Uscite={s['exp_7d']:.2f}\n"
                        f"  Prev 7gg: Entrate={s['inc_prev_7d']:.2f}, Uscite={s['exp_prev_7d']:.2f}\n"
                        f"  Ultimi 30gg: Entrate={s['inc_30d']:.2f}, Uscite={s['exp_30d']:.2f}\n"
                        f"  Prev 30gg: Entrate={s['inc_prev_30d']:.2f}, Uscite={s['exp_prev_30d']:.2f}"
                    )
                    
            if bills_data:
                compiled_text_parts.append("--- BOLLETTE ---")
                for item in bills_data:
                    name = item['name']
                    s = item['summary']
                    prev_str = f"Tot={s['prev_total']:.2f}" if s['prev_total'] is not None else "N/A"
                    compiled_text_parts.append(
                        f"Profilo Bollette '{name}':\n"
                        f"  Corr ({s['curr_year']}-{s['curr_month']}): Tot={s['curr_total']:.2f} (Acqua={s['curr_details']['water']:.2f}, Luce={s['curr_details']['elec']:.2f}, Gas={s['curr_details']['gas']:.2f})\n"
                        f"  Prec: {prev_str}"
                    )
                    
            if vehicles_data:
                compiled_text_parts.append("--- VEICOLI ---")
                for item in vehicles_data:
                    garage = item['garage_name']
                    for v_name, s in item['summary'].items():
                        compiled_text_parts.append(
                            f"Veicolo '{v_name}' (Garage '{garage}'):\n"
                            f"  Costi 7gg: {s['cost_7d']:.2f} (Prev 7gg: {s['cost_prev_7d']:.2f})\n"
                            f"  Costi 30gg: {s['cost_30d']:.2f} (Prev 30gg: {s['cost_prev_30d']:.2f})"
                        )
                        
            if loans_data:
                compiled_text_parts.append("--- PRESTITI ---")
                for item in loans_data:
                    compiled_text_parts.append(
                        f"Prestito '{item['name']}':\n"
                        f"  Debito Residuo Oggi: {item['rem_today']:.2f}\n"
                        f"  7gg fa: {item['rem_7d']:.2f}\n"
                        f"  30gg fa: {item['rem_30d']:.2f}"
                    )
                    
            if salaries_data:
                compiled_text_parts.append("--- STIPENDI ---")
                for item in salaries_data:
                    name = item['group_name']
                    s = item['summary']
                    prev_str = f"Net={s['prev_net']:.2f}" if s['prev_net'] is not None else "N/A"
                    compiled_text_parts.append(
                        f"Dipendente '{s['person']}' ({name}):\n"
                        f"  Corr ({s['curr_month']}): Net={s['curr_net']:.2f}, Lord={s['curr_gross']:.2f}\n"
                        f"  Prec: {prev_str}"
                    )
                    
            if pension_data:
                compiled_text_parts.append("--- FONDO PENSIONE ---")
                for item in pension_data:
                    name = item['fund_name']
                    s = item['summary']
                    prev_str = f"Val={s['prev_val']:.2f}" if s['prev_val'] is not None else "N/A"
                    compiled_text_parts.append(
                        f"Fondo '{name}':\n"
                        f"  Corr ({s['curr_month']}): Val={s['curr_val']:.2f}\n"
                        f"  Prec: {prev_str}"
                    )
                    
            compiled_data_text = "\n".join(compiled_text_parts)
            
            # Call AI ONCE for holistic analysis (using user preferred provider)
            analisi_ai = get_gemini_holistic_analysis(compiled_data_text, user_id=user['id'])
            
            # Construct premium HTML email body
            report_body_html = ""
            
            # 1. Investments Card
            if investments_data:
                report_body_html += "<div class='section-title'>📈 Investimenti</div>"
                for item in investments_data:
                    name = item['name']
                    val = item['today']['value']
                    inv = item['today']['invested']
                    gain = item['today']['gain']
                    ret = item['today']['return_pct']
                    
                    comp_html = ""
                    if item['7d']:
                        diff_val = val - item['7d']['value']
                        sign = "+" if diff_val >= 0 else ""
                        cls = "pos" if diff_val >= 0 else "neg"
                        comp_html = f"<span class='{cls}' style='font-size:11px; font-weight:bold;'>({sign}€{diff_val:,.2f} vs sett. prec.)</span>"
                        
                    report_body_html += f"""
                    <div class='card'>
                        <div class='card-title'>Portafoglio: {name}</div>
                        <table style='width:100%; border-collapse:collapse;'>
                            <tr>
                                <td style='padding:5px 0; width:50%;'><span class='kpi-label'>Valore Attuale</span><br><span class='kpi-value'>€{val:,.2f}</span> {comp_html}</td>
                                <td style='padding:5px 0; width:50%;'><span class='kpi-label'>Capitale Investito</span><br><span class='kpi-value'>€{inv:,.2f}</span></td>
                            </tr>
                            <tr>
                                <td style='padding:5px 0;'><span class='kpi-label'>Rendimento</span><br><span class='kpi-value'>{ret:.2f}%</span></td>
                                <td style='padding:5px 0;'><span class='kpi-label'>Guadagno Totale</span><br><span class='kpi-value'>€{gain:,.2f}</span></td>
                            </tr>
                        </table>
                    </div>
                    """
                    
            # 2. Wallet Card
            if wallet_data:
                report_body_html += "<div class='section-title'>💼 Entrate & Uscite (Wallet)</div>"
                for item in wallet_data:
                    name = item['name']
                    s = item['summary']
                    
                    comp_inc_7d = ""
                    if s['inc_prev_7d'] > 0:
                        diff = s['inc_7d'] - s['inc_prev_7d']
                        sign = "+" if diff >= 0 else ""
                        cls = "pos" if diff >= 0 else "neg"
                        comp_inc_7d = f"<span class='{cls}'>({sign}€{diff:,.2f} vs sett. prec.)</span>"
                        
                    comp_exp_7d = ""
                    if s['exp_prev_7d'] > 0:
                        diff = s['exp_7d'] - s['exp_prev_7d']
                        sign = "+" if diff >= 0 else ""
                        cls = "neg" if diff > 0 else "pos"
                        comp_exp_7d = f"<span class='{cls}'>({sign}€{diff:,.2f} vs sett. prec.)</span>"
                        
                    report_body_html += f"""
                    <div class='card'>
                        <div class='card-title'>Wallet: {name}</div>
                        <table style='width:100%; border-collapse:collapse;'>
                            <tr>
                                <td style='padding:5px 0; width:50%;'><span class='kpi-label'>Entrate (Ultimi 7gg)</span><br><span class='kpi-value'>€{s['inc_7d']:,.2f}</span> <div style='font-size:11px;'>{comp_inc_7d}</div></td>
                                <td style='padding:5px 0; width:50%;'><span class='kpi-label'>Uscite (Ultimi 7gg)</span><br><span class='kpi-value'>€{s['exp_7d']:,.2f}</span> <div style='font-size:11px;'>{comp_exp_7d}</div></td>
                            </tr>
                            <tr>
                                <td style='padding:5px 0;'><span class='kpi-label'>Entrate (Ultimi 30gg)</span><br><span class='kpi-value'>€{s['inc_30d']:,.2f}</span></td>
                                <td style='padding:5px 0;'><span class='kpi-label'>Uscite (Ultimi 30gg)</span><br><span class='kpi-value'>€{s['exp_30d']:,.2f}</span></td>
                            </tr>
                        </table>
                    </div>
                    """
                    
            # 3. Bills Card
            if bills_data:
                report_body_html += "<div class='section-title'>🔌 Bollette</div>"
                for item in bills_data:
                    name = item['name']
                    s = item['summary']
                    
                    comp_total = ""
                    if s['prev_total'] is not None:
                        diff = s['curr_total'] - s['prev_total']
                        sign = "+" if diff >= 0 else ""
                        cls = "neg" if diff > 0 else "pos"
                        comp_total = f"<span class='{cls}'>({sign}€{diff:,.2f} vs mese prec.)</span>"
                        
                    report_body_html += f"""
                    <div class='card'>
                        <div class='card-title'>Profilo Bollette: {name} ({s['curr_year']}-{s['curr_month']:02d})</div>
                        <table style='width:100%; border-collapse:collapse;'>
                            <tr>
                                <td style='padding:5px 0; width:50%;'><span class='kpi-label'>Costo Totale</span><br><span class='kpi-value'>€{s['curr_total']:,.2f}</span> <div style='font-size:11px;'>{comp_total}</div></td>
                                <td style='padding:5px 0; width:50%;'><span class='kpi-label'>Dettaglio Spesa</span><br><span style='font-size:12px; color:#475569;'>Luce: €{s['curr_details']['elec']:.2f} | Gas: €{s['curr_details']['gas']:.2f} | Acqua: €{s['curr_details']['water']:.2f}</span></td>
                            </tr>
                        </table>
                    </div>
                    """
                    
            # 4. Vehicles Card
            if vehicles_data:
                report_body_html += "<div class='section-title'>🚗 Veicoli</div>"
                for item in vehicles_data:
                    garage = item['garage_name']
                    for v_name, s in item['summary'].items():
                        comp_cost = ""
                        if s['cost_prev_7d'] > 0:
                            diff = s['cost_7d'] - s['cost_prev_7d']
                            sign = "+" if diff >= 0 else ""
                            cls = "neg" if diff > 0 else "pos"
                            comp_cost = f"<span class='{cls}'>({sign}€{diff:,.2f} vs sett. prec.)</span>"
                            
                        report_body_html += f"""
                        <div class='card'>
                            <div class='card-title'>{v_name} (Garage: {garage})</div>
                            <table style='width:100%; border-collapse:collapse;'>
                                    <tr>
                                        <td style='padding:5px 0; width:50%;'><span class='kpi-label'>Spese (Ultimi 7gg)</span><br><span class='kpi-value'>€{s['cost_7d']:,.2f}</span> <div style='font-size:11px;'>{comp_cost}</div></td>
                                        <td style='padding:5px 0; width:50%;'><span class='kpi-label'>Spese (Ultimi 30gg)</span><br><span class='kpi-value'>€{s['cost_30d']:,.2f}</span></td>
                                    </tr>
                            </table>
                        </div>
                        """
                        
            # 5. Loans Card
            if loans_data:
                report_body_html += "<div class='section-title'>🤝 Prestiti & Mutui</div>"
                for item in loans_data:
                    diff_7d = item['rem_today'] - item['rem_7d']
                    comp_7d = f"<span class='pos'>({abs(diff_7d):,.2f}€ pagati)</span>" if diff_7d < 0 else ""
                    
                    report_body_html += f"""
                    <div class='card'>
                        <div class='card-title'>Prestito: {item['name']}</div>
                        <table style='width:100%; border-collapse:collapse;'>
                            <tr>
                                <td style='padding:5px 0; width:100%;'><span class='kpi-label'>Debito Residuo</span><br><span class='kpi-value'>€{item['rem_today']:,.2f}</span> <span style='font-size:11px;'>{comp_7d}</span></td>
                            </tr>
                        </table>
                    </div>
                    """
                    
            # 6. Salaries Card
            if salaries_data:
                report_body_html += "<div class='section-title'>💼 Stipendi</div>"
                for item in salaries_data:
                    name = item['group_name']
                    s = item['summary']
                    
                    comp_sal = ""
                    if s['prev_net'] is not None:
                        diff = s['curr_net'] - s['prev_net']
                        sign = "+" if diff >= 0 else ""
                        cls = "pos" if diff >= 0 else "neg"
                        comp_sal = f"<span class='{cls}'>({sign}€{diff:,.2f} vs mese prec.)</span>"
                        
                    report_body_html += f"""
                    <div class='card'>
                        <div class='card-title'>Dipendente: {s['person']} ({name}) - {s['curr_month']}</div>
                        <table style='width:100%; border-collapse:collapse;'>
                            <tr>
                                <td style='padding:5px 0; width:50%;'><span class='kpi-label'>Stipendio Netto</span><br><span class='kpi-value'>€{s['curr_net']:,.2f}</span> <div style='font-size:11px;'>{comp_sal}</div></td>
                                <td style='padding:5px 0; width:50%;'><span class='kpi-label'>Stipendio Lordo</span><br><span class='kpi-value'>€{s['curr_gross']:,.2f}</span></td>
                            </tr>
                        </table>
                    </div>
                    """
                    
            # 7. Pension Funds Card
            if pension_data:
                report_body_html += "<div class='section-title'>🛡️ Fondo Pensione</div>"
                for item in pension_data:
                    name = item['fund_name']
                    s = item['summary']
                    
                    comp_pension = ""
                    if s['prev_val'] is not None:
                        diff = s['curr_val'] - s['prev_val']
                        sign = "+" if diff >= 0 else ""
                        cls = "pos" if diff >= 0 else "neg"
                        comp_pension = f"<span class='{cls}'>({sign}€{diff:,.2f} vs mese prec.)</span>"
                        
                    report_body_html += f"""
                    <div class='card'>
                        <div class='card-title'>Fondo: {name} ({s['curr_month']})</div>
                        <table style='width:100%; border-collapse:collapse;'>
                            <tr>
                                <td style='padding:5px 0; width:100%;'><span class='kpi-label'>Valore Posizione</span><br><span class='kpi-value'>€{s['curr_val']:,.2f}</span> <div style='font-size:11px;'>{comp_pension}</div></td>
                            </tr>
                        </table>
                    </div>
                    """
            
            # Combine into the premium layout
            premium_report_html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body {{ font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; background-color: #f4f6f9; color: #333333; margin: 0; padding: 20px; }}
        .container {{ max-width: 600px; margin: 0 auto; background: #ffffff; border-radius: 12px; overflow: hidden; box-shadow: 0 4px 15px rgba(0,0,0,0.05); }}
        .header {{ background: linear-gradient(135deg, #1e3a8a 0%, #3b82f6 100%); padding: 30px 20px; text-align: center; color: #ffffff; }}
        .header h1 {{ margin: 0; font-size: 24px; font-weight: 700; }}
        .header p {{ margin: 5px 0 0 0; font-size: 14px; opacity: 0.9; }}
        .content {{ padding: 25px 20px; }}
        .section-title {{ font-size: 16px; font-weight: 700; color: #1e3a8a; border-bottom: 2px solid #e5e7eb; padding-bottom: 6px; margin-top: 25px; margin-bottom: 12px; text-transform: uppercase; letter-spacing: 0.5px; }}
        .card {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 15px; margin-bottom: 15px; }}
        .card-title {{ font-size: 14px; font-weight: 700; color: #334155; margin-top: 0; margin-bottom: 10px; border-bottom: 1px dashed #e2e8f0; padding-bottom: 4px; }}
        .kpi-label {{ font-size: 10px; color: #64748b; text-transform: uppercase; letter-spacing: 0.5px; }}
        .kpi-value {{ font-size: 15px; font-weight: 600; color: #0f172a; margin-top: 2px; }}
        .pos {{ color: #10b981; }}
        .neg {{ color: #ef4444; }}
        .neutral {{ color: #64748b; }}
        .ai-section {{ background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 10px; padding: 20px; margin-top: 30px; }}
        .ai-title {{ font-size: 15px; font-weight: 700; color: #15803d; margin-top: 0; margin-bottom: 10px; text-transform: uppercase; letter-spacing: 0.5px; }}
        .ai-content {{ font-size: 13.5px; line-height: 1.6; color: #1e293b; }}
        .footer {{ text-align: center; padding: 20px; font-size: 11px; color: #94a3b8; background: #f8fafc; border-top: 1px solid #e2e8f0; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>CoTrack</h1>
            <p>Resoconto Finanziario Settimanale AI</p>
        </div>
        <div class="content">
            {report_body_html}
            
            <div class="ai-section">
                <div class="ai-title">✨ Analisi Finanziaria AI</div>
                <div class="ai-content">{analisi_ai}</div>
            </div>
        </div>
        <div class="footer">
            Generato automaticamente da CoTrack. Non rispondere a questa email.
        </div>
    </div>
</body>
</html>
"""
            
            if app.config.get('SMTP_SERVER') and app.config.get('SMTP_USERNAME'):
                msg = MIMEMultipart()
                msg['From'] = app.config.get('MAIL_DEFAULT_SENDER') or app.config.get('SMTP_USERNAME')
                msg['To'] = email_destinatario
                msg['Subject'] = "Resoconto Settimanale AI - CoTrack"
                msg.attach(MIMEText(premium_report_html, 'html'))
                try:
                    server = smtplib.SMTP(app.config.get('SMTP_SERVER'), app.config.get('SMTP_PORT'))
                    server.starttls()
                    server.login(app.config.get('SMTP_USERNAME'), app.config.get('SMTP_PASSWORD'))
                    server.send_message(msg)
                    server.quit()
                except Exception as e:
                    print(f"Errore invio report a {email_destinatario}: {e}")
                    
        conn.close()

def send_annual_report_job(year=None):
    """Job programmabile per inviare il resoconto annuale consolidato via email (21 Gennaio alle 21:00, anno appena passato)."""
    with app.app_context():
        conn = get_db_connection()
        try:
            users = conn.execute("SELECT * FROM users").fetchall()
            # Spedito il 21 gennaio: il report copre l'anno appena passato.
            target_year = year or (datetime.now().year - 1)
            for user in users:
                user_id = user['id']
                # Verifica se l'utente ha impostato una mail personalizzata per il report annuale
                row_email = conn.execute(
                    "SELECT value FROM configurations WHERE key = ?",
                    (f"user_config:{user_id}:annual_report_email",)
                ).fetchone()
                custom_email = (row_email['value'] or '').strip() if row_email else ''
                email_dest = custom_email or user['username']
                if not email_dest or '@' not in email_dest:
                    continue
                try:
                    send_annual_report_email(conn, app.config, user_id, target_year, email_dest)
                    print(f"[ANNUAL REPORT] Resoconto {target_year} inviato a {email_dest}")
                except Exception as e:
                    print(f"[ANNUAL REPORT JOB] Errore per {email_dest}: {e}")
        finally:
            conn.close()

def send_daily_reminders():
    with app.app_context():
        smtp_server = app.config.get('SMTP_SERVER')
        smtp_port = app.config.get('SMTP_PORT')
        smtp_user = app.config.get('SMTP_USERNAME')
        smtp_pass = app.config.get('SMTP_PASSWORD')
        mittente = app.config.get('MAIL_DEFAULT_SENDER') or smtp_user
        
        if not smtp_server or not smtp_user or not smtp_pass:
            print("Credenziali SMTP mancanti per l'invio dei promemoria giornalieri.")
            return

        conn = get_db_connection()
        try:
            reminders = conn.execute('''
                SELECT r.*, v.brand, v.model, v.plate, v.odometer AS current_odometer, u.username, u.id AS user_id
                FROM vehicle_activities r
                JOIN vehicles v ON r.vehicleId = v.id
                JOIN garages g ON v.garage_id = g.id
                JOIN users u ON g.user_id = u.id
                WHERE r.type = 'reminder'
            ''').fetchall()
        except Exception as e:
            print(f"Errore durante il recupero dei promemoria dal database: {e}")
            conn.close()
            return
            
        today = datetime.today().date()
        user_reminders = {}
        
        for r in reminders:
            trigger_type = r['triggerType']
            is_recurring = r['isRecurring']
            effective_date_str = r['nextTargetDate'] if (is_recurring and r['nextTargetDate']) else r['targetDate']
            target_odometer = r['targetOdometer']
            current_odometer = r['current_odometer'] or 0
            
            status = None
            reasons = []
            
            # Date check
            days_left = None
            if trigger_type in ['date', 'both'] and effective_date_str:
                try:
                    exp_date = datetime.strptime(effective_date_str, "%Y-%m-%d").date()
                    days_left = (exp_date - today).days
                except Exception as ex:
                    print(f"Errore parsing data per promemoria {r['id']}: {ex}")
            
            # Odometer check
            km_left = None
            if trigger_type in ['odometer', 'both'] and target_odometer is not None:
                try:
                    km_left = float(target_odometer) - float(current_odometer)
                except Exception as ex:
                    print(f"Errore parsing contachilometri per promemoria {r['id']}: {ex}")
                    
            if trigger_type == 'date':
                if days_left is not None:
                    if days_left < 0:
                        status = 'expired'
                        reasons.append(f"scaduto il {effective_date_str} (da {abs(days_left)} giorni)")
                    elif 0 <= days_left <= 7:
                        status = 'expiring'
                        if days_left == 0:
                            reasons.append("scade oggi!")
                        else:
                            reasons.append(f"in scadenza il {effective_date_str} (tra {days_left} giorni)")
            elif trigger_type == 'odometer':
                if km_left is not None:
                    if km_left <= 0:
                        status = 'expired'
                        reasons.append(f"scaduto a {int(target_odometer):_} km (superato di {abs(int(km_left)):_} km)".replace('_', '.'))
                    elif 0 < km_left <= 500:
                        status = 'expiring'
                        reasons.append(f"in scadenza a {int(target_odometer):_} km (tra {int(km_left):_} km)".replace('_', '.'))
            elif trigger_type == 'both':
                is_date_expired = days_left is not None and days_left < 0
                is_odo_expired = km_left is not None and km_left <= 0
                is_date_expiring = days_left is not None and 0 <= days_left <= 7
                is_odo_expiring = km_left is not None and 0 < km_left <= 500
                
                if is_date_expired or is_odo_expired:
                    status = 'expired'
                    if is_date_expired:
                        reasons.append(f"scaduto il {effective_date_str} (da {abs(days_left)} giorni)")
                    if is_odo_expired:
                        reasons.append(f"scaduto a {int(target_odometer):_} km (superato di {abs(int(km_left)):_} km)".replace('_', '.'))
                elif is_date_expiring or is_odo_expiring:
                    status = 'expiring'
                    if is_date_expiring:
                        if days_left == 0:
                            reasons.append("scade oggi!")
                        else:
                            reasons.append(f"in scadenza il {effective_date_str} (tra {days_left} giorni)")
                    if is_odo_expiring:
                        reasons.append(f"in scadenza a {int(target_odometer):_} km (tra {int(km_left):_} km)".replace('_', '.'))
            
            if status:
                user_id = r['user_id']
                row_email = conn.execute(
                    "SELECT value FROM configurations WHERE key = ?",
                    (f"user_config:{user_id}:vehicle_reminders_email",)
                ).fetchone()
                custom_email = (row_email['value'] or '').strip() if row_email else ''
                email = custom_email or r['username']
                if not email or '@' not in email:
                    continue
                    
                if email not in user_reminders:
                    user_reminders[email] = []
                user_reminders[email].append({
                    'reminder': r,
                    'status': status,
                    'reasons': reasons
                })
        
        conn.close()
        
        # Invia le email
        for email, items in user_reminders.items():
            cards_html = []
            for item in items:
                r = item['reminder']
                status = item['status']
                reasons = " e ".join(item['reasons'])
                
                badge_class = "badge-expired" if status == "expired" else "badge-expiring"
                status_label = "Scaduto" if status == "expired" else "In Scadenza"
                card_class = "reminder-card expired" if status == "expired" else "reminder-card"
                
                vehicle_info = f"{r['brand']} {r['model']}"
                if r['plate']:
                    vehicle_info += f" ({r['plate']})"
                
                notes_html = f'<div class="reminder-info" style="margin-top: 8px; font-style: italic; color: #555;"><b>Note:</b> {r["notes"]}</div>' if r['notes'] else ''
                
                card_html = f"""
                <div class="{card_class}">
                    <span class="reminder-badge {badge_class}">{status_label}</span>
                    <div class="reminder-title">{r['description']}</div>
                    <div class="reminder-info"><b>Veicolo:</b> {vehicle_info}</div>
                    <div class="reminder-info"><b>Stato:</b> {reasons}</div>
                    {notes_html}
                </div>
                """
                cards_html.append(card_html)
                
            reminders_list_html = "\n".join(cards_html)
            
            email_body = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Avviso Promemoria Veicoli - CoTrack</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: #f4f5f6;
            margin: 0;
            padding: 0;
            color: #333333;
        }}
        .container {{
            max-width: 600px;
            margin: 20px auto;
            background-color: #ffffff;
            border-radius: 12px;
            overflow: hidden;
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.05);
            border: 1px solid #e1e4e6;
        }}
        .header {{
            background: linear-gradient(135deg, #673AB7, #512DA8);
            color: #ffffff;
            padding: 30px 20px;
            text-align: center;
        }}
        .header h1 {{
            margin: 0;
            font-size: 24px;
            font-weight: 700;
            letter-spacing: -0.5px;
        }}
        .header p {{
            margin: 5px 0 0;
            font-size: 14px;
            opacity: 0.9;
        }}
        .content {{
            padding: 30px 20px;
        }}
        .intro {{
            font-size: 16px;
            line-height: 1.5;
            margin-bottom: 25px;
            color: #555555;
        }}
        .reminder-card {{
            background-color: #faf9ff;
            border-left: 4px solid #673AB7;
            border-radius: 6px;
            padding: 15px;
            margin-bottom: 20px;
            box-shadow: 0 2px 6px rgba(103, 58, 183, 0.05);
        }}
        .reminder-card.expired {{
            background-color: #fff8f8;
            border-left-color: #d32f2f;
            box-shadow: 0 2px 6px rgba(211, 47, 47, 0.05);
        }}
        .reminder-title {{
            font-size: 16px;
            font-weight: 600;
            color: #1a1a1a;
            margin-bottom: 8px;
        }}
        .reminder-info {{
            font-size: 14px;
            color: #666666;
            margin: 4px 0;
        }}
        .reminder-badge {{
            display: inline-block;
            font-size: 11px;
            font-weight: 700;
            padding: 3px 8px;
            border-radius: 12px;
            text-transform: uppercase;
            margin-bottom: 8px;
        }}
        .badge-expired {{
            background-color: #ffebee;
            color: #c62828;
        }}
        .badge-expiring {{
            background-color: #fff3e0;
            color: #ef6c00;
        }}
        .footer {{
            background-color: #f8f9fa;
            padding: 20px;
            text-align: center;
            font-size: 12px;
            color: #888888;
            border-top: 1px solid #e1e4e6;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>CoTrack</h1>
            <p>Promemoria Veicoli in Scadenza</p>
        </div>
        <div class="content">
            <p class="intro">Ciao,</p>
            <p class="intro">Ecco il riepilogo giornaliero dei promemoria dei tuoi veicoli che sono scaduti o in scadenza:</p>
            
            {reminders_list_html}
            
            <p class="intro" style="margin-top: 30px;">Ti consigliamo di accedere a CoTrack per aggiornare le attività o completare le manutenzioni necessarie.</p>
        </div>
        <div class="footer">
            Generato automaticamente da CoTrack. Non rispondere a questa email.
        </div>
    </div>
</body>
</html>
"""
            msg = MIMEMultipart()
            msg['From'] = mittente
            msg['To'] = email
            msg['Subject'] = "Avviso Promemoria Veicoli - CoTrack"
            msg.attach(MIMEText(email_body, 'html'))
            
            try:
                server = smtplib.SMTP(smtp_server, smtp_port)
                server.starttls()
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
                server.quit()
                print(f"Email promemoria inviata con successo a {email}")
            except Exception as e:
                print(f"Errore durante l'invio dell'email promemoria a {email}: {e}")

def parse_investing_date(date_str):
    date_str = date_str.strip()
    m = re.match(r'(\d{1,2})[\./-](\d{1,2})[\./-](\d{4})', date_str)
    if m:
        day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return f"{year}-{month:02d}-{day:02d}"
    m = re.match(r'(\d{4})[-/\.](\d{1,2})[-/\.](\d{1,2})', date_str)
    if m:
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return f"{year}-{month:02d}-{day:02d}"
    months_map = {
        'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
        'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12,
        'gen': 1, 'mag': 5, 'giu': 6, 'lug': 7, 'ago': 8, 'set': 9,
        'ott': 10, 'dic': 12
    }
    clean_str = date_str.replace(',', ' ').lower()
    parts = clean_str.split()
    if len(parts) == 3:
        month_val = None
        day_val = None
        year_val = None
        for part in parts:
            if part.isdigit():
                val = int(part)
                if val > 1900:
                    year_val = val
                else:
                    day_val = val
            else:
                for m_name, m_num in months_map.items():
                    if part.startswith(m_name):
                        month_val = m_num
                        break
        if year_val and month_val and day_val:
            return f"{year_val}-{month_val:02d}-{day_val:02d}"
    return None

def parse_investing_price(price_str):
    price_str = price_str.strip()
    if not price_str:
        return 0.0
    if ',' in price_str and '.' in price_str:
        if price_str.index(',') > price_str.index('.'):
            price_str = price_str.replace('.', '').replace(',', '.')
        else:
            price_str = price_str.replace(',', '')
    elif ',' in price_str:
        if price_str.count(',') == 1:
            price_str = price_str.replace(',', '.')
        else:
            price_str = price_str.replace(',', '')
    try:
        return float(price_str)
    except ValueError:
        return 0.0

def find_historical_table(soup):
    tables = soup.find_all('table')
    for table in tables:
        headers = [th.get_text(strip=True).lower() for th in table.find_all('th')]
        if len(headers) >= 2:
            is_date = headers[0] in ['data', 'date', 'datum', 'date.']
            is_price = headers[1] in ['ultimo', 'price', 'close', 'ultimo val.', 'valore', 'schluß']
            if is_date and is_price:
                return table
    for table in tables:
        rows = table.find_all('tr')
        if len(rows) > 1:
            first_tds = [td.get_text(strip=True) for td in rows[1].find_all('td')]
            if len(first_tds) >= 2:
                if parse_investing_date(first_tds[0]):
                    return table
    return None

def scrape_and_save_prices(compartment_id, link):
    from scraping.scrape_engine import scrape_pension_fund_prices
    def get_conn():
        return get_db_connection()
    try:
        count = scrape_pension_fund_prices(compartment_id, link, get_conn)
        print(f"Scraped and saved {count} prices for compartment {compartment_id}")
        return count > 0
    except Exception as e:
        print(f"Exception in scrape_and_save_prices: {e}")
        return False

def update_pension_fund_prices_job():
    print("Running scheduled pension fund prices update job...")
    conn = get_db_connection()
    comps = conn.execute("SELECT id, investing_link FROM pension_fund_compartments WHERE investing_link IS NOT NULL AND investing_link != ''").fetchall()
    conn.close()
    for comp in comps:
        print(f"Updating prices for compartment {comp['id']} from {comp['investing_link']}...")
        scrape_and_save_prices(comp['id'], comp['investing_link'])

def sync_budgetbakers_monthly_job():
    print("[SCHEDULER] Running scheduled BudgetBakers monthly sync job (20th of the month)...")
    conn = get_db_connection()
    try:
        users = conn.execute("SELECT id, username FROM users").fetchall()
        for user in users:
            uid = user['id']
            if budgetbakers_service.is_configured(user_id=uid, conn=conn):
                wallets = conn.execute("SELECT id, name FROM wallets WHERE user_id = ? ORDER BY id ASC", (uid,)).fetchall()
                for wallet in wallets:
                    try:
                        res = budgetbakers_service.sync_wallet(conn, wallet_id=wallet['id'], user_id=uid)
                        print(f"[SCHEDULER] BudgetBakers sync for user {user['username']} (wallet {wallet['id']} - {wallet['name']}): {res}")
                    except Exception as e:
                        print(f"[SCHEDULER] Error syncing BudgetBakers for user {user['username']} wallet {wallet['id']}: {e}")
    except Exception as e:
        print(f"[SCHEDULER] Exception in sync_budgetbakers_monthly_job: {e}")
    finally:
        conn.close()

def send_recall_alert_email(email_destinatario, vehicle, recall_details):
    with app.app_context():
        smtp_server = app.config.get('SMTP_SERVER')
        smtp_port = app.config.get('SMTP_PORT')
        smtp_user = app.config.get('SMTP_USERNAME')
        smtp_pass = app.config.get('SMTP_PASSWORD')
        mittente = app.config.get('MAIL_DEFAULT_SENDER') or smtp_user
        
        if not smtp_server or not smtp_user or not smtp_pass:
            print(f"[RECALL ALERT] Credenziali SMTP non configurate. Notifica non inviata a {email_destinatario}")
            return False

        brand = vehicle.get('brand', '')
        model = vehicle.get('model', '')
        plate = vehicle.get('plate', '')
        vin = vehicle.get('vin', '')
        
        veh_str = f"{brand} {model}".strip()
        if plate:
            veh_str += f" ({plate})"
            
        subject = f"⚠️ Richiamo Veicolo Rilevato: {veh_str} - CoTrack"
        check_date = datetime.now().strftime('%d/%m/%Y %H:%M')
        
        portal_link = "https://recall.skoda-auto.com/it-it" if ("skoda" in brand.lower() or "škoda" in brand.lower() or (vin and vin.startswith("TMB"))) else ""
        
        email_body = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Avviso Campagna di Richiamo - CoTrack</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: #f4f5f6;
            margin: 0;
            padding: 0;
            color: #333333;
        }}
        .container {{
            max-width: 600px;
            margin: 20px auto;
            background-color: #ffffff;
            border-radius: 12px;
            overflow: hidden;
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08);
            border: 1px solid #e1e4e6;
        }}
        .header {{
            background: linear-gradient(135deg, #d32f2f, #b71c1c);
            color: #ffffff;
            padding: 30px 20px;
            text-align: center;
        }}
        .header h1 {{
            margin: 0;
            font-size: 22px;
            font-weight: 700;
        }}
        .header p {{
            margin: 6px 0 0;
            font-size: 14px;
            opacity: 0.95;
        }}
        .content {{
            padding: 30px 25px;
        }}
        .alert-box {{
            background-color: #fff8f8;
            border-left: 4px solid #d32f2f;
            border-radius: 6px;
            padding: 16px 20px;
            margin-bottom: 24px;
        }}
        .alert-title {{
            font-size: 16px;
            font-weight: 700;
            color: #c62828;
            margin-bottom: 8px;
        }}
        .info-table {{
            width: 100%;
            border-collapse: collapse;
            margin: 20px 0;
            background: #fafafa;
            border-radius: 8px;
            overflow: hidden;
            border: 1px solid #eeeeee;
        }}
        .info-table td {{
            padding: 10px 15px;
            font-size: 14px;
            border-bottom: 1px solid #eeeeee;
        }}
        .info-table td.label {{
            font-weight: 600;
            color: #555555;
            width: 35%;
        }}
        .info-table td.val {{
            color: #111111;
        }}
        .btn {{
            display: inline-block;
            background: #d32f2f;
            color: #ffffff !important;
            text-decoration: none;
            padding: 12px 24px;
            border-radius: 6px;
            font-weight: 600;
            font-size: 14px;
            margin-top: 15px;
        }}
        .footer {{
            background-color: #f8f9fa;
            padding: 20px;
            text-align: center;
            font-size: 12px;
            color: #888888;
            border-top: 1px solid #e1e4e6;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>⚠️ Campagna di Richiamo Rilevata</h1>
            <p>Controllo di sicurezza veicoli CoTrack</p>
        </div>
        <div class="content">
            <p>Gentile utente,</p>
            <p>Il controllo di sicurezza di CoTrack ha rilevato che il tuo veicolo <strong>{veh_str}</strong> risulta interessato da una <strong>campagna di richiamo aperta</strong> da parte del costruttore.</p>
            
            <div class="alert-box">
                <div class="alert-title">Esito Verifica</div>
                <p style="margin: 0; color: #333; line-height: 1.5;">{recall_details}</p>
            </div>
            
            <table class="info-table">
                <tr>
                    <td class="label">Veicolo</td>
                    <td class="val">{brand} {model}</td>
                </tr>
                {f'<tr><td class="label">Targa</td><td class="val">{plate}</td></tr>' if plate else ''}
                <tr>
                    <td class="label">Numero Telaio (VIN)</td>
                    <td class="val" style="font-family: monospace; font-size: 14px; font-weight: bold;">{vin}</td>
                </tr>
                <tr>
                    <td class="label">Data Verifica</td>
                    <td class="val">{check_date}</td>
                </tr>
            </table>
            
            <p style="font-size: 14px; line-height: 1.5; color: #444;">
                Ti invitiamo a contattare al più presto un <strong>centro assistenza o concessionaria autorizzata {brand}</strong> per effettuare gratuitamente gli interventi previsti dal costruttore e viaggiare in sicurezza.
            </p>
            
            {f'<div style="text-align: center; margin-top: 25px;"><a href="{portal_link}" class="btn" target="_blank">Apri Portale Richiami Ufficiale</a></div>' if portal_link else ''}
        </div>
        <div class="footer">
            Generato automaticamente da CoTrack. Questa email è stata inviata per il monitoraggio dei veicoli registrati nel tuo Garage.
        </div>
    </div>
</body>
</html>
"""
        msg = MIMEMultipart()
        msg['From'] = mittente
        msg['To'] = email_destinatario
        msg['Subject'] = subject
        msg.attach(MIMEText(email_body, 'html'))
        
        try:
            server = smtplib.SMTP(smtp_server, smtp_port)
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
            server.quit()
            print(f"[RECALL ALERT] Email inviata con successo a {email_destinatario} per telaio {vin}")
            return True
        except Exception as e:
            print(f"[RECALL ALERT] Errore invio email a {email_destinatario}: {e}")
            return False

def check_vehicle_recalls_monthly_job():
    print("[SCHEDULER] Running monthly vehicle recall check job (1st of the month)...")
    with app.app_context():
        conn = get_db_connection()
        try:
            vehicles = conn.execute('''
                SELECT v.id, v.brand, v.model, v.plate, v.vin, v.recall_status, v.recall_details, v.last_recall_check,
                       u.username AS user_email, u.id AS user_id
                FROM vehicles v
                JOIN garages g ON v.garage_id = g.id
                JOIN users u ON g.user_id = u.id
                WHERE v.archived = 0 AND v.vin IS NOT NULL AND TRIM(v.vin) != ''
            ''').fetchall()
            
            for v in vehicles:
                brand = v['brand']
                vin = v['vin']
                try:
                    res = check_vin_recall(brand, vin)
                    now_str = datetime.now().isoformat()
                    status = res.get('status')
                    details = res.get('details', '')
                    
                    conn.execute('''
                        UPDATE vehicles
                        SET recall_status = ?, recall_details = ?, last_recall_check = ?
                        WHERE id = ?
                    ''', (status, details, now_str, v['id']))
                    conn.commit()
                    
                    print(f"[SCHEDULER] Recall check for {brand} {v['model']} ({vin}): {status}")
                    
                    # If recall found, send alert email
                    if res.get('has_recall') or status == 'found':
                        user_id = v['user_id']
                        row_email = conn.execute(
                            "SELECT value FROM configurations WHERE key = ?",
                            (f"user_config:{user_id}:vehicle_recalls_email",)
                        ).fetchone()
                        custom_email = (row_email['value'] or '').strip() if row_email else ''
                        user_email = custom_email or v['user_email']
                        if user_email and '@' in user_email:
                            send_recall_alert_email(user_email, dict(v), details)
                            
                except Exception as e:
                    print(f"[SCHEDULER] Error checking recall for vehicle {v['id']} ({brand} - {vin}): {e}")
        except Exception as e:
            print(f"[SCHEDULER] Exception in check_vehicle_recalls_monthly_job: {e}")
        finally:
            conn.close()

scheduler = BackgroundScheduler()
# Report settimanale AI disattivato di default (abilitabile con WEEKLY_AI_REPORT_ENABLED=true nel .env)
if app.config.get('WEEKLY_AI_REPORT_ENABLED', False):
    scheduler.add_job(func=send_weekly_report, trigger="cron", day_of_week='mon', hour=9, minute=0)
scheduler.add_job(func=send_daily_reminders, trigger="cron", hour=8, minute=0)
scheduler.add_job(func=update_pension_fund_prices_job, trigger="cron", day=10, hour=2, minute=0)
scheduler.add_job(func=sync_budgetbakers_monthly_job, trigger="cron", day=20, hour=6, minute=0)
scheduler.add_job(func=check_vehicle_recalls_monthly_job, trigger="cron", day=1, hour=4, minute=0)
scheduler.add_job(func=send_annual_report_job, trigger="cron", month=1, day=21, hour=21, minute=0, id='job_annual_report')
scheduler.start()
atexit.register(lambda: scheduler.shutdown())

# --- 2. ROTTE BASE (HTML e CRUD Transazioni) ---
@app.route('/')
def index():
    return render_template('index.html')

# --- 1.5 AUTENTICAZIONE E PORTAFOGLI ---
@app.route('/api/auth/login', methods=['POST'])
@limiter.limit("5 per minute")
def login():
    data = request.json or {}
    username = (data.get('username') or '').strip().lower()
    password = data.get('password')
    conn = get_db_connection()
    user = conn.execute("SELECT * FROM users WHERE LOWER(username) = ?", (username,)).fetchone()
    conn.close()
    
    if user and password and check_password_hash(user['password_hash'], password):
        session['user_id'] = user['id']
        session['username'] = user['username']
        return jsonify({"messaggio": _("Login successful")}), 200
    return jsonify({"errore": _("Invalid credentials")}), 401

def invia_email_benvenuto(destinatario):
    smtp_server = app.config.get('SMTP_SERVER')
    smtp_port = app.config.get('SMTP_PORT')
    smtp_user = app.config.get('SMTP_USERNAME')
    smtp_pass = app.config.get('SMTP_PASSWORD')
    mittente = app.config.get('MAIL_DEFAULT_SENDER') or smtp_user
    if not smtp_server or not smtp_user or not smtp_pass:
        print("Credenziali SMTP mancanti. Email non inviata.")
        return

    msg = MIMEMultipart()
    msg['From'] = mittente
    msg['To'] = destinatario
    msg['Subject'] = "Benvenuto in CoTrack!"
    corpo = f"<h3>Ciao {destinatario},</h3><p>La tua registrazione è andata a buon fine. Inizia subito a tracciare i tuoi investimenti!</p>"
    msg.attach(MIMEText(corpo, 'html'))

    try:
        server = smtplib.SMTP(smtp_server, smtp_port)
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)
        server.quit()
        print(f"Email di benvenuto inviata con successo a {destinatario}")
    except Exception as e:
        print(f"Errore durante l'invio dell'email a {destinatario}: {e}")

@app.route('/api/auth/register', methods=['POST'])
@limiter.limit("5 per minute")
def register():
    data = request.json or {}
    conn = get_db_connection()
    try:
        username = (data.get('username') or '').strip().lower()
        password = data.get('password')
        if not username or '@' not in username:
            return jsonify({"errore": _("Username must be a valid email address")}), 400
        if not password:
            return jsonify({"errore": _("Missing data")}), 400
            
        conn.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", 
                     (username, generate_password_hash(password)))
        conn.commit()
        
        # Invia l'email in background se SMTP è configurato
        if app.config.get('SMTP_SERVER') and app.config.get('SMTP_USERNAME'):
            threading.Thread(target=invia_email_benvenuto, args=(username,)).start()
            
        return jsonify({"messaggio": _("Registration completed")}), 201
    except sqlite3.IntegrityError:
        # Mitigazione User Enumeration: non rivelare se l'utente esiste già
        return jsonify({"messaggio": _("Registration completed")}), 201
    finally:
        conn.close()

@app.route('/api/auth/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({"messaggio": _("Logout successful")}), 200

def invia_email_reset(destinatario, reset_link):
    smtp_server = app.config.get('SMTP_SERVER')
    smtp_port = app.config.get('SMTP_PORT')
    smtp_user = app.config.get('SMTP_USERNAME')
    smtp_pass = app.config.get('SMTP_PASSWORD')
    mittente = app.config.get('MAIL_DEFAULT_SENDER') or smtp_user
    if not smtp_server or not smtp_user or not smtp_pass:
        print("Credenziali SMTP mancanti. Email reset non inviata.")
        return

    msg = MIMEMultipart()
    msg['From'] = mittente
    msg['To'] = destinatario
    msg['Subject'] = "Reset Password - CoTrack"
    corpo = f"<h3>Ciao {destinatario},</h3><p>Hai richiesto il reset della tua password.</p><p>Clicca sul seguente link per impostarne una nuova (il link scadrà in 1 ora):</p><p><a href='{reset_link}'>{reset_link}</a></p><p>Se non sei stato tu a richiederlo, puoi ignorare questa email.</p>"
    msg.attach(MIMEText(corpo, 'html'))

    try:
        server = smtplib.SMTP(smtp_server, smtp_port)
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)
        server.quit()
        print(f"Email di reset inviata con successo a {destinatario}")
    except Exception as e:
        print(f"Errore durante l'invio dell'email di reset a {destinatario}: {e}")

@app.route('/api/auth/forgot_password', methods=['POST'])
@limiter.limit("3 per minute")
def forgot_password():
    email = (request.json.get('username') or '').strip().lower()
    if not email or '@' not in email:
        return jsonify({"errore": _("Valid email required")}), 400
        
    conn = get_db_connection()
    user = conn.execute("SELECT id FROM users WHERE LOWER(username) = ?", (email,)).fetchone()
    if user:
        token = secrets.token_urlsafe(32)
        scadenza = (datetime.now() + timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S')
        conn.execute("INSERT INTO password_resets (token, user_id, expires_at) VALUES (?, ?, ?)", (token, user['id'], scadenza))
        conn.commit()
        reset_link = f"{request.host_url.rstrip('/')}/?reset_token={token}"
        if app.config.get('SMTP_SERVER') and app.config.get('SMTP_USERNAME'):
            threading.Thread(target=invia_email_reset, args=(email, reset_link)).start()
    conn.close()
    return jsonify({"messaggio": _("If the email exists, a reset link has been sent.")}), 200

@app.route('/api/auth/reset_password', methods=['POST'])
@limiter.limit("5 per minute")
def reset_password():
    data = request.json or {}
    token, new_password = data.get('token'), data.get('password')
    if not token or not new_password: return jsonify({"errore": _("Missing data")}), 400
    conn = get_db_connection()
    reset_entry = conn.execute("SELECT user_id, expires_at FROM password_resets WHERE token = ?", (token,)).fetchone()
    if not reset_entry or datetime.now() > datetime.strptime(reset_entry['expires_at'], '%Y-%m-%d %H:%M:%S'):
        conn.close()
        return jsonify({"errore": _("Invalid or expired token")}), 400
    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(new_password), reset_entry['user_id']))
    conn.execute("DELETE FROM password_resets WHERE user_id = ?", (reset_entry['user_id'],))
    conn.commit()
    conn.close()
    return jsonify({"messaggio": _("Password updated successfully")}), 200

@app.route('/api/auth/me', methods=['GET'])
def me():
    if 'user_id' in session:
        return jsonify({"username": session['username'], "id": session['user_id']})
    return jsonify({"errore": _("Not authenticated")}), 401

@app.route('/api/set_language', methods=['POST'])
def set_language():
    lang = request.json.get('language')
    if lang in app.config['BABEL_SUPPORTED_LOCALES']:
        session['language'] = lang
        return jsonify({"messaggio": "Language updated"}), 200
    return jsonify({"errore": "Invalid language"}), 400

@app.route('/api/resolve_ticker', methods=['GET'])
def resolve_ticker_api():
    """Risolve un ISIN nel ticker Yahoo Finance corrispondente.
    Query params: isin (required), exchange (optional, es. '.MI', '.AS', '.L')
    """
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    isin = request.args.get('isin', '').strip().upper()
    exchange = request.args.get('exchange', None)
    if not isin:
        return jsonify({"errore": "ISIN mancante"}), 400
    ticker = resolve_ticker_from_isin(isin, preferred_exchange=exchange)
    return jsonify({"isin": isin, "ticker": ticker})

@app.route('/api/settings/exchange', methods=['GET', 'POST'])
def settings_exchange():
    """Legge o salva l'exchange di default per la risoluzione ISIN."""
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    if request.method == 'POST':
        exchange = request.json.get('exchange', '.MI').strip().upper()
        if not re.match(r'^\.[A-Z]{1,4}$', exchange):
            conn.close()
            return jsonify({"errore": "Formato exchange non valido (es. .MI, .AS, .L)"}), 400
        conn.execute(
            "INSERT OR REPLACE INTO configurations (key, value) VALUES ('default_exchange', ?)",
            (exchange,)
        )
        conn.commit()
        conn.close()
        global _ticker_resolve_cache
        _ticker_resolve_cache = {}
        return jsonify({"messaggio": f"Exchange aggiornato a {exchange}", "exchange": exchange})
    else:
        row = conn.execute("SELECT value FROM configurations WHERE key = 'default_exchange'").fetchone()
        conn.close()
        return jsonify({"exchange": row['value'] if row and row['value'] else '.MI'})

@app.route('/api/settings/tabs', methods=['GET', 'POST'])
def settings_tabs():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    user_id = session['user_id']
    conn = get_db_connection()
    tabs_keys = [
        'tab_investimenti_active', 'tab_wallet_active', 'tab_bollette_active',
        'tab_veicoli_active', 'tab_prestiti_active', 'tab_stipendi_active', 'tab_fondopensione_active',
        'tab_partitaiva_active', 'tab_panoramica_active'
    ]
    if request.method == 'POST':
        data = request.json or {}
        for key in tabs_keys:
            if key in data:
                val = 'true' if data[key] else 'false'
                conn.execute(
                    "INSERT OR REPLACE INTO configurations (key, value) VALUES (?, ?)",
                    (f"user_config:{user_id}:{key}", val)
                )
        conn.commit()
        conn.close()
        return jsonify({"messaggio": _("Settings updated successfully")})
    else:
        res = {}
        for key in tabs_keys:
            row = conn.execute(
                "SELECT value FROM configurations WHERE key = ?", 
                (f"user_config:{user_id}:{key}",)
            ).fetchone()
            res[key] = (row['value'] == 'true') if row else True
        conn.close()
        return jsonify(res)

@app.route('/api/settings/notifications', methods=['GET', 'POST'])
def settings_notifications():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    user_id = session['user_id']
    conn = get_db_connection()
    keys = ['annual_report_email', 'vehicle_reminders_email', 'vehicle_recalls_email']
    if request.method == 'POST':
        data = request.json or {}
        for key in keys:
            if key in data:
                val = (data[key] or '').strip().lower()
                if val and ('@' not in val or '.' not in val):
                    conn.close()
                    return jsonify({"errore": _("Invalid email address format")}), 400
                conn.execute(
                    "INSERT OR REPLACE INTO configurations (key, value) VALUES (?, ?)",
                    (f"user_config:{user_id}:{key}", val)
                )
        conn.commit()
        conn.close()
        return jsonify({"success": True, "messaggio": _("Email notification settings updated successfully")})
    else:
        user = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
        default_email = user['username'] if user else ''
        res = {'default_email': default_email}
        for key in keys:
            row = conn.execute(
                "SELECT value FROM configurations WHERE key = ?", 
                (f"user_config:{user_id}:{key}",)
            ).fetchone()
            res[key] = row['value'] if row and row['value'] else ''
        conn.close()
        return jsonify(res)

def get_available_ai_providers():
    """Restituisce i provider AI le cui API key sono configurate nel .env."""
    providers = []
    gemini_key = (app.config.get('GEMINI_API_KEY') or os.environ.get('GEMINI_API_KEY') or '').strip()
    openrouter_key = (app.config.get('OPENROUTER_API_KEY') or os.environ.get('OPENROUTER_API_KEY') or '').strip()

    if gemini_key:
        providers.append({
            'id': 'gemini',
            'name': 'Google Gemini',
            'model': app.config.get('GEMINI_MODEL_PRIMARY', 'gemini-4-hydrogen'),
            'description': f"Google AI Studio ({app.config.get('GEMINI_MODEL_PRIMARY', 'gemini-4-hydrogen')})"
        })
    if openrouter_key:
        providers.append({
            'id': 'openrouter',
            'name': 'OpenRouter',
            'model': app.config.get('OPENROUTER_MODEL', 'google/gemini-2.5-flash'),
            'description': f"OpenRouter ({app.config.get('OPENROUTER_MODEL', 'google/gemini-2.5-flash')})"
        })
    return providers

def get_active_ai_provider(user_id=None):
    """
    Risolve il provider AI attivo per l'utente (o globale):
    1. Preferenza utente nel DB (configurations: user_config:{user_id}:ai_provider)
    2. Preferenza globale nel DB (configurations: ai_provider)
    3. Variabile d'ambiente AI_PROVIDER
    4. Auto-detection basata sui provider effettivamente disponibili.
    """
    available = get_available_ai_providers()
    available_ids = [p['id'] for p in available]
    if not available_ids:
        return None

    chosen = None
    conn = None
    try:
        conn = get_db_connection()
        if user_id:
            row = conn.execute(
                "SELECT value FROM configurations WHERE key = ?",
                (f"user_config:{user_id}:ai_provider",)
            ).fetchone()
            if row and row['value']:
                chosen = row['value'].strip().lower()
        if not chosen:
            row = conn.execute("SELECT value FROM configurations WHERE key = 'ai_provider'").fetchone()
            if row and row['value']:
                chosen = row['value'].strip().lower()
    except Exception as e:
        print(f"Errore lettura configurazione ai_provider dal DB: {e}")
    finally:
        if conn:
            conn.close()

    if not chosen:
        chosen = (app.config.get('AI_PROVIDER') or 'gemini').strip().lower()

    if chosen in available_ids:
        return chosen
    return available_ids[0]

@app.route('/api/settings/ai_provider', methods=['GET', 'POST'])
def settings_ai_provider():
    """Gestisce il provider AI selezionato dall'utente nelle impostazioni."""
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    user_id = session['user_id']
    available = get_available_ai_providers()
    available_ids = [p['id'] for p in available]

    if request.method == 'POST':
        data = request.json or {}
        req_provider = (data.get('provider') or '').strip().lower()
        if req_provider not in available_ids:
            return jsonify({
                "errore": _("Selected AI provider is not available or its API key is not configured.")
            }), 400

        conn = get_db_connection()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO configurations (key, value) VALUES (?, ?)",
                (f"user_config:{user_id}:ai_provider", req_provider)
            )
            conn.commit()
        finally:
            conn.close()

        return jsonify({
            "success": True,
            "messaggio": _("AI Provider updated successfully"),
            "current_provider": req_provider
        })
    else:
        current = get_active_ai_provider(user_id)
        return jsonify({
            "current_provider": current,
            "available_providers": available
        })

def build_ai_tab_context(conn, user_id, tab):
    """
    Raccoglie i dati pertinenti per l'utente loggato in base al tab selezionato.
    Formatta le informazioni in testo compatto e strutturato ad alto segnale per l'AI.
    """
    today = datetime.today()
    today_str = today.strftime('%Y-%m-%d')
    curr_month_str = today.strftime('%Y-%m')
    first_of_curr_month = today.replace(day=1)
    last_of_prev_month = first_of_curr_month - timedelta(days=1)
    prev_month_str = last_of_prev_month.strftime('%Y-%m')
    curr_year = today.year
    prev_year = today.year - 1

    tab_norm = (tab or '').lower().strip()
    if tab_norm in ('investimenti', 'investments'):
        tab_key = 'investments'
    elif tab_norm in ('wallet', 'entrate_uscite', 'transazioni'):
        tab_key = 'wallet'
    elif tab_norm in ('bollette', 'bills', 'energia'):
        tab_key = 'bills'
    elif tab_norm in ('veicoli', 'vehicles', 'garage'):
        tab_key = 'vehicles'
    elif tab_norm in ('prestiti', 'loans', 'mutui', 'debiti'):
        tab_key = 'loans'
    elif tab_norm in ('stipendi', 'salaries', 'retribuzioni'):
        tab_key = 'salaries'
    elif tab_norm in ('fondopensione', 'pension', 'pensione'):
        tab_key = 'pension'
    elif tab_norm in ('partitaiva', 'piva', 'partita_iva', 'vat'):
        tab_key = 'piva'
    else:
        tab_key = 'all'

    sections = [
        f"CALENDARIO & DATE DI RIFERIMENTO:\n"
        f"- Data odierna: {today_str}\n"
        f"- Mese corrente: {curr_month_str}\n"
        f"- Mese precedente (lo scorso mese): {prev_month_str}\n"
        f"- Anno corrente: {curr_year}, Anno precedente: {prev_year}\n"
    ]

    # --- VEICOLI ---
    if tab_key in ('vehicles', 'all'):
        garages = conn.execute("SELECT id, name FROM garages WHERE user_id = ?", (user_id,)).fetchall()
        garage_ids = [g['id'] for g in garages]
        if garage_ids:
            placeholders = ','.join('?' for _ in garage_ids)
            vehicles = conn.execute(
                f"SELECT id, brand, model, plate, fuel, year, odometer FROM vehicles WHERE garage_id IN ({placeholders}) AND (archived = 0 OR archived IS NULL)",
                garage_ids
            ).fetchall()
            v_map = {v['id']: f"{v['brand']} {v['model']} ({v['plate'] or 'senza targa'})" for v in vehicles}
            
            v_text = ["=== DATI SEZIONE VEICOLI ==="]
            v_text.append(f"Parco veicoli attivi ({len(vehicles)}):")
            for v in vehicles:
                v_text.append(f"• {v['brand']} {v['model']} - Targa: {v['plate'] or 'N/D'}, Alim: {v['fuel'] or 'N/D'}, Anno: {v['year'] or 'N/D'}, Km attuali: {v['odometer'] or 0:,.0f}")
            
            if vehicles:
                v_ids = [v['id'] for v in vehicles]
                v_placeholders = ','.join('?' for _ in v_ids)
                
                acts = conn.execute(
                    f"SELECT vehicleId, type, date, totalCost, totalCost2, totalCost3, cost, amount, category, description, notes, odometer "
                    f"FROM vehicle_activities WHERE vehicleId IN ({v_placeholders}) ORDER BY date DESC",
                    v_ids
                ).fetchall()
                
                monthly_costs = {}
                monthly_totals = {}
                recent_acts = []
                reminders = []
                
                for a in acts:
                    d_raw = a['date'] or ''
                    d_str = d_raw.split(' ')[0].split('T')[0] if d_raw else ''
                    m_str = d_str[:7] if len(d_str) >= 7 else ''
                    a_type = a['type'] or ''
                    
                    cost = 0.0
                    if a_type == 'refuel':
                        cost = (a['totalCost'] or 0.0) + (a['totalCost2'] or 0.0) + (a['totalCost3'] or 0.0)
                    else:
                        cost = float(a['cost'] or a['totalCost'] or a['amount'] or 0.0)
                        
                    v_name = v_map.get(a['vehicleId'], a['vehicleId'])
                    
                    if a_type == 'reminder':
                        if len(reminders) < 10:
                            reminders.append(f"• Promemoria: {v_name} - {a['category'] or a['description'] or a['notes']} (Data/Scadenza: {d_str})")
                        continue
                        
                    if m_str:
                        key = (m_str, v_name)
                        if key not in monthly_costs:
                            monthly_costs[key] = {'fuel': 0.0, 'service': 0.0, 'expense': 0.0, 'total': 0.0}
                        if a_type == 'refuel': monthly_costs[key]['fuel'] += cost
                        elif a_type == 'service': monthly_costs[key]['service'] += cost
                        else: monthly_costs[key]['expense'] += cost
                        monthly_costs[key]['total'] += cost
                        monthly_totals[m_str] = monthly_totals.get(m_str, 0.0) + cost
                        
                    if len(recent_acts) < 25:
                        desc = a['description'] or a['category'] or a['notes'] or a_type
                        recent_acts.append(f"• {d_str}: {v_name} | {a_type.upper()} | {desc} | {cost:,.2f} €")
                        
                v_text.append("\nRiepilogo Spese Mensili Veicoli (tutti i mesi registrati):")
                v_text.append("mese | totale | carburante | tagliandi/manutenzione | altro")
                month_type_totals = {}
                for (month, _v_name), val in monthly_costs.items():
                    agg = month_type_totals.setdefault(month, {'total': 0.0, 'fuel': 0.0, 'service': 0.0, 'expense': 0.0})
                    agg['total'] += val['total']
                    agg['fuel'] += val['fuel']
                    agg['service'] += val['service']
                    agg['expense'] += val['expense']
                for month in sorted(month_type_totals.keys()):
                    agg = month_type_totals[month]
                    v_text.append(f"{month} | {agg['total']:,.2f} € | {agg['fuel']:,.2f} € | {agg['service']:,.2f} € | {agg['expense']:,.2f} €")

                if reminders:
                    v_text.append("\nPromemoria e Scadenze Veicoli:")
                    v_text.extend(reminders)
                    
                if recent_acts:
                    v_text.append("\nUltime attività registrate nei veicoli:")
                    v_text.extend(recent_acts[:15])

            sections.append('\n'.join(v_text))

    # --- WALLET (ENTRATE / USCITE) ---
    if tab_key in ('wallet', 'all'):
        wallets = conn.execute("SELECT id, name FROM wallets WHERE user_id = ?", (user_id,)).fetchall()
        w_ids = [w['id'] for w in wallets]
        if w_ids:
            w_text = ["=== DATI SEZIONE WALLET (ENTRATE / USCITE) ==="]
            placeholders = ','.join('?' for _ in w_ids)
            balances = {}
            for row in conn.execute(
                f"SELECT account, SUM(amount) AS movimenti FROM wallet_transactions "
                f"WHERE wallet_id IN ({placeholders}) GROUP BY account",
                w_ids
            ).fetchall():
                balances[row['account']] = {
                    'initial': 0.0, 'movimenti': row['movimenti'] or 0.0, 'excluded': 0
                }
            for row in conn.execute(
                f"SELECT account, COALESCE(initial_balance, 0) AS initial_balance, COALESCE(excluded, 0) AS excluded "
                f"FROM wallet_account_config WHERE wallet_id IN ({placeholders})",
                w_ids
            ).fetchall():
                entry = balances.setdefault(row['account'], {'initial': 0.0, 'movimenti': 0.0, 'excluded': 0})
                entry['initial'] = row['initial_balance'] or 0.0
                entry['excluded'] = row['excluded'] or 0
            if balances:
                w_text.append("Saldi Conti Wallet (saldo iniziale + movimenti registrati):")
                total_included = 0.0
                for account, b in sorted(
                    balances.items(),
                    key=lambda kv: kv[1]['initial'] + kv[1]['movimenti'],
                    reverse=True
                ):
                    saldo = b['initial'] + b['movimenti']
                    if b['excluded']:
                        w_text.append(f"• {account}: {saldo:,.2f} € (escluso dal totale)")
                    else:
                        total_included += saldo
                        w_text.append(f"• {account}: {saldo:,.2f} €")
                w_text.append(f"Totale conti (esclusi i conti marcati come esclusi): {total_included:,.2f} €")
                    
            monthly_wf = conn.execute(
                f"SELECT SUBSTR(date, 1, 7) as m, type, SUM(amount) as tot FROM wallet_transactions WHERE wallet_id IN ({placeholders}) GROUP BY m, type ORDER BY m DESC",
                w_ids
            ).fetchall()
            wf_summary = {}
            for row in monthly_wf:
                m = row['m']
                if not m: continue
                if m not in wf_summary:
                    wf_summary[m] = {'income': 0.0, 'expense': 0.0}
                t = (row['type'] or '').upper()
                if t in ('INCOME', 'ENTRATA'): wf_summary[m]['income'] += row['tot']
                elif t in ('EXPENSE', 'USCITA'): wf_summary[m]['expense'] += abs(row['tot'])
                
            w_text.append("\nFlussi di Cassa Mensili (tutti i mesi registrati: Entrate, Uscite, Risparmio):")
            for m in sorted(wf_summary.keys()):
                inc = wf_summary[m]['income']
                exp = wf_summary[m]['expense']
                net = inc - exp
                w_text.append(f"{m} | {inc:,.2f} € | {exp:,.2f} € | {net:,.2f} €")
                
            top_cats = conn.execute(
                f"SELECT SUBSTR(date, 1, 7) as m, category, SUM(ABS(amount)) as tot "
                f"FROM wallet_transactions WHERE wallet_id IN ({placeholders}) AND UPPER(type) = 'EXPENSE' AND (SUBSTR(date, 1, 7) = ? OR SUBSTR(date, 1, 7) = ?) "
                f"GROUP BY m, category ORDER BY m DESC, tot DESC",
                (*w_ids, curr_month_str, prev_month_str)
            ).fetchall()
            if top_cats:
                w_text.append("\nSpese per Categoria (Mese Corrente e Mese Precedente):")
                current_m = None
                for c in top_cats:
                    if c['m'] != current_m:
                        current_m = c['m']
                        w_text.append(f"  * Dettaglio Categorie Mese {current_m}:")
                    w_text.append(f"      - {c['category'] or 'Altro'}: {c['tot']:,.2f} €")
                    
            recent_wtx = conn.execute(
                f"SELECT date, account, category, amount, type, note FROM wallet_transactions WHERE wallet_id IN ({placeholders}) ORDER BY date DESC LIMIT 20",
                w_ids
            ).fetchall()
            if recent_wtx:
                w_text.append("\nUltime transazioni registrate:")
                for tx in recent_wtx[:15]:
                    w_text.append(f"• {tx['date']}: {tx['type']} {tx['amount']:,.2f} € | {tx['account']} | {tx['category']} | {tx['note'] or ''}")

            sections.append('\n'.join(w_text))

    # --- BOLLETTE & ENERGIA ---
    if tab_key in ('bills', 'all'):
        profiles = conn.execute("SELECT id, name FROM bills_profiles WHERE user_id = ?", (user_id,)).fetchall()
        p_ids = [p['id'] for p in profiles]
        if p_ids:
            b_text = ["=== DATI SEZIONE BOLLETTE ED ENERGIA ==="]
            placeholders = ','.join('?' for _ in p_ids)
            bills = conn.execute(
                f"SELECT year, month, water_price, water_consumption, electricity_price, electricity_consumption, gas_price, gas_consumption, waste_price, solar_production, grid_feed_in "
                f"FROM bills WHERE bills_id IN ({placeholders}) "
                f"ORDER BY year DESC, month DESC",
                p_ids
            ).fetchall()
            if bills:
                b_text.append("Storico Bollette per Mese (tutti i mesi registrati):")
                for b in bills:
                    m_key = f"{b['year']}-{int(b['month']):02d}"
                    parts = []
                    if (b['electricity_price'] or 0) > 0: parts.append(f"Luce: {b['electricity_price']:,.2f} € ({b['electricity_consumption'] or 0} kWh)")
                    if (b['gas_price'] or 0) > 0: parts.append(f"Gas: {b['gas_price']:,.2f} € ({b['gas_consumption'] or 0} Smc)")
                    if (b['water_price'] or 0) > 0: parts.append(f"Acqua: {b['water_price']:,.2f} € ({b['water_consumption'] or 0} m³)")
                    if (b['waste_price'] or 0) > 0: parts.append(f"TARI/Rifiuti: {b['waste_price']:,.2f} €")
                    tot = (b['electricity_price'] or 0) + (b['gas_price'] or 0) + (b['water_price'] or 0) + (b['waste_price'] or 0)
                    solar_str = f" | FV: Prod={b['solar_production'] or 0} kWh, Imm={b['grid_feed_in'] or 0} kWh" if (b['solar_production'] or 0) > 0 else ""
                    b_text.append(f"• {m_key}: TOTALE = {tot:,.2f} € [{', '.join(parts)}]{solar_str}")
            sections.append('\n'.join(b_text))

    # --- PRESTITI & DEBITI ---
    if tab_key in ('loans', 'all'):
        loan_groups = conn.execute("SELECT id, name FROM loan_groups WHERE user_id = ?", (user_id,)).fetchall()
        lg_ids = [lg['id'] for lg in loan_groups]
        if lg_ids:
            l_text = ["=== DATI SEZIONE PRESTITI E MUTUI ==="]
            placeholders = ','.join('?' for _ in lg_ids)
            loans = conn.execute(
                f"SELECT id, name, principal, interest_rate, term_months, start_date, monthly_payment, rate_type, loan_group_id FROM loans WHERE loan_group_id IN ({placeholders})",
                lg_ids
            ).fetchall()
            for l in loans:
                p_stats = conn.execute(
                    "SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM loan_payments WHERE loan_id = ?", (l['id'],)
                ).fetchone()
                num_paid = p_stats[0] or 0
                tot_paid = p_stats[1] or 0.0
                rate_str = f"{l['interest_rate']}%" if l['interest_rate'] else "N/D"
                l_text.append(
                    f"• {l['name']} (Gruppo ID: {l['loan_group_id']}):\n"
                    f"    Capitale iniziale: {l['principal']:,.2f} €, Tasso: {rate_str} ({l['rate_type'] or 'fisso'}), Rata: {l['monthly_payment'] or 0:,.2f} €/mese\n"
                    f"    Durata totale: {l['term_months'] or 0} mesi, Inizio: {l['start_date'] or 'N/D'}\n"
                    f"    Rate pagate registrate: {num_paid}, Totale rimborsato: {tot_paid:,.2f} €"
                )
            sections.append('\n'.join(l_text))

    # --- STIPENDI & REDDITI ---
    if tab_key in ('salaries', 'all'):
        salary_groups = conn.execute("SELECT id, name FROM salary_groups WHERE user_id = ?", (user_id,)).fetchall()
        sg_ids = [sg['id'] for sg in salary_groups]
        if sg_ids:
            s_text = ["=== DATI SEZIONE STIPENDI E RETRIBUZIONI ==="]
            placeholders = ','.join('?' for _ in sg_ids)
            yearly = conn.execute(
                f"SELECT SUBSTR(month, 1, 4) AS y, COUNT(*) AS slips, SUM(net) AS net, SUM(gross) AS gross "
                f"FROM salaries WHERE salary_group_id IN ({placeholders}) GROUP BY y ORDER BY y DESC",
                sg_ids
            ).fetchall()
            if yearly:
                s_text.append("Riepilogo annuale stipendi (tutti gli anni registrati):")
                for y in yearly:
                    s_text.append(
                        f"- {y['y']}: {y['slips']} cedolini, Netto = {y['net'] or 0:,.2f} €, Lordo = {y['gross'] or 0:,.2f} €"
                    )
            monthly_sal = conn.execute(
                f"SELECT month, person_name, SUM(net) AS net FROM salaries "
                f"WHERE salary_group_id IN ({placeholders}) GROUP BY month, person_name ORDER BY month DESC",
                sg_ids
            ).fetchall()
            if monthly_sal:
                s_text.append("\nStorico mensile completo (tutti i mesi registrati) — mese | persona | netto:")
                for ms in monthly_sal:
                    s_text.append(f"{ms['month']} | {ms['person_name'] or 'Dipendente'} | {ms['net'] or 0:,.2f} €")
            salaries_cut = conn.execute(
                f"SELECT MIN(month) FROM (SELECT DISTINCT month FROM salaries "
                f"WHERE salary_group_id IN ({placeholders}) ORDER BY month DESC LIMIT 12)",
                sg_ids
            ).fetchone()[0]
            salaries = conn.execute(
                f"SELECT month, person_name, net, gross, rimborso_spese, conguaglio_fiscale, premio_produzione_netto, tredicesima, notes FROM salaries WHERE salary_group_id IN ({placeholders}) "
                f"AND month >= ? ORDER BY month DESC",
                (*sg_ids, salaries_cut)
            ).fetchall()
            if salaries:
                s_text.append("\nUltimi 12 mesi di cedolini (dettaglio completo):")
                for sal in salaries:
                    extra_parts = []
                    if (sal['premio_produzione_netto'] or 0) > 0: extra_parts.append(f"Premio: {sal['premio_produzione_netto']:,.2f} €")
                    if (sal['tredicesima'] or 0) > 0: extra_parts.append(f"13a: {sal['tredicesima']:,.2f} €")
                    extra_str = f" [{', '.join(extra_parts)}]" if extra_parts else ""
                    s_text.append(f"• {sal['month']} ({sal['person_name'] or 'Dipendente'}): Netto = {sal['net']:,.2f} €, Lordo = {sal['gross']:,.2f} €{extra_str}")
            sections.append('\n'.join(s_text))

    # --- FONDO PENSIONE ---
    if tab_key in ('pension', 'all'):
        pgroups = conn.execute("SELECT id, name FROM pension_fund_groups WHERE user_id = ?", (user_id,)).fetchall()
        pg_ids = [pg['id'] for pg in pgroups]
        if pg_ids:
            fp_text = ["=== DATI SEZIONE FONDO PENSIONE ==="]
            placeholders = ','.join('?' for _ in pg_ids)
            funds = conn.execute(
                f"SELECT id, name, provider, fund_type FROM pension_funds WHERE pension_fund_group_id IN ({placeholders})",
                pg_ids
            ).fetchall()
            for f in funds:
                fp_text.append(f"• Fondo '{f['name']}' ({f['provider'] or ''} - {f['fund_type'] or ''}):")
                c_rows = conn.execute(
                    "SELECT SUBSTR(month, 1, 4) as y, SUM(tfr) as tfr, SUM(worker_contrib) as worker, SUM(employer_contrib) as employer, SUM(total_value) as tot "
                    "FROM pension_contributions WHERE fund_id = ? GROUP BY y ORDER BY y DESC LIMIT 3",
                    (f['id'],)
                ).fetchall()
                for c in c_rows:
                    deductible = (c['worker'] or 0.0) + (c['employer'] or 0.0)
                    fp_text.append(f"    - Anno {c['y']}: Versato Totale = {c['tot'] or 0:,.2f} € (TFR: {c['tfr'] or 0:,.2f} €, Aderente: {c['worker'] or 0:,.2f} €, Azienda: {c['employer'] or 0:,.2f} € | Deducibile: {deductible:,.2f} € / {get_pension_deductible_limit(c['y']):,.2f} €)")
            sections.append('\n'.join(fp_text))

    # --- PARTITA IVA ---
    if tab_key in ('piva', 'all'):
        piva_activities = conn.execute(
            "SELECT a.id, a.name, a.regime FROM piva_activities a "
            "JOIN piva_groups g ON a.piva_group_id = g.id WHERE g.user_id = ? AND a.active = 1",
            (user_id,)
        ).fetchall()
        if piva_activities:
            piva_text = ["=== DATI SEZIONE PARTITA IVA ==="]
            for pa in piva_activities:
                params_by_year = _piva_params_by_year(conn, pa['id'])
                bundle = _piva_bundle(conn, pa['id'])
                total = _piva_summary_for_year(pa, params_by_year, bundle, curr_year)
                previous = _piva_summary_for_year(pa, params_by_year, bundle, prev_year)
                piva_text.append(
                    f"• Attività '{pa['name']}' ({pa['regime'] or 'n/d'}):\n"
                    f"    {curr_year}: ricavi incassati = {total['revenue']['collected']:,.2f} € "
                    f"(emessi {total['revenue']['issued']:,.2f} €), imposta = {total['income']['tax_due']:,.2f} €, "
                    f"contributi = {total['contributions']['due']:,.2f} €, netto = {total['net']['net']:,.2f} €\n"
                    f"    {curr_year}: avanzamento soglia = {total['thresholds']['progress_pct']:.1f}% "
                    f"(soglia {total['thresholds']['threshold']:,.2f} €, residuo {total['thresholds']['remaining']:,.2f} €), "
                    f"proiezione fine anno = {total['thresholds']['projection']:,.2f} €\n"
                    f"    {curr_year}: accantonato = {total['accrual']['accrued']:,.2f} €, "
                    f"gap = {total['accrual']['gap']:,.2f} €, aliquota di carico = {total['accrual']['effective_rate_pct']:.1f}%\n"
                    f"    {prev_year}: ricavi incassati = {previous['revenue']['collected']:,.2f} €, "
                    f"netto = {previous['net']['net']:,.2f} €"
                )
            family = _piva_family_summary(conn, user_id, curr_year)
            piva_text.append(
                f"Totali familiari {curr_year}: stipendi netti = {family['salaries_net']:,.2f} €, "
                f"netto P.IVA = {family['activities_net']:,.2f} €, totale = {family['total_net']:,.2f} € "
                f"(quota variabile {family['variable_share_pct']:.1f}%, stima mensile prudenziale {family['prudential_monthly']:,.2f} €)"
            )
            sections.append('\n'.join(piva_text))

    # --- INVESTIMENTI ---
    if tab_key in ('investments', 'all'):
        portfolios = conn.execute("SELECT id, name FROM portfolios WHERE user_id = ?", (user_id,)).fetchall()
        if portfolios:
            inv_text = ["=== DATI SEZIONE INVESTIMENTI ==="]
            for p in portfolios:
                try:
                    snap = get_portfolio_snapshot_at_date(p['id'])
                    if snap:
                        inv_text.append(
                            f"• Portafoglio '{p['name']}':\n"
                            f"    Valore Attuale: {snap.get('value', 0):,.2f} €, Investito: {snap.get('invested', 0):,.2f} €, Guadagno: {snap.get('gain', 0):,.2f} € ({snap.get('return_pct', 0):.2f}%)\n"
                            f"    Allocazione Asset: {snap.get('allocation', 'N/D')}"
                        )
                except Exception as e:
                    inv_text.append(f"• Portafoglio '{p['name']}': Dati non disponibili ({e})")
            sections.append('\n'.join(inv_text))

    return "\n\n".join(sections)

@app.route('/api/ai/ask', methods=['POST'])
@limiter.limit("20 per minute")
def ai_ask_tab():
    """Riceve un prompt utente per la tab selezionata ed esegue la risposta AI contestuale."""
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    user_id = session['user_id']

    available_providers = get_available_ai_providers()
    if not available_providers:
        return jsonify({
            "errore": _("Nessun provider AI configurato. Configura GEMINI_API_KEY o OPENROUTER_API_KEY nel file .env per utilizzare l'assistente.")
        }), 400

    data = request.json or {}
    prompt = (data.get('prompt') or '').strip()
    tab = (data.get('tab') or 'all').strip()
    history = data.get('history') or []
    use_sql_tool = bool(data.get('use_sql_tool'))

    if not prompt:
        return jsonify({"errore": _("La domanda non può essere vuota.")}), 400

    if use_sql_tool:
        locale = get_locale()
        lang_instruction = "Rispondi in lingua italiana." if locale == 'it' else "Respond in English."
        tool_instruction = (
            "Sei l'Assistente AI personale e consulente finanziario integrato in CoTrack.\n"
            "Rispondi basandoti ESCLUSIVAMENTE sui dati ottenuti dalle query al database.\n"
            "- Sii preciso, diretto, chiaro e sintetico. Evita convenevoli e disclaimer prolissi.\n"
            "- Formatta gli importi monetari in euro (es. 1.234,50 €).\n"
            "- Usa il formato Markdown (grassetto per i numeri salienti, elenchi o tabelle per i confronti).\n"
            "- Se una query non restituisce righe, dillo con trasparenza invece di inventare un valore.\n"
            f"- {lang_instruction}"
        )
        res = answer_with_sql_tool(prompt=prompt, user_id=user_id,
                                   system_instruction=tool_instruction, history=history)
        if not res['success']:
            return jsonify({
                "errore": res.get('error') or _("Errore durante l'interrogazione dell'assistente AI.")
            }), 500
        return jsonify({
            "success": True,
            "reply": strip_markdown_fences(res['text']).strip(),
            "tab": tab,
            "provider": res.get('provider'),
            "model": res.get('model'),
            "mode": "sql_tool"
        }), 200

    conn = get_db_connection()
    try:
        context_data = build_ai_tab_context(conn, user_id, tab)
    finally:
        conn.close()

    locale = get_locale()
    lang_instruction = "Rispondi in lingua italiana." if locale == 'it' else "Respond in English."

    system_instruction = (
        "Sei l'Assistente AI personale e consulente finanziario integrato in CoTrack.\n"
        "Rispondi alle domande dell'utente basandoti ESCLUSIVAMENTE sui dati reali forniti nel seguente contesto.\n"
        "Linee guida tassative:\n"
        "- Sii preciso, diretto, chiaro e sintetico. Evita convenevoli, preamboli o disclaimer prolissi.\n"
        "- Se l'utente chiede spese o importi riferiti a periodi relativi (come 'lo scorso mese', 'questo mese', 'quest'anno'), consulta la sezione CALENDARIO & DATE DI RIFERIMENTO per identificare il mese esatto (es. per 'lo scorso mese' usa il mese precedente indicato).\n"
        "- Formatta gli importi monetari in euro (es. 1.234,50 €).\n"
        "- Usa il formato Markdown (grassetto per i numeri salienti, elenchi puntati per confronti o elenchi di spese).\n"
        "- Se il dato richiesto non è presente nel contesto o non ci sono registrazioni, rispondi con trasparenza che l'informazione non risulta nei dati inseriti.\n"
        f"- {lang_instruction}\n\n"
        f"Contesto Dati CoTrack:\n{context_data}"
    )

    res = execute_ai_completion(
        prompt=prompt,
        user_id=user_id,
        system_instruction=system_instruction,
        history=history
    )

    if not res['success']:
        return jsonify({
            "errore": res.get('error') or _("Errore durante l'interrogazione dell'assistente AI.")
        }), 500

    reply = strip_markdown_fences(res['text']).strip()
    return jsonify({
        "success": True,
        "reply": reply,
        "tab": tab,
        "provider": res.get('provider'),
        "model": res.get('model')
    }), 200

@app.route('/api/drivvo/status', methods=['GET'])
def drivvo_status():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    drivvo_service = get_drivvo_service(conn, session['user_id'])
    conn.close()
    configured = drivvo_service.is_configured()
    return jsonify({
        "configured": configured,
        "email": drivvo_service.email if configured else None
    })

@app.route('/api/drivvo/config', methods=['POST'])
def drivvo_config():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    data = request.json or {}
    email = str(data.get('email') or '').strip()
    password = str(data.get('password') or '').strip()
    if bool(email) != bool(password):
        return jsonify({"errore": _("Enter both Drivvo email and password, or leave both empty to remove them.")}), 400

    prefix = f"user_config:{session['user_id']}:drivvo_"
    values = [(f"{prefix}email", email), (f"{prefix}password_md5", hash_password(password) if password else '')]
    if email:
        service = DrivvoSyncService(email, values[1][1])
        if service.is_configured() and not service.login():
            return jsonify({"errore": _("Unable to sign in to Drivvo. Check email and password.")}), 400

    conn = get_db_connection()
    if email:
        conn.executemany("INSERT OR REPLACE INTO configurations (key, value) VALUES (?, ?)", values)
    else:
        conn.executemany("DELETE FROM configurations WHERE key = ?", [(key,) for key, _value in values])
    conn.commit()
    conn.close()
    if email:
        return jsonify({"messaggio": _("Drivvo credentials saved successfully!")})
    return jsonify({"messaggio": _("Drivvo credentials removed.")})

# --- PANORAMICA: PATRIMONIO NETTO E 730 ---
@app.route('/api/overview/net_worth', methods=['GET'])
def overview_net_worth():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    data = get_net_worth_history(conn, session['user_id'], get_user_active_tabs(conn, session['user_id']))
    conn.close()
    return jsonify(data)

def get_localized_tax_return(user_id, year):
    """Voci del 730 con etichetta e regola tradotte, usate sia dalla pagina sia dal CSV."""
    conn = get_db_connection()
    data = get_tax_return_summary(conn, user_id, year)
    conn.close()
    texts = {
        'medical': (_('Medical expenses'), _('19%% on the part above %(limit)s')),
        'education': (_('School and education'), _('19%%, up to %(limit)s per student')),
        'sport': (_("Children's sports"), _('19%%, up to %(limit)s per child aged 5 to 18')),
        'mortgage': (_('Loan interest'), _('19%%, up to %(limit)s, only for the mortgage on the main home')),
        'pension': (_('Pension fund contributions'), _('Deductible from income up to %(limit)s per person, employer share included')),
    }
    for item in data['items']:
        label, rule = texts[item['key']]
        item['label'] = f"{label}: {item['name']}" if item['name'] else label
        item['rule'] = rule % {'limit': format_currency(item['limit'], 'EUR')}
    return data

@app.route('/api/overview/tax_return', methods=['GET'])
def overview_tax_return():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    year = request.args.get('year', type=int) or datetime.now().year
    return jsonify(get_localized_tax_return(session['user_id'], year))

@app.route('/api/overview/tax_return/export', methods=['GET'])
def overview_tax_return_export():
    """CSV per il CAF: una riga per spesa, con separatori italiani e BOM perché Excel lo apra correttamente."""
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    year = request.args.get('year', type=int) or datetime.now().year
    si = StringIO()
    writer = csv.writer(si, delimiter=';')
    writer.writerow([_('Section'), _('Date'), _('Category'), _('Account'), _('Description'), _('Amount')])
    for item in get_localized_tax_return(session['user_id'], year)['items']:
        total_row = {'date': str(year), 'category': '', 'account': '', 'note': '', 'amount': item['amount']}
        for t in item['transactions'] or ([total_row] if item['amount'] else []):
            writer.writerow([item['label'], t['date'], t['category'], t['account'], t['note'], f"{t['amount']:.2f}".replace('.', ',')])

    output = make_response('\ufeff' + si.getvalue())
    output.headers['Content-Type'] = 'text/csv; charset=utf-8'
    output.headers['Content-Disposition'] = f'attachment; filename=730_{year}.csv'
    return output

# --- DATI APERTI: CARBURANTI E INFLAZIONE ---
FUEL_NAMES = {'Metano': 'Metano', 'GPL': 'GPL', 'Benzina': 'Benzina', 'Diesel': 'Gasolio'}
FUEL_CACHE_SECONDS = 6 * 3600
_fuel_cache = {'time': 0}
_fuel_lock = threading.Lock()
_inflation_next_check = 0

def get_fuel_data(fuel=None):
    """Distributori e prezzi MIMIT, tenuti in memoria per qualche ora: i file escono una volta al giorno."""
    global _fuel_cache
    with _fuel_lock:
        if time.time() - _fuel_cache['time'] > FUEL_CACHE_SECONDS:
            _fuel_cache = {'time': time.time(), 'stations': fetch_fuel_stations(), 'prices': {}}
        if fuel and fuel not in _fuel_cache['prices']:
            _fuel_cache['prices'][fuel] = fetch_fuel_prices(fuel)
        return _fuel_cache['stations'], _fuel_cache['prices'].get(fuel, {})

def distance_km(lat1, lon1, lat2, lon2):
    """Distanza in linea d'aria."""
    lat1, lon1, lat2, lon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))

@app.route('/api/fuel_prices/places', methods=['GET'])
def fuel_price_places():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    try:
        stations, _prices = get_fuel_data()
    except requests.RequestException:
        return jsonify({"errore": _("Fuel prices are not available right now. Please try again later.")}), 502
    return jsonify(sorted({s['place'] for s in stations.values()}))

@app.route('/api/fuel_prices', methods=['GET'])
def fuel_prices():
    """I distributori più economici entro un raggio dal comune scelto."""
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    fuel = FUEL_NAMES.get(request.args.get('fuel'))
    if not fuel:
        return jsonify({"errore": _("Fuel not supported")}), 400
    try:
        stations, prices = get_fuel_data(fuel)
    except requests.RequestException:
        return jsonify({"errore": _("Fuel prices are not available right now. Please try again later.")}), 502
    # Il comune è rappresentato dalla posizione mediana dei suoi distributori
    in_place = [s for s in stations.values() if s['place'] == (request.args.get('place') or '').strip().upper()]
    if not in_place:
        return jsonify({"errore": _("Municipality not found: choose one from the list")}), 404
    lat, lon = statistics.median(s['lat'] for s in in_place), statistics.median(s['lon'] for s in in_place)
    nearby = [{**stations[i], **price, 'distance': round(distance_km(lat, lon, stations[i]['lat'], stations[i]['lon']), 1)}
              for i, price in prices.items() if i in stations]
    nearby = [s for s in nearby if s['distance'] <= request.args.get('radius', 20, type=int)]
    return jsonify(sorted(nearby, key=lambda s: (s['price'], s['distance']))[:15])

@app.route('/api/inflation', methods=['GET'])
def inflation_index():
    """Indice mensile dei prezzi al consumo. Chiede i mesi mancanti a Eurostat al massimo una volta al giorno."""
    global _inflation_next_check
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    last_month = conn.execute("SELECT MAX(month) FROM inflation_index").fetchone()[0] or ''
    previous_month = (datetime.now().replace(day=1) - timedelta(days=1)).strftime('%Y-%m')
    if last_month < previous_month and time.time() > _inflation_next_check:
        _inflation_next_check = time.time() + 86400
        try:
            conn.executemany("INSERT OR REPLACE INTO inflation_index (month, value) VALUES (?, ?)", list(fetch_inflation_index().items()))
            conn.commit()
        except (requests.RequestException, KeyError, ValueError) as e:
            _inflation_next_check = time.time() + 600
            print(f"[INFLATION] Indice Eurostat non aggiornato: {e}")
    rows = conn.execute("SELECT month, value FROM inflation_index").fetchall()
    conn.close()
    return jsonify({r['month']: r['value'] for r in rows})

# --- ROTTE RESOCONTO ANNUALE ---
@app.route('/api/reports/annual/preview', methods=['GET'])
def annual_report_preview():
    """Genera e visualizza l'anteprima HTML del resoconto annuale."""
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    user_id = session['user_id']
    year_arg = request.args.get('year')
    try:
        year = int(year_arg) if year_arg else datetime.now().year
    except ValueError:
        year = datetime.now().year

    conn = get_db_connection()
    try:
        report_data = get_annual_report_data(conn, user_id, year)
        html_content = render_annual_report_html(report_data)
        return html_content, 200, {'Content-Type': 'text/html; charset=utf-8'}
    finally:
        conn.close()

@app.route('/api/reports/annual/test', methods=['POST'])
def annual_report_test_send():
    """Invia un'email di test del resoconto annuale."""
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    user_id = session['user_id']
    data = request.json or {}
    year_val = data.get('year')
    try:
        year = int(year_val) if year_val else datetime.now().year
    except ValueError:
        year = datetime.now().year
        
    target_email = (data.get('email') or '').strip()
    conn = get_db_connection()
    try:
        if not target_email:
            row_email = conn.execute(
                "SELECT value FROM configurations WHERE key = ?",
                (f"user_config:{user_id}:annual_report_email",)
            ).fetchone()
            target_email = (row_email['value'] or '').strip() if row_email else ''
        if not target_email:
            target_email = session.get('username')
            
        res = send_annual_report_email(conn, app.config, user_id, year, target_email)
        return jsonify(res), 200
    except Exception as e:
        return jsonify({"success": False, "errore": str(e)}), 500
    finally:
        conn.close()


@app.route('/api/portfolios', methods=['GET', 'POST'])
def manage_portfolios():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    
    if request.method == 'POST':
        nome = request.json.get('name') or request.json.get('nome') or _('New Portfolio')
        cursor = conn.execute("INSERT INTO portfolios (user_id, name) VALUES (?, ?)", (session['user_id'], nome))
        conn.commit()
        portfolio_id = cursor.lastrowid
        conn.close()
        return jsonify({"messaggio": _("Portfolio created"), "id": portfolio_id}), 201
        
    rows = conn.execute("SELECT * FROM portfolios WHERE user_id = ?", (session['user_id'],)).fetchall()
    conn.close()
    return jsonify([dict(row) for row in rows])

@app.route('/api/portfolios/<int:portfolio_id>', methods=['PUT'])
def rename_portfolio(portfolio_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    
    nuovo_nome = request.json.get('name') or request.json.get('nome')
    if not nuovo_nome or not nuovo_nome.strip():
        return jsonify({"errore": _("Name cannot be empty")}), 400

    conn = get_db_connection()
    cursor = conn.execute(
        'UPDATE portfolios SET name = ? WHERE id = ? AND user_id = ?',
        (nuovo_nome.strip(), portfolio_id, session['user_id'])
    )
    conn.commit()
    
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({"errore": _("Portfolio not found or unauthorized")}), 404
    
    conn.close()
    return jsonify({"messaggio": _("Portfolio renamed successfully")}), 200

@app.route('/api/portfolios/<int:portfolio_id>', methods=['DELETE'])
def delete_portfolio(portfolio_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    
    conn = get_db_connection()
    p = conn.execute("SELECT id FROM portfolios WHERE id = ? AND user_id = ?", (portfolio_id, session['user_id'])).fetchone()
    if not p:
        conn.close()
        return jsonify({"errore": _("Portfolio not found or unauthorized")}), 404
        
    # Elimina prima le transazioni per non lasciare dati orfani
    conn.execute("DELETE FROM transactions WHERE portfolio_id = ?", (portfolio_id,))
    conn.execute("DELETE FROM portfolios WHERE id = ?", (portfolio_id,))
    conn.commit()
    conn.close()
    return jsonify({"messaggio": _("Portfolio deleted successfully")}), 200

# --- WALLETS CRUD ---
@app.route('/api/wallets', methods=['GET', 'POST'])
def manage_wallets():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    if request.method == 'POST':
        nome = request.json.get('name') or request.json.get('nome') or _('New Wallet')
        cursor = conn.execute("INSERT INTO wallets (user_id, name) VALUES (?, ?)", (session['user_id'], nome))
        conn.commit()
        wallet_id = cursor.lastrowid
        conn.close()
        return jsonify({"messaggio": _("Wallet created"), "id": wallet_id}), 201
    rows = conn.execute("SELECT * FROM wallets WHERE user_id = ?", (session['user_id'],)).fetchall()
    conn.close()
    return jsonify([dict(row) for row in rows])

@app.route('/api/wallets/<int:wallet_id>', methods=['PUT'])
def rename_wallet(wallet_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    nuovo_nome = request.json.get('name') or request.json.get('nome')
    if not nuovo_nome or not nuovo_nome.strip():
        return jsonify({"errore": _("Name cannot be empty")}), 400
    conn = get_db_connection()
    cursor = conn.execute(
        'UPDATE wallets SET name = ? WHERE id = ? AND user_id = ?',
        (nuovo_nome.strip(), wallet_id, session['user_id'])
    )
    conn.commit()
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({"errore": _("Wallet not found or unauthorized")}), 404
    conn.close()
    return jsonify({"messaggio": _("Wallet renamed successfully")}), 200

@app.route('/api/wallets/<int:wallet_id>', methods=['DELETE'])
def delete_wallet(wallet_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    w = conn.execute("SELECT id FROM wallets WHERE id = ? AND user_id = ?", (wallet_id, session['user_id'])).fetchone()
    if not w:
        conn.close()
        return jsonify({"errore": _("Wallet not found or unauthorized")}), 404
    conn.execute("DELETE FROM wallet_events WHERE wallet_id = ?", (wallet_id,))
    conn.execute("DELETE FROM wallet_transactions WHERE wallet_id = ?", (wallet_id,))
    conn.execute("DELETE FROM wallet_account_config WHERE wallet_id = ?", (wallet_id,))
    conn.execute("DELETE FROM wallets WHERE id = ?", (wallet_id,))
    conn.commit()
    conn.close()
    return jsonify({"messaggio": _("Wallet deleted successfully")}), 200

# --- WALLET EVENTS CRUD ---
@app.route('/api/wallets/<int:wallet_id>/events', methods=['GET', 'POST'])
def wallet_events_route(wallet_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    w = conn.execute("SELECT id FROM wallets WHERE id = ? AND user_id = ?", (wallet_id, session['user_id'])).fetchone()
    if not w:
        conn.close()
        return jsonify({"errore": _("Wallet not found or unauthorized")}), 404
    if request.method == 'POST':
        data = request.json or {}
        title = (data.get('title') or '').strip()
        event_date = (data.get('event_date') or '').strip()
        notes = (data.get('notes') or '').strip()
        account = (data.get('account') or '').strip()
        if not title or not event_date:
            conn.close()
            return jsonify({"errore": _("Missing required fields")}), 400
        eid = f"wevt-{int(time.time()*1000)}"
        conn.execute(
            "INSERT INTO wallet_events (id, wallet_id, event_date, title, notes, account) VALUES (?, ?, ?, ?, ?, ?)",
            (eid, wallet_id, event_date, title, notes, account if account else None)
        )
        conn.commit()
        row = conn.execute("SELECT * FROM wallet_events WHERE id = ?", (eid,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201

    rows = conn.execute("SELECT * FROM wallet_events WHERE wallet_id = ? ORDER BY event_date DESC, id DESC", (wallet_id,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/wallet_events/<event_id>', methods=['PUT', 'DELETE'])
def wallet_event_detail(event_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    evt = conn.execute(
        "SELECT e.* FROM wallet_events e JOIN wallets w ON e.wallet_id = w.id WHERE e.id = ? AND w.user_id = ?",
        (event_id, session['user_id'])
    ).fetchone()
    if not evt:
        conn.close()
        return jsonify({"errore": _("Event not found")}), 404

    if request.method == 'DELETE':
        conn.execute("DELETE FROM wallet_events WHERE id = ?", (event_id,))
        conn.commit()
        conn.close()
        return jsonify({"ok": True})

    data = request.json or {}
    title = (data.get('title') or '').strip()
    event_date = (data.get('event_date') or '').strip()
    notes = (data.get('notes') or '').strip()
    account = (data.get('account') or '').strip()
    if not title or not event_date:
        conn.close()
        return jsonify({"errore": _("Missing required fields")}), 400

    conn.execute(
        "UPDATE wallet_events SET event_date = ?, title = ?, notes = ?, account = ? WHERE id = ?",
        (event_date, title, notes, account if account else None, event_id)
    )
    conn.commit()
    row = conn.execute("SELECT * FROM wallet_events WHERE id = ?", (event_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))

# --- BILLS PROFILES CRUD ---
@app.route('/api/bills_profiles', methods=['GET', 'POST'])
def manage_bills_profiles():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    if request.method == 'POST':
        nome = request.json.get('name') or request.json.get('nome') or _('New Bills Group')
        cursor = conn.execute("INSERT INTO bills_profiles (user_id, name) VALUES (?, ?)", (session['user_id'], nome))
        conn.commit()
        bills_id = cursor.lastrowid
        conn.close()
        return jsonify({"messaggio": _("Bills group created"), "id": bills_id}), 201
    rows = conn.execute("SELECT * FROM bills_profiles WHERE user_id = ?", (session['user_id'],)).fetchall()
    conn.close()
    return jsonify([dict(row) for row in rows])

@app.route('/api/bills_profiles/<int:bills_id>', methods=['PUT'])
def rename_bills_profile(bills_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    nuovo_nome = request.json.get('name') or request.json.get('nome')
    if not nuovo_nome or not nuovo_nome.strip():
        return jsonify({"errore": _("Name cannot be empty")}), 400
    conn = get_db_connection()
    cursor = conn.execute(
        'UPDATE bills_profiles SET name = ? WHERE id = ? AND user_id = ?',
        (nuovo_nome.strip(), bills_id, session['user_id'])
    )
    conn.commit()
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({"errore": _("Bills group not found or unauthorized")}), 404
    conn.close()
    return jsonify({"messaggio": _("Bills group renamed successfully")}), 200

@app.route('/api/bills_profiles/<int:bills_id>', methods=['DELETE'])
def delete_bills_profile(bills_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    bp = conn.execute("SELECT id FROM bills_profiles WHERE id = ? AND user_id = ?", (bills_id, session['user_id'])).fetchone()
    if not bp:
        conn.close()
        return jsonify({"errore": _("Bills group not found or unauthorized")}), 404
    conn.execute("DELETE FROM bills_appliance_consumptions WHERE bills_id = ?", (bills_id,))
    conn.execute("DELETE FROM bills_appliances WHERE bills_id = ?", (bills_id,))
    conn.execute("DELETE FROM bills WHERE bills_id = ?", (bills_id,))
    conn.execute("DELETE FROM bills_config WHERE bills_id = ?", (bills_id,))
    conn.execute("DELETE FROM bills_profiles WHERE id = ?", (bills_id,))
    conn.commit()
    conn.close()
    return jsonify({"messaggio": _("Bills group deleted successfully")}), 200

# --- GARAGES CRUD ---
@app.route('/api/garages', methods=['GET', 'POST'])
def manage_garages():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    if request.method == 'POST':
        nome = request.json.get('name') or request.json.get('nome') or _('New Garage')
        cursor = conn.execute("INSERT INTO garages (user_id, name) VALUES (?, ?)", (session['user_id'], nome))
        conn.commit()
        garage_id = cursor.lastrowid
        conn.close()
        return jsonify({"messaggio": _("Garage created"), "id": garage_id}), 201
    rows = conn.execute("SELECT * FROM garages WHERE user_id = ?", (session['user_id'],)).fetchall()
    conn.close()
    return jsonify([dict(row) for row in rows])

@app.route('/api/garages/<int:garage_id>', methods=['PUT'])
def rename_garage(garage_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    nuovo_nome = request.json.get('name') or request.json.get('nome')
    if not nuovo_nome or not nuovo_nome.strip():
        return jsonify({"errore": _("Name cannot be empty")}), 400
    conn = get_db_connection()
    cursor = conn.execute(
        'UPDATE garages SET name = ? WHERE id = ? AND user_id = ?',
        (nuovo_nome.strip(), garage_id, session['user_id'])
    )
    conn.commit()
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({"errore": _("Garage not found or unauthorized")}), 404
    conn.close()
    return jsonify({"messaggio": _("Garage renamed successfully")}), 200

@app.route('/api/garages/<int:garage_id>', methods=['DELETE'])
def delete_garage(garage_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    g = conn.execute("SELECT id FROM garages WHERE id = ? AND user_id = ?", (garage_id, session['user_id'])).fetchone()
    if not g:
        conn.close()
        return jsonify({"errore": _("Garage not found or unauthorized")}), 404
    vehicles = conn.execute("SELECT id FROM vehicles WHERE garage_id = ?", (garage_id,)).fetchall()
    for v in vehicles:
        conn.execute("DELETE FROM vehicle_activities WHERE vehicleId = ?", (v['id'],))
    conn.execute("DELETE FROM vehicles WHERE garage_id = ?", (garage_id,))
    conn.execute("DELETE FROM garages WHERE id = ?", (garage_id,))
    conn.commit()
    conn.close()
    return jsonify({"messaggio": _("Garage deleted successfully")}), 200

@app.route('/api/transactions', methods=['GET', 'POST'])
def manage_transactions():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    portfolio_id = request.args.get('portfolio_id')
    
    if request.method == 'POST':
        nuova_transazione = request.json
        isin = nuova_transazione['asset_name'].strip().upper()

        # Il frontend può inviare un ticker esplicito (campo ticker_override);
        # se valorizzato, ha la priorità sulla risoluzione automatica.
        ticker_override = (nuova_transazione.get('ticker') or '').strip()
        if ticker_override:
            ticker = ticker_override
        else:
            # Risoluzione automatica ISIN → ticker Yahoo Finance
            ticker = resolve_ticker_from_isin(isin)

        conn.execute('''
            INSERT INTO transactions (date, asset_name, ticker, operation_type, price_per_share, fees, quantity, total_value, asset_type, portfolio_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            nuova_transazione['date'],
            isin,
            ticker,
            nuova_transazione['operation_type'],
            nuova_transazione['price_per_share'],
            nuova_transazione['fees'],
            nuova_transazione['quantity'],
            nuova_transazione['total_value'],
            nuova_transazione['asset_type'],
            portfolio_id
        ))
        conn.commit()
        conn.close()
        return jsonify({"messaggio": _("Transaction saved successfully!")}), 201
        
    elif request.method == 'GET':
        transactions = conn.execute('SELECT * FROM transactions WHERE portfolio_id = ?', (portfolio_id,)).fetchall()
        conn.close()
        lista_transactions = [dict(row) for row in transactions]
        return jsonify(lista_transactions)

@app.route('/api/transactions/<int:id>', methods=['PUT', 'DELETE'])
def manage_single_transaction(id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    if request.method == 'DELETE':
        conn.execute('DELETE FROM transactions WHERE id = ? AND portfolio_id IN (SELECT id FROM portfolios WHERE user_id = ?)', (id, session['user_id']))
        conn.commit()
        conn.close()
        return jsonify({"messaggio": _("Transaction deleted!")}), 200
        
    elif request.method == 'PUT':
        data = request.json
        if not data:
            conn.close()
            return jsonify({"errore": _("Missing data")}), 400
            
        isin = (data.get('asset_name') or '').strip().upper()
        if not isin:
            conn.close()
            return jsonify({"errore": _("Instrument (ISIN) is required")}), 400
            
        ticker_override = (data.get('ticker') or '').strip()
        if ticker_override:
            ticker = ticker_override
        else:
            ticker = resolve_ticker_from_isin(isin)
            
        date = data.get('date')
        operation_type = data.get('operation_type') or 'Buy'
        try:
            price_per_share = float(data.get('price_per_share', 0))
            fees = float(data.get('fees', 0))
            quantity = float(data.get('quantity', 0))
        except (ValueError, TypeError):
            conn.close()
            return jsonify({"errore": _("Invalid numeric values")}), 400
            
        total_value = data.get('total_value')
        if total_value is None:
            total_value = price_per_share * quantity
        else:
            try:
                total_value = float(total_value)
            except (ValueError, TypeError):
                total_value = price_per_share * quantity
                
        asset_type = data.get('asset_type') or 'ETF'
        
        tx = conn.execute('SELECT id FROM transactions WHERE id = ? AND portfolio_id IN (SELECT id FROM portfolios WHERE user_id = ?)', (id, session['user_id'])).fetchone()
        if not tx:
            conn.close()
            return jsonify({"errore": _("Transaction not found or unauthorized")}), 404
            
        conn.execute('''
            UPDATE transactions 
            SET date = ?, asset_name = ?, ticker = ?, operation_type = ?, price_per_share = ?, fees = ?, quantity = ?, total_value = ?, asset_type = ?
            WHERE id = ? AND portfolio_id IN (SELECT id FROM portfolios WHERE user_id = ?)
        ''', (date, isin, ticker, operation_type, price_per_share, fees, quantity, total_value, asset_type, id, session['user_id']))
        conn.commit()
        conn.close()
        return jsonify({"messaggio": _("Transaction updated successfully!")}), 200

@app.route('/api/transactions/all', methods=['DELETE'])
def delete_all_transactions():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    portfolio_id = request.args.get('portfolio_id')
    conn = get_db_connection()
    conn.execute('DELETE FROM transactions WHERE portfolio_id = ?', (portfolio_id,))
    conn.commit()
    conn.close()
    return jsonify({"messaggio": _("All transactions deleted!")}), 200

@app.route('/api/transactions/asset_type', methods=['PUT'])
def update_asset_type():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    portfolio_id = request.args.get('portfolio_id')
    
    data = request.json
    ticker = data.get('ticker')
    nuovo_tipo_asset = data.get('asset_type')
    
    if not ticker or not nuovo_tipo_asset:
        return jsonify({"errore": _("Missing data")}), 400
        
    conn = get_db_connection()
    conn.execute('UPDATE transactions SET asset_type = ? WHERE asset_name = ? AND portfolio_id = ? AND portfolio_id IN (SELECT id FROM portfolios WHERE user_id = ?)', 
                 (nuovo_tipo_asset, ticker, portfolio_id, session['user_id']))
    conn.commit()
    conn.close()
    return jsonify({"messaggio": _("Asset type updated successfully!")}), 200

# --- 2.1 IMPORT / EXPORT CSV ---
@app.route('/api/export_csv', methods=['GET'])
def export_csv():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    portfolio_id = request.args.get('portfolio_id')
    conn = get_db_connection()
    
    # Recupero il nome del portafoglio
    p_row = conn.execute('SELECT name FROM portfolios WHERE id = ?', (portfolio_id,)).fetchone()
    nome_portafoglio = p_row['name'] if p_row else "portfolio"
    
    transactions = conn.execute('SELECT * FROM transactions WHERE portfolio_id = ? ORDER BY date ASC', (portfolio_id,)).fetchall()
    conn.close()

    si = StringIO()
    cw = csv.writer(si)
    # Scriviamo le intestazioni delle colonne
    cw.writerow(['date', 'asset_name', 'ticker', 'operation_type', 'price_per_share', 'fees', 'quantity', 'total_value', 'asset_type'])
    
    # Scriviamo i dati
    for t in transactions:
        cw.writerow([t['date'], t['asset_name'], t['ticker'], t['operation_type'], t['price_per_share'], t['fees'], t['quantity'], t['total_value'], t['asset_type']])

    # Generazione del nome del file dinamico e normalizzato
    data_str = datetime.today().strftime('%Y%m%d')
    username = session.get('username', 'utente')
    nome_safe = "".join(c if c.isalnum() else "_" for c in nome_portafoglio) # Sostituisce spazi e caratteri speciali con underscore
    filename = f"{data_str}_{username}_{nome_safe}.csv"

    output = make_response(si.getvalue())
    output.headers["Content-Disposition"] = f"attachment; filename={filename}"
    output.headers["Content-type"] = "text/csv"
    return output

@app.route('/api/backup_db', methods=['GET'])
def backup_db():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    
    if not os.path.exists(DATABASE_PATH):
        return jsonify({"errore": _("Database not found")}), 404

    # Il file contiene i dati di tutti: lo scarica solo chi ha creato l'installazione
    conn = get_db_connection()
    first_user_id = conn.execute("SELECT MIN(id) FROM users").fetchone()[0]
    conn.close()
    if session['user_id'] != first_user_id:
        return jsonify({"errore": _("Record not found or unauthorized")}), 403

    data_str = datetime.today().strftime('%Y%m%d')
    filename = f"{data_str}_portafoglio_backup.db"
    
    return send_file(os.path.abspath(DATABASE_PATH), as_attachment=True, download_name=filename)

@app.route('/api/import_csv', methods=['POST'])
def import_csv():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    portfolio_id = request.args.get('portfolio_id')
    
    if 'file' not in request.files:
        return jsonify({"errore": _("No file uploaded")}), 400

    file = request.files['file']
    fonte = request.form.get('fonte', 'CoTrack')

    if file.filename == '':
        return jsonify({"errore": _("No file selected")}), 400

    if file and file.filename.endswith('.csv'):
        raw_content = file.stream.read()
        try:
            content = raw_content.decode("utf-8-sig")
        except UnicodeDecodeError:
            content = raw_content.decode("latin1")

        conn = get_db_connection()
        try:
            stream = StringIO(content, newline=None)
            csv_reader = csv.DictReader(stream)

            for row in csv_reader:
                isin = row.get('asset_name', row.get('nomeEtf', '')).strip().upper()
                if not isin: continue

                nome_etf = isin
                ticker = isin # Fallback

                if re.match(r'^[A-Z]{2}[A-Z0-9]{10}$', isin):
                    ticker = resolve_ticker_from_isin(isin)

                esistente = conn.execute('''
                    SELECT 1 FROM transactions 
                    WHERE date = ? AND asset_name = ? AND operation_type = ? 
                        AND price_per_share = ? AND fees = ? AND quantity = ? 
                        AND total_value = ? AND asset_type = ? AND portfolio_id = ?
                ''', (row.get('date', row.get('dataOperazione')), nome_etf, row.get('operation_type', row.get('tipoOperazione')), float(row.get('price_per_share', row.get('prezzoQuota', 0))), float(row.get('fees', row.get('costoCommissioni', 0))), float(row.get('quantity', row.get('numeroQuote', 0))), float(row.get('total_value', row.get('totaleOperazione', 0))), row.get('asset_type', row.get('tipoAsset', 'ETF')), portfolio_id)).fetchone()
                
                if not esistente:
                    conn.execute('''
                        INSERT INTO transactions (date, asset_name, ticker, operation_type, price_per_share, fees, quantity, total_value, asset_type, portfolio_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (row.get('date', row.get('dataOperazione')), nome_etf, ticker, row.get('operation_type', row.get('tipoOperazione')), float(row.get('price_per_share', row.get('prezzoQuota', 0))), float(row.get('fees', row.get('costoCommissioni', 0))), float(row.get('quantity', row.get('numeroQuote', 0))), float(row.get('total_value', row.get('totaleOperazione', 0))), row.get('asset_type', row.get('tipoAsset', 'ETF')), portfolio_id))
            conn.commit()
        except Exception as e:
            conn.rollback()
            return jsonify({"errore": _("CSV format error: %(err)s", err=str(e))}), 500
        finally:
            conn.close()
        return jsonify({"messaggio": _("Import completed successfully!")}), 200

    return jsonify({"errore": _("Invalid file format. Expected CSV.")}), 400

@app.route('/api/preview_csv', methods=['POST'])
def preview_csv():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    
    if 'file' not in request.files:
        return jsonify({"errore": _("No file uploaded")}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({"errore": _("No file selected")}), 400

    if file and file.filename.endswith('.csv'):
        try:
            raw_content = file.stream.read()
            try:
                content = raw_content.decode("utf-8-sig")
            except UnicodeDecodeError:
                content = raw_content.decode("latin1")
                
            lines = [line for line in content.splitlines() if line.strip()]
            if not lines:
                return jsonify({"errore": _("The uploaded file is empty.")}), 400
                
            header_line = lines[0]
            delimiter = ';' if header_line.count(';') >= header_line.count(',') else ','
            
            stream = StringIO('\n'.join(lines), newline=None)
            csv_reader = csv.reader(stream, delimiter=delimiter)
            
            try:
                headers = next(csv_reader)
                sample_row = next(csv_reader, [])
            except StopIteration:
                return jsonify({"errore": _("CSV format error.")}), 400
                
            return jsonify({"headers": headers, "sample": sample_row, "delimiter": delimiter}), 200
        except Exception as e:
            return jsonify({"errore": f"Errore durante l'analisi del CSV: {str(e)}"}), 400

    return jsonify({"errore": _("Invalid file format. Expected CSV.")}), 400


@app.route('/api/import_custom_csv', methods=['POST'])
def import_custom_csv():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    portfolio_id = request.args.get('portfolio_id')
    
    if 'file' not in request.files:
        return jsonify({"errore": _("No file uploaded")}), 400

    file = request.files['file']
    mapping_str = request.form.get('mapping')
    if not mapping_str:
        return jsonify({"errore": _("Missing column mapping")}), 400
        
    try:
        mapping = json.loads(mapping_str)
    except json.JSONDecodeError:
        return jsonify({"errore": _("Invalid mapping format")}), 400

    raw_content = file.stream.read()
    try: content = raw_content.decode("utf-8-sig")
    except UnicodeDecodeError: content = raw_content.decode("latin1")
    
    lines = [line for line in content.splitlines() if line.strip()]
    if not lines: return jsonify({"errore": _("The uploaded file is empty.")}), 400
        
    header_line = lines[0]
    delimiter = ';' if header_line.count(';') >= header_line.count(',') else ','
    
    stream = StringIO('\n'.join(lines), newline=None)
    csv_reader = csv.DictReader(stream, delimiter=delimiter)
    
    conn = get_db_connection()
    try:
        for row in csv_reader:
            col_date, col_asset_name, col_operation_type = mapping.get('date'), mapping.get('asset_name'), mapping.get('operation_type')
            col_price, col_fees, col_quantity, col_total = mapping.get('price_per_share'), mapping.get('fees'), mapping.get('quantity'), mapping.get('total_value')
            
            if not col_date or not col_asset_name: continue
            
            date_val, asset_val = row.get(col_date, ''), row.get(col_asset_name, '')
            if not date_val or not asset_val: continue
            
            try:
                data_op = ""
                for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%m/%d/%Y'):
                    try:
                        data_op = datetime.strptime(date_val.split(' ')[0], fmt).strftime('%Y-%m-%d')
                        break
                    except ValueError: pass
                if not data_op: data_op = date_val.split(' ')[0]
            except: continue
                
            def parse_num(col_name):
                if not col_name: return 0.0
                val_str = str(row.get(col_name, '0')).replace('€', '').replace('$', '').strip()
                if not val_str: return 0.0
                if ',' in val_str and '.' in val_str:
                    if val_str.rfind(',') > val_str.rfind('.'): val_str = val_str.replace('.', '').replace(',', '.')
                    else: val_str = val_str.replace(',', '')
                else:
                    val_str = val_str.replace(',', '.')
                try: return float(val_str)
                except: return 0.0

            raw_total = parse_num(col_total)
            raw_qty = parse_num(col_quantity)
            prezzo = parse_num(col_price)
            commissioni = parse_num(col_fees)
            
            op_val = row.get(col_operation_type, '') if col_operation_type else ''
            tipo = 'Buy'
            if op_val:
                op_lower = str(op_val).lower()
                if 'vendita' in op_lower or 'sell' in op_lower: tipo = 'Sell'
                elif 'dividendo' in op_lower or 'dividend' in op_lower: tipo = 'Dividend'
                elif 'acquisto' in op_lower or 'buy' in op_lower: tipo = 'Buy'
                else:
                    if raw_total < 0: tipo = 'Buy'
                    elif raw_total > 0: tipo = 'Sell'
            else:
                if raw_total < 0: tipo = 'Buy'
                elif raw_total > 0: tipo = 'Sell'

            qty = abs(raw_qty)
            totale = abs(raw_total)

            if (not col_total or totale == 0.0) and qty > 0 and prezzo > 0:
                totale = (prezzo * qty) + (commissioni if tipo == 'Buy' else -commissioni)
                
            if (not col_price or prezzo == 0.0) and qty > 0 and totale > 0:
                prezzo = totale / qty
            
            if tipo == 'Dividend':
                qty = prezzo = 0
                
            isin = asset_val.strip().upper()
            # Rispetta la colonna ticker se già valorizzata nel CSV
            ticker_csv = str(row.get(mapping.get('ticker') or '', '') or '').strip()
            if ticker_csv:
                ticker = ticker_csv
            else:
                ticker = resolve_ticker_from_isin(isin)
                
            tipo_asset = 'ETF'
            esistente = conn.execute('''SELECT 1 FROM transactions WHERE date = ? AND asset_name = ? AND operation_type = ? AND price_per_share = ? AND fees = ? AND quantity = ? AND total_value = ? AND portfolio_id = ?''', (data_op, isin, tipo, float(prezzo), float(commissioni), float(qty), float(totale), portfolio_id)).fetchone()
            
            if not esistente:
                conn.execute('''INSERT INTO transactions (date, asset_name, ticker, operation_type, price_per_share, fees, quantity, total_value, asset_type, portfolio_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', (data_op, isin, ticker, tipo, float(prezzo), float(commissioni), float(qty), float(totale), tipo_asset, portfolio_id))
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify({"errore": _("Import error: %(err)s", err=str(e))}), 500
    finally: conn.close()
    return jsonify({"messaggio": _("Custom import completed successfully!")}), 200

# --- 2.2 IMPORT PDF TRANSAZIONE ---
@app.route('/api/import_pdf', methods=['POST'])
def import_pdf():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    portfolio_id = request.args.get('portfolio_id')
    
    if 'file' not in request.files:
        return jsonify({"errore": _("No file uploaded")}), 400
        
    file = request.files['file']
    fonte = request.form.get('fonte', 'Directa')
    
    if file.filename == '':
        return jsonify({"errore": _("No file selected")}), 400
        
    if file and file.filename.lower().endswith('.pdf'):
        if PyPDF2 is None:
            return jsonify({"errore": _("PyPDF2 library not installed. Add it to the server with 'pip install PyPDF2'.")}), 500
            
        try:
            pdf_reader = PyPDF2.PdfReader(file)
            text = ""
            for page in pdf_reader.pages:
                text += page.extract_text() + "\n"
                
            data_op, nome_etf, ticker, tipo = None, None, None, 'Buy'
            prezzo, commissioni, qty, totale = 0.0, 0.0, 0.0, 0.0
            tipo_asset = 'ETF'
            
            def parse_ita_float(val_str):
                if not val_str: return 0.0
                return float(val_str.replace('.', '').replace(',', '.'))
                
            if fonte == 'Directa':
                # Estrazione ISIN
                isin_match = re.search(r'ISIN\s+([A-Z0-9]{12})', text, re.IGNORECASE)
                if not isin_match: return jsonify({"errore": _("ISIN code not found in PDF")}), 400
                isin = isin_match.group(1).upper()
                nome_etf = ticker = isin
                
                ticker = resolve_ticker_from_isin(isin)
                    
                # Tipo Operazione
                tipo_match = re.search(r'Tipo di Operazione:\s+(Acquisto|Vendita)', text, re.IGNORECASE)
                if tipo_match: 
                    tipo = 'Buy' if tipo_match.group(1).capitalize() == 'Acquisto' else 'Sell'
                
                # Estrazione Valori da Riga "Eseguito" (Data, Qta, Totale, Prezzo)
                eseguito_match = re.search(r'(\d{1,2}\.\d{2}\.\d{4})\s+\d{2}:\d{2}:\d{2}\s+Eseguito\s+([\d.,]+)\s+([\d.,]+)\s+([\d.,]+)', text)
                if eseguito_match:
                    data_op = datetime.strptime(eseguito_match.group(1), '%d.%m.%Y').strftime('%Y-%m-%d')
                    qty = parse_ita_float(eseguito_match.group(2))
                    totale = parse_ita_float(eseguito_match.group(3))
                    prezzo = parse_ita_float(eseguito_match.group(4))
                else:
                    return jsonify({"errore": _("Execution data (quantity, price, total) not found in PDF")}), 400
                    
                # Estrazione Commissioni
                comm_match = re.search(r'Commissioni:\s*([\d.,]+)', text)
                if comm_match: commissioni = parse_ita_float(comm_match.group(1))
   
            # Controllo duplicato e Inserimento DB
            if data_op and nome_etf and qty > 0:
                conn = get_db_connection()
                esistente = conn.execute('SELECT 1 FROM transactions WHERE date = ? AND asset_name = ? AND quantity = ? AND portfolio_id = ?', (data_op, nome_etf, qty, portfolio_id)).fetchone()
                if not esistente:
                    conn.execute('INSERT INTO transactions (date, asset_name, ticker, operation_type, price_per_share, fees, quantity, total_value, asset_type, portfolio_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (data_op, nome_etf, ticker, tipo, prezzo, commissioni, qty, totale, tipo_asset, portfolio_id))
                    conn.commit()
                    conn.close()
                    return jsonify({"messaggio": _("Transaction for %(name)s imported successfully!", name=nome_etf)}), 200
                conn.close()
                return jsonify({"errore": _("This transaction has already been imported into the portfolio.")}), 400
                
        except Exception as e:
            return jsonify({"errore": _("Error reading PDF: %(err)s", err=str(e))}), 500
            
    return jsonify({"errore": _("Invalid file format. Expected PDF.")}), 400

@app.route('/api/preview_pdf', methods=['POST'])
def preview_pdf():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    
    if 'file' not in request.files:
        return jsonify({"errore": _("No file uploaded")}), 400
        
    file = request.files['file']
    if file.filename == '':
        return jsonify({"errore": _("No file selected")}), 400
        
    if file and file.filename.lower().endswith('.pdf'):
        if PyPDF2 is None:
            return jsonify({"errore": _("PyPDF2 library not installed.")}), 500
            
        try:
            pdf_reader = PyPDF2.PdfReader(file)
            text = ""
            for page in pdf_reader.pages:
                text += page.extract_text() + "\n"
            return jsonify({"text": text}), 200
        except Exception as e:
            return jsonify({"errore": _("Error reading PDF: %(err)s", err=str(e))}), 500
            
    return jsonify({"errore": _("Invalid file format. Expected PDF.")}), 400

@app.route('/api/analyze_portfolio', methods=['POST'])
def analyze_portfolio():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    user_id = session['user_id']
    
    if not get_available_ai_providers():
        return jsonify({"errore": _("Nessun provider AI configurato. Imposta GEMINI_API_KEY o OPENROUTER_API_KEY nel file .env.")}), 400

    data = request.json or {}
    locale = get_locale()
    language_name = "Italian" if locale == 'it' else "English"

    # Normalize current data
    invested = data.get('investito') or data.get('invested')
    value = data.get('valore') or data.get('value')
    return_pct = data.get('rendimento') or data.get('return_pct')
    gain = data.get('guadagno') or data.get('gain')
    allocation = data.get('allocazione') or data.get('allocation')
    if isinstance(allocation, str):
        allocation = allocation.replace('<br>', '\n').replace('\r', '')

    portfolio_id = data.get('portfolio_id')
    past_snapshot = None
    if portfolio_id:
        conn = get_db_connection()
        owner = get_resource_owner(conn, 'portfolios', portfolio_id)
        conn.close()
        if owner != user_id:
            return jsonify({"errore": _("Portfolio not found or unauthorized")}), 404
        try:
            target_date = (datetime.today() - timedelta(days=30)).strftime('%Y-%m-%d')
            past_snapshot = get_portfolio_snapshot_at_date(int(portfolio_id), target_date)
        except Exception as e:
            print(f"Errore recupero snapshot storico in analyze_portfolio: {e}")

    # Format the prompt data concisely to minimize input tokens
    prompt_data = (
        f"T1 (Oggi):\n"
        f"- Capitale Investito: {invested}\n"
        f"- Valore Attuale: {value}\n"
        f"- Rendimento: {return_pct}%\n"
        f"- Guadagno: {gain}\n"
        f"- Allocazione:\n{allocation}\n"
    )

    if past_snapshot:
        alloc_past = ", ".join([f"{k}: €{v:,.2f}" for k, v in past_snapshot['allocation'].items()])
        prompt_data += (
            f"\nT0 (30 giorni fa):\n"
            f"- Capitale Investito: €{past_snapshot['invested']:,.2f}\n"
            f"- Valore Attuale: €{past_snapshot['value']:,.2f}\n"
            f"- Rendimento: {past_snapshot['return_pct']:.2f}%\n"
            f"- Guadagno: €{past_snapshot['gain']:,.2f}\n"
            f"- Allocazione: {alloc_past}\n"
        )

    prompt = f"""Role: Professional financial advisor (objective analysis only).
Task: Analyze the portfolio snapshot and perform a concise comparison of performance and allocation changes compared to 30 days ago (if T0 data is present).
Guidelines:
- Be extremely concise and direct (max 150 words).
- Avoid introductory boilerplate, generic phrases, or financial disclaimers.
- Focus only on significant performance changes and asset allocation shifts.
- Format response in Markdown (using headers, bold text, bullet points).
- Respond entirely in {language_name}.

Portfolio Data:
{prompt_data}"""

    res = execute_ai_completion(prompt, user_id=user_id)
    if not res['success']:
        return jsonify({"errore": res.get('error') or _("Errore durante l'analisi")}), 500

    markdown_text = strip_markdown_fences(res['text']).replace("```markdown", "").replace("```html", "").replace("```", "").strip()
    return jsonify({
        "analisi": markdown_text,
        "provider": res.get('provider'),
        "model": res.get('model')
    }), 200

# --- 3. PREZZI REAL-TIME (OGGI) ---
@app.route('/api/prezzo/<ticker>', methods=['GET'])
def ottieni_prezzo(ticker):
    ticker = ticker.strip().upper()
    headers = {'User-Agent': 'Mozilla/5.0'}

    # 1. Controllo ISIN per BTP ed altre obbligazioni
    if re.match(r'^[A-Z]{2}[A-Z0-9]{10}$', ticker):
        fetch_symbol = ticker
        if not ticker.startswith('IT'):
            fetch_symbol = resolve_ticker_from_isin(ticker)
            
        if re.match(r'^[A-Z]{2}[A-Z0-9]{10}$', fetch_symbol):
            # 1a: Scraping diretto da Borsa Italiana (MOT / EuroTLX) per quotazione odierna più recente
            try:
                prezzo_bi, data_bi = get_borsa_italiana_bond_price(ticker)
                if prezzo_bi is not None:
                    try:
                        conn = get_db_connection()
                        conn.execute(
                            'INSERT OR REPLACE INTO price_history (date, ticker, price) VALUES (?, ?, ?)',
                            (data_bi, ticker, float(prezzo_bi))
                        )
                        conn.commit()
                        conn.close()
                    except Exception:
                        pass
                    return jsonify({"prezzo": float(prezzo_bi), "data": data_bi})
            except Exception as e:
                print(f"Errore scraping Borsa Italiana per {ticker}: {e}")

            # Fallback 1b: tvdatafeed (se non quotato su MOT / EuroTLX)
            try:
                # Recupera i dati storici completi dalla cache (o li scarica se non presenti/scaduti)
                data_btp = get_tv_hist_cached(fetch_symbol)
                if data_btp is not None and not data_btp.empty and 'close' in data_btp.columns:
                    prezzo = data_btp['close'].iloc[-1]
                    data_ultima = data_btp.index[-1].strftime('%Y-%m-%d')
                    return jsonify({"prezzo": float(prezzo), "data": data_ultima})
            except Exception as e:
                print(f"Errore tvdatafeed (live) per {fetch_symbol}: {e}")
            
    # 2. Fallback su Yahoo Finance (per ticker azioni/ETF o ISIN risolti)
    yahoo_ticker = ticker
    if re.match(r'^[A-Z]{2}[A-Z0-9]{10}$', ticker) and not ticker.startswith('IT'):
        yahoo_ticker = resolve_ticker_from_isin(ticker)
    elif ticker.startswith('IT') and re.match(r'^[A-Z]{2}[A-Z0-9]{10}$', ticker):
        resolved = resolve_ticker_from_isin(ticker)
        if resolved != ticker:
            yahoo_ticker = resolved

    try:
        url_yahoo = f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_ticker}"
        risposta = requests.get(url_yahoo, headers=headers, timeout=5)
        if risposta.status_code == 200:
            dati = risposta.json()
            if dati.get('chart') and dati['chart'].get('result'):
                meta = dati['chart']['result'][0]['meta']
                prezzo = meta.get('regularMarketPrice')
                if prezzo is not None:
                    timestamp = meta.get('regularMarketTime')
                    if timestamp:
                        data_ultima = datetime.fromtimestamp(timestamp).strftime('%Y-%m-%d')
                    else:
                        data_ultima = datetime.today().strftime('%Y-%m-%d')
                    try:
                        conn = get_db_connection()
                        conn.execute(
                            'INSERT OR REPLACE INTO price_history (date, ticker, price) VALUES (?, ?, ?)',
                            (data_ultima, ticker, float(prezzo))
                        )
                        conn.commit()
                        conn.close()
                    except Exception:
                        pass
                    return jsonify({"prezzo": float(prezzo), "data": data_ultima})
    except Exception as e:
        print(f"Errore Yahoo Finance: {e}")

    # 3. Fallback su storico locale (price_history) per evitare 404 in caso di indisponibilità provider
    try:
        conn = get_db_connection()
        row = conn.execute(
            'SELECT price, date FROM price_history WHERE ticker = ? OR ticker = ? ORDER BY date DESC LIMIT 1',
            (ticker, yahoo_ticker)
        ).fetchone()
        conn.close()
        if row and row['price'] is not None:
            return jsonify({"prezzo": float(row['price']), "data": row['date'], "cached": True}), 200
    except Exception as e:
        print(f"Errore fallback price_history per {ticker}: {e}")

    return jsonify({"prezzo": None, "data": None}), 404


# --- 4. LA MACCHINA DEL TEMPO: SERIE STORICHE ---
@app.route('/api/historical_performance', methods=['GET'])
def historical_performance():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    portfolio_id = request.args.get('portfolio_id')
    
    conn = get_db_connection()
    transactions = conn.execute('SELECT * FROM transactions WHERE portfolio_id = ? ORDER BY date ASC', (portfolio_id,)).fetchall()
    conn.close()

    if not transactions:
        return jsonify({"date": [], "values": [], "invested": [], "tickers": {}, "api_errors": []})

    lista_transactions = [dict(row) for row in transactions]

    # Identifichiamo tutti gli ISIN unici e i loro ticker associati
    tutti_gli_isin_unici = {t['asset_name'].strip().upper() for t in lista_transactions}
    tickers_yahoo = []
    tickers_btp = []
    # Mappa l'ISIN (nomeEtf) al ticker da usare per scaricare i dati.
    isin_to_fetch_ticker_map = {t['asset_name'].strip().upper(): t['ticker'].strip().upper() if t.get('ticker') else t['asset_name'].strip().upper() for t in lista_transactions}

    # Creiamo un set di ISIN che sono classificati come Obbligazioni Singole
    obbligazioni_singole_isin = {
        t['asset_name'].strip().upper() 
        for t in lista_transactions 
        if t.get('asset_type') == 'Single Bonds' or t.get('asset_type') == 'Obbligazioni Singole'
    }

    for isin in tutti_gli_isin_unici:
        fetch_ticker = isin_to_fetch_ticker_map.get(isin, isin)
        
        is_bond = (
            re.match(r'^[A-Z]{2}[A-Z0-9]{10}$', isin) and
            isin in obbligazioni_singole_isin
        )

        if is_bond:
            tickers_btp.append(fetch_ticker) # Per i BTP, il fetch_ticker è l'ISIN stesso
        else:
            tickers_yahoo.append(fetch_ticker)

    tickers_benchmarks = ['VWCE.MI', 'VNGA80.MI', 'VNGA60.MI', 'VNGA40.MI', 'VNGA20.MI', 'AGGH.MI']
    tickers_yahoo_lista = list(set(tickers_yahoo + tickers_benchmarks))

    # Definiamo la linea temporale
    data_inizio_str = lista_transactions[0]['date']
    data_inizio = datetime.strptime(data_inizio_str, '%Y-%m-%d')
    oggi = datetime.today()

    api_errors = []
    tutti_i_tickers = list(set(tickers_yahoo_lista + tickers_btp))
    
    # Carica cache dal DB
    conn_db = get_db_connection()
    if tutti_i_tickers:
        placeholders = ','.join(['?'] * len(tutti_i_tickers))
        query = f"SELECT date, ticker, price FROM price_history WHERE date >= ? AND ticker IN ({placeholders})"
        df_db = pd.read_sql_query(query, conn_db, params=[data_inizio_str] + tutti_i_tickers)
    else:
        df_db = pd.DataFrame()
    conn_db.close()

    cache_mercato = pd.DataFrame()
    if not df_db.empty:
        df_db['date'] = pd.to_datetime(df_db['date'])
        cache_mercato = df_db.pivot(index='date', columns='ticker', values='price')

    all_price_series = []
    new_data_frames = []
    oggi_str = oggi.strftime('%Y-%m-%d')

    # Scarichiamo la storia dei prezzi per i ticker supportati da Yahoo
    if tickers_yahoo_lista:
        # Raggruppa i ticker per data di inizio mancante per minimizzare il traffico API
        fetch_groups = {}
        for ticker in tickers_yahoo_lista:
            start_fetch = data_inizio_str
            if not cache_mercato.empty and ticker in cache_mercato.columns:
                valid_dates = cache_mercato[ticker].dropna().index
                if len(valid_dates) > 0:
                    start_fetch = (valid_dates.max() + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
            
            if start_fetch <= oggi_str:
                if start_fetch not in fetch_groups:
                    fetch_groups[start_fetch] = []
                fetch_groups[start_fetch].append(ticker)

        for start_date, tickers_group in fetch_groups.items():
            try:
                data = yf.download(tickers_group, start=start_date, progress=False)
                if not data.empty:
                    close_prices = data.get('Close')
                    if close_prices is not None:
                        if isinstance(close_prices, pd.DataFrame):
                            for ticker in close_prices.columns:
                                s = close_prices[ticker].dropna()
                                if not s.empty:
                                    s.name = ticker
                                    new_data_frames.append(s)
                        elif isinstance(close_prices, pd.Series):
                            s = close_prices.dropna()
                            if not s.empty:
                                s.name = tickers_group[0]
                                new_data_frames.append(s)
                else:
                    api_errors.append(f"yfinance (nessun dato per {tickers_group})")
            except Exception as e:
                print(f"Errore nel download storico da yfinance: {e}")
                api_errors.append("yfinance")

    # Scarichiamo dati storici per BTP con tvdatafeed
    if tickers_btp:
        for ticker in tickers_btp:
            start_fetch = data_inizio_str
            if not cache_mercato.empty and ticker in cache_mercato.columns:
                valid_dates = cache_mercato[ticker].dropna().index
                if len(valid_dates) > 0:
                    start_fetch = (valid_dates.max() + pd.Timedelta(days=1)).strftime('%Y-%m-%d')

            if start_fetch <= oggi_str:
                downloaded = False
                try:
                    data_btp = get_tv_hist_cached(ticker)
                    if data_btp is not None and not data_btp.empty and 'close' in data_btp.columns:
                        data_btp_copy = data_btp.copy()
                        data_btp_copy.index = data_btp_copy.index.tz_localize(None)
                        btp_series = data_btp_copy['close'].rename(ticker)
                        btp_series = btp_series[btp_series.index >= start_fetch]
                        if not btp_series.empty:
                            new_data_frames.append(btp_series)
                        downloaded = True
                        print(f"Dati storici per BTP {ticker} scaricati con successo.")
                except Exception as e:
                    print(f"Errore tvdatafeed per {ticker}: {e}. Tentativo con Borsa Italiana...")

                if not downloaded:
                    p_bi, d_bi = get_borsa_italiana_bond_price(ticker)
                    if p_bi is not None:
                        bi_series = pd.Series([float(p_bi)], index=[pd.to_datetime(d_bi)], name=ticker)
                        bi_series = bi_series[bi_series.index >= start_fetch]
                        if not bi_series.empty:
                            new_data_frames.append(bi_series)
                        downloaded = True
                        print(f"Prezzo odierno per BTP {ticker} scaricato da Borsa Italiana.")
                if not downloaded:
                    api_errors.append(f"tvdatafeed ({ticker})")

    # Combiniamo tutte le serie in un unico DataFrame
    dati_mercato_nuovi = pd.DataFrame()
    if new_data_frames:
        dati_mercato_nuovi = pd.concat(new_data_frames, axis=1, sort=False)
        dati_mercato_nuovi.index = pd.to_datetime(dati_mercato_nuovi.index)
        if getattr(dati_mercato_nuovi.index, 'tz', None) is not None:
            dati_mercato_nuovi.index = dati_mercato_nuovi.index.tz_localize(None)
            
        # Salva i nuovi dati nel database
        records = [(date.strftime('%Y-%m-%d'), str(ticker), float(prezzo)) 
                   for date, row in dati_mercato_nuovi.iterrows() 
                   for ticker, prezzo in row.items() if pd.notna(prezzo)]
        
        if records:
            conn_db = get_db_connection()
            conn_db.executemany('INSERT OR REPLACE INTO price_history (date, ticker, price) VALUES (?, ?, ?)', records)
            conn_db.commit()
            conn_db.close()

    dati_mercato = pd.DataFrame()
    if not cache_mercato.empty:
        if not dati_mercato_nuovi.empty:
            dati_mercato = dati_mercato_nuovi.combine_first(cache_mercato)
        else:
            dati_mercato = cache_mercato
    else:
        dati_mercato = dati_mercato_nuovi

    if not dati_mercato.empty:
        dati_mercato.ffill(inplace=True)

    # Creiamo un calendario giornaliero
    calendario = pd.date_range(start=data_inizio, end=oggi)
    
    quote_attuali = {}
    tickers_history = { isin: {"values": [], "invested": [], "dividends": []} for isin in tutti_gli_isin_unici }
    benchmarks_history = { b: [] for b in tickers_benchmarks }

    # Raggruppiamo le transazioni per data per maggiore velocità
    transactions_by_date = {}
    for t in lista_transactions:
        d = t['date']
        transactions_by_date.setdefault(d, []).append(t)

    # CALCOLO GIORNO PER GIORNO
    date_formattate = []
    storico_valore = []
    storico_investito = []
    storico_dividendi = []
    for giorno in calendario:
        data_str = giorno.strftime('%Y-%m-%d')

        # 1. Controlliamo se in questo giorno abbiamo comprato o venduto qualcosa
        if data_str in transactions_by_date:
            for t in transactions_by_date[data_str]:
                isin = t['asset_name'].strip().upper()
                if isin not in quote_attuali:
                    quote_attuali[isin] = {'quote': 0, 'costo': 0, 'dividendi': 0}

                if t['operation_type'] in ['Acquisto', 'Buy']:
                    quote_attuali[isin]['quote'] += t['quantity']
                    quote_attuali[isin]['costo'] += t['total_value']
                elif t['operation_type'] in ['Vendita', 'Sell']:
                    if quote_attuali[isin]['quote'] > 0:
                        pmc = quote_attuali[isin]['costo'] / quote_attuali[isin]['quote']
                        quote_attuali[isin]['quote'] -= t['quantity']
                        quote_attuali[isin]['costo'] -= pmc * t['quantity']
                elif t['operation_type'] in ['Dividendo', 'Dividend']:
                    quote_attuali[isin]['dividendi'] += t['total_value']

        # 2. Calcoliamo il Valore e l'Investito del portafoglio in questo giorno
        valore_giorno = 0
        investito_giorno = 0
        dividendi_giorno = 0
        for isin in tutti_gli_isin_unici:
            fetch_ticker = isin_to_fetch_ticker_map.get(isin, isin)
            dati = quote_attuali.get(isin, {'quote': 0, 'costo': 0, 'dividendi': 0})
            valore_ticker = 0
            investito_ticker = dati['costo']
            dividendi_ticker = dati['dividendi']
            
            if dati['quote'] > 0:
                # Se abbiamo dati storici per questo ticker, usiamoli
                if not dati_mercato.empty and fetch_ticker in dati_mercato.columns and not dati_mercato[fetch_ticker].dropna().empty:
                    try:
                        # Usiamo 'asof' per trovare l'ultimo prezzo valido fino a quel giorno (gestisce i weekend)
                        prezzo = dati_mercato[fetch_ticker].asof(pd.Timestamp(giorno))
                        if pd.notna(prezzo):
                            valore_ticker = prezzo * dati['quote']
                        else: # Se non ci sono dati storici prima di questa data, usiamo il costo
                            valore_ticker = dati['costo']
                    except Exception as e:
                        print(f"Errore nel calcolo del valore per {isin} il {giorno}: {e}")
                        valore_ticker = dati['costo'] # Fallback in caso di errore
                else:
                    # Altrimenti, usiamo il valore di carico
                    valore_ticker = dati['costo']

            tickers_history[isin]["values"].append(valore_ticker)
            tickers_history[isin]["invested"].append(investito_ticker)
            tickers_history[isin]["dividends"].append(dividendi_ticker)
            
            valore_giorno += valore_ticker
            investito_giorno += investito_ticker
            dividendi_giorno += dividendi_ticker

        # 3. Estraiamo il prezzo dei benchmark
        for b in tickers_benchmarks:
            prezzo_b = 0
            if not dati_mercato.empty and b in dati_mercato.columns and not dati_mercato[b].dropna().empty:
                try:
                    p = dati_mercato[b].asof(pd.Timestamp(giorno))
                    if pd.notna(p):
                        prezzo_b = float(p)
                except Exception:
                    pass
            benchmarks_history[b].append(prezzo_b)

        # Salviamo il "fotogramma" di questa giornata
        date_formattate.append(data_str)
        storico_valore.append(valore_giorno)
        storico_investito.append(investito_giorno)
        storico_dividendi.append(dividendi_giorno)

    # Restituiamo i 3 array pronti per Chart.js!
    return jsonify({
        "date": date_formattate,
        "values": storico_valore,
        "invested": storico_investito,
        "dividends": storico_dividendi,
        "tickers": tickers_history,
        "isin_map": isin_to_fetch_ticker_map,
        "benchmarks": benchmarks_history,
        "api_errors": list(set(api_errors))
    })

# --- 5. INTEGRAZIONE WALLET (BUDGETBAKERS) ---
@app.route('/api/wallet/categories', methods=['GET'])
def get_wallet_categories():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    return jsonify({
        "taxonomy": get_taxonomy_hierarchy(),
        "macros": MACRO_CATEGORIES,
        "categoryToGroup": CATEGORY_TO_GROUP
    })

@app.route('/api/wallet/transactions', methods=['GET', 'POST'])
def get_wallet_transactions():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    wallet_id = request.args.get('wallet_id')

    if request.method == 'POST':
        data = request.json
        if not data:
            return jsonify({"errore": _("Missing data")}), 400

        date = (data.get('date') or '').strip()
        account = (data.get('account') or '').strip()
        category = (data.get('category') or '').strip()
        currency = data.get('currency', 'EUR')
        note = (data.get('note') or '').strip()
        tx_type = data.get('type', 'Expense')

        try:
            amount = float(data.get('amount', 0))
        except (ValueError, TypeError):
            return jsonify({"errore": _("Invalid amount")}), 400

        if not date or not account or not category:
            return jsonify({"errore": _("Date, account and category are required")}), 400

        if tx_type == 'Expense' and amount > 0:
            amount = -amount
        elif tx_type == 'Income' and amount < 0:
            amount = abs(amount)

        macro_cat = get_macro_category(category)
        conn = get_db_connection()
        try:
            conn.execute('''
                INSERT INTO wallet_transactions (wallet_id, account, category, currency, amount, date, note, type, macro_category)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (wallet_id, account, category, currency, amount, date, note, tx_type, macro_cat))
            execute_wallet_triggers(conn, session['user_id'], [{
                'date': date, 'amount': amount, 'note': note, 'category': category, 'account': account, 'type': tx_type
            }])
            conn.commit()
            return jsonify({"messaggio": _("Transaction added successfully")}), 201
        except Exception as e:
            conn.rollback()
            return jsonify({"errore": str(e)}), 500
        finally:
            conn.close()

    conn = get_db_connection()
    rows = conn.execute('SELECT * FROM wallet_transactions WHERE wallet_id = ? ORDER BY date DESC', (wallet_id,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/wallet/transactions/<int:transaction_id>/category', methods=['PUT'])
def update_wallet_transaction_category(transaction_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    
    data = request.json
    new_category = (data.get('category') or '').strip()
    
    if not new_category:
        return jsonify({"errore": _("Missing category")}), 400
    
    macro_cat = get_macro_category(new_category)
    conn = get_db_connection()
    try:
        conn.execute('UPDATE wallet_transactions SET category = ?, macro_category = ? WHERE id = ?', (new_category, macro_cat, transaction_id))
        conn.commit()
        return jsonify({"messaggio": _("Category updated successfully"), "macro_category": macro_cat}), 200
    except Exception as e:
        conn.rollback()
        return jsonify({"errore": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/wallet/transactions/<int:transaction_id>', methods=['PUT', 'DELETE'])
def manage_single_wallet_transaction(transaction_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    
    conn = get_db_connection()
    try:
        tx = conn.execute('''
            SELECT wt.id, wt.wallet_id 
            FROM wallet_transactions wt
            JOIN wallets w ON wt.wallet_id = w.id
            WHERE wt.id = ? AND w.user_id = ?
        ''', (transaction_id, session['user_id'])).fetchone()
        
        if not tx:
            return jsonify({"errore": _("Transaction not found or unauthorized")}), 404
            
        if request.method == 'DELETE':
            conn.execute('DELETE FROM wallet_transactions WHERE id = ?', (transaction_id,))
            conn.commit()
            return jsonify({"messaggio": _("Transaction deleted successfully")}), 200
            
        elif request.method == 'PUT':
            data = request.json
            if not data:
                return jsonify({"errore": _("Missing data")}), 400
                
            date = data.get('date')
            account = (data.get('account') or '').strip()
            category = (data.get('category') or '').strip()
            currency = data.get('currency', 'EUR')
            note = data.get('note', '')
            tx_type = data.get('type', 'Expense')
            
            try:
                amount = float(data.get('amount', 0))
            except (ValueError, TypeError):
                return jsonify({"errore": _("Invalid amount")}), 400
                
            if not date or not account or not category:
                return jsonify({"errore": _("Date, account and category are required")}), 400
                
            if tx_type == 'Expense' and amount > 0:
                amount = -amount
            elif tx_type == 'Income' and amount < 0:
                amount = abs(amount)
                
            macro_cat = get_macro_category(category)
            conn.execute('''
                UPDATE wallet_transactions 
                SET date = ?, account = ?, category = ?, macro_category = ?, currency = ?, amount = ?, note = ?, type = ?
                WHERE id = ?
            ''', (date, account, category, macro_cat, currency, amount, note, tx_type, transaction_id))
            execute_wallet_triggers(conn, session['user_id'], [{
                'date': date, 'amount': amount, 'note': note, 'category': category, 'account': account, 'type': tx_type
            }])
            conn.commit()
            return jsonify({"messaggio": _("Transaction updated successfully"), "macro_category": macro_cat}), 200
    except Exception as e:
        conn.rollback()
        return jsonify({"errore": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/wallet/account_config', methods=['GET', 'POST'])
def manage_wallet_account_config():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    wallet_id = request.args.get('wallet_id')
    conn = get_db_connection()
    
    if request.method == 'POST':
        data = request.json
        account = data.get('account')
        if 'in_net_worth' in data:
            conn.execute('''
                INSERT INTO wallet_account_config (wallet_id, account, in_net_worth) VALUES (?, ?, ?)
                ON CONFLICT (wallet_id, account) DO UPDATE SET in_net_worth = excluded.in_net_worth
            ''', (wallet_id, account, 1 if data['in_net_worth'] else 0))
        else:
            conn.execute('''
                INSERT INTO wallet_account_config (wallet_id, account, initial_balance, excluded) VALUES (?, ?, ?, ?)
                ON CONFLICT (wallet_id, account) DO UPDATE SET initial_balance = excluded.initial_balance, excluded = excluded.excluded
            ''', (wallet_id, account, float(data.get('initial_balance', 0)), 1 if data.get('excluded') else 0))
        conn.commit()
        conn.close()
        return jsonify({"messaggio": _("Configuration saved!")}), 200
        
    elif request.method == 'GET':
        rows = conn.execute('SELECT * FROM wallet_account_config WHERE wallet_id = ?', (wallet_id,)).fetchall()
        conn.close()
        return jsonify([dict(r) for r in rows])

@app.route('/api/wallet/transactions/all', methods=['DELETE'])
def delete_all_wallet_transactions():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    wallet_id = request.args.get('wallet_id')
    conn = get_db_connection()
    conn.execute('DELETE FROM wallet_transactions WHERE wallet_id = ?', (wallet_id,))
    conn.commit()
    conn.close()
    return jsonify({"messaggio": _("All Wallet transactions deleted!")}), 200

@app.route('/api/wallet/transactions/bulk', methods=['DELETE'])
def delete_bulk_wallet_transactions():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    wallet_id = request.args.get('wallet_id')
    
    data = request.json
    ids = data.get('ids', [])
    
    if not ids:
        return jsonify({"errore": _("No transactions selected")}), 400
        
    conn = get_db_connection()
    try:
        placeholders = ','.join(['?'] * len(ids))
        query = f'DELETE FROM wallet_transactions WHERE wallet_id = ? AND id IN ({placeholders})'
        conn.execute(query, [wallet_id] + ids)
        conn.commit()
        return jsonify({"messaggio": _("Selected transactions deleted!")}), 200
    except Exception as e:
        conn.rollback()
        return jsonify({"errore": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/wallet/export_csv', methods=['GET'])
def export_wallet_csv():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    wallet_id = request.args.get('wallet_id')
    conn = get_db_connection()
    
    p_row = conn.execute('SELECT name FROM wallets WHERE id = ? AND user_id = ?', (wallet_id, session['user_id'])).fetchone()
    nome_portafoglio = p_row['name'] if p_row else "portfolio"
    
    transactions = conn.execute('SELECT * FROM wallet_transactions WHERE wallet_id = ? ORDER BY date ASC', (wallet_id,)).fetchall()
    conn.close()

    si = StringIO()
    cw = csv.writer(si)
    cw.writerow(['account', 'category', 'currency', 'amount', 'date', 'note', 'type'])
    
    for t in transactions:
        cw.writerow([t['account'], t['category'], t['currency'], t['amount'], t['date'], t['note'], t['type']])

    data_str = datetime.today().strftime('%Y%m%d')
    username = session.get('username', 'utente')
    nome_safe = "".join(c if c.isalnum() else "_" for c in nome_portafoglio)
    filename = f"{data_str}_{username}_{nome_safe}_wallet.csv"

    output = make_response(si.getvalue())
    output.headers["Content-Disposition"] = f"attachment; filename={filename}"
    output.headers["Content-type"] = "text/csv"
    return output

@app.route('/api/wallet/import_csv', methods=['POST'])
def import_wallet_csv():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    wallet_id = request.args.get('wallet_id')
    if 'file' not in request.files: return jsonify({"errore": _("No file uploaded")}), 400
    file = request.files['file']
    fonte = request.form.get('fonte', 'CoTrack')
    if file.filename == '': return jsonify({"errore": _("No file selected")}), 400
    if file and file.filename.endswith('.csv'):
        raw_content = file.stream.read()
        try: content = raw_content.decode("utf-8-sig")
        except UnicodeDecodeError: content = raw_content.decode("latin1")
        
        lines = [line for line in content.splitlines() if line.strip()]
        if not lines:
            return jsonify({"errore": _("The uploaded file is empty.")}), 400
            
        header_line = lines[0]
        delimiter = ';' if header_line.count(';') >= header_line.count(',') else ','
        
        conn = get_db_connection()
        try:
            # Recuperiamo le transazioni esistenti per non duplicarle
            esistenti = conn.execute('SELECT account, category, currency, amount, date, note, type FROM wallet_transactions WHERE wallet_id = ?', (wallet_id,)).fetchall()
            esistenti_set = set()
            for r in esistenti:
                esistenti_set.add((
                    r['account'] or '',
                    r['category'] or '',
                    r['currency'] or '',
                    round(r['amount'], 2) if r['amount'] is not None else 0.0,
                    r['date'] or '',
                    r['note'] or '',
                    r['type'] or ''
                ))

            stream = StringIO('\n'.join(lines), newline=None)
            csv_reader = csv.DictReader(stream, delimiter=delimiter)
            records = []
            
            total_rows = 0
            parsed_rows = 0
            gia_importati = 0

            if fonte == 'CoTrack':
                for row in csv_reader:
                    if not any(row.values()): continue
                    total_rows += 1
                    
                    account = row.get('account', '')
                    category = row.get('category', '')
                    currency = row.get('currency', '')
                    
                    try: amount = float(row.get('amount', 0))
                    except ValueError: continue
                    
                    data_op = row.get('date', row.get('data_operazione', ''))
                    if not data_op: continue
                    
                    note = row.get('note', '')
                    t_type = row.get('type', '')
                    
                    record_tuple = (account, category, currency, round(amount, 2), data_op, note, t_type)
                    if record_tuple in esistenti_set:
                        gia_importati += 1
                        parsed_rows += 1
                        continue
                        
                    records.append((wallet_id, account, category, currency, amount, data_op, note, t_type, get_macro_category(category)))
                    esistenti_set.add(record_tuple)
                    parsed_rows += 1
            else:
                for row in csv_reader:
                    row_lower = {}
                    for k, v in row.items():
                        if k:
                            clean_k = str(k).strip().strip('"\'').lower()
                            clean_v = str(v).strip().strip('"\'') if v else ''
                            row_lower[clean_k] = clean_v
                    
                    if not any(row_lower.values()): continue
                    
                    total_rows += 1

                    account = row_lower.get('account', row_lower.get('conto', ''))
                    category = row_lower.get('category', row_lower.get('categoria', ''))
                    currency = row_lower.get('currency', row_lower.get('valuta', 'EUR'))
                    note = row_lower.get('note', row_lower.get('nota', ''))
                    
                    amount_str = row_lower.get('amount', row_lower.get('importo', ''))
                    if not amount_str:
                        for k, v in row_lower.items():
                            if 'amount' in k or 'importo' in k:
                                amount_str = v
                                break
                    if not amount_str: amount_str = '0'
                    
                    amount_str = amount_str.replace('€', '').replace('$', '').strip()
                    amount_str = amount_str.replace('€', '').replace('$', '').replace('+', '').strip()
                    # Manteniamo il segno meno ma rimuoviamo gli spazi vuoti
                    amount_str = amount_str.replace(' ', '')
                    
                    if ',' in amount_str and '.' in amount_str:
                        if amount_str.rfind(',') > amount_str.rfind('.'):
                            amount_str = amount_str.replace('.', '').replace(',', '.')
                        else:
                            amount_str = amount_str.replace(',', '')
                    else:
                        amount_str = amount_str.replace(',', '.')
                        
                    try: amount = float(amount_str)
                    except ValueError: amount = 0.0
                    except ValueError: 
                        continue # Errore di parsing per l'importo
                    
                    date_str = row_lower.get('date', row_lower.get('data', ''))
                    if not date_str:
                        for k, v in row_lower.items():
                            if 'date' in k or 'data' in k:
                                date_str = v
                                break
                                
                    data_op = ""
                    if date_str:
                        date_str_clean = date_val.split(' ')[0] if 'date_val' in locals() else date_str.split(' ')[0]
                        try: data_op = datetime.strptime(date_str_clean, '%Y-%m-%d').strftime('%Y-%m-%d')
                        except:
                            try: data_op = datetime.strptime(date_str_clean, '%d/%m/%Y').strftime('%Y-%m-%d')
                            except:
                                try: data_op = datetime.strptime(date_str_clean, '%d-%m-%Y').strftime('%Y-%m-%d')
                                except: data_op = date_str_clean
                        for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%m/%d/%Y'):
                            try:
                                data_op = datetime.strptime(date_str_clean, fmt).strftime('%Y-%m-%d')
                                break
                            except ValueError:
                                pass
                                
                    if not data_op: continue
                    
                    record_type = row_lower.get('payment type', row_lower.get('tipo pagamento', row_lower.get('type', row_lower.get('tipo', ''))))
                    rt_lower = record_type.lower() if record_type else ''
                    cat_lower = category.lower()
                    
                    is_transfer = any(kw in rt_lower or kw in cat_lower for kw in ['transfer', 'trasferiment', 'trasferisci', 'preleva', 'giroconto'])
                    
                    if is_transfer:
                        t_type = 'Transfer'
                        if any(kw in rt_lower for kw in ['expense', 'spesa', 'uscita', 'preleva', 'prelievo', 'debit', 'outflow']):
                            if amount > 0: amount = -amount
                        elif any(kw in rt_lower for kw in ['income', 'entrata', 'ricarica', 'deposito', 'versamento', 'credit', 'inflow']):
                            if amount < 0: amount = -amount
                    else:
                        if 'expense' in rt_lower or 'spesa' in rt_lower or 'uscita' in rt_lower:
                            t_type = 'Expense'
                            if amount > 0: amount = -amount
                        elif 'income' in rt_lower or 'entrata' in rt_lower:
                            t_type = 'Income'
                            if amount < 0: amount = -amount
                        else:
                            t_type = 'Expense' if amount < 0 else 'Income'
                    
                    # Controllo Duplicati
                    record_tuple = (account, category, currency, round(amount, 2), data_op, note, t_type)
                    
                    if record_tuple in esistenti_set:
                        gia_importati += 1
                        parsed_rows += 1 # Parsata con successo ma ignorata poiché duplicata
                        continue
                        
                    macro_cat = get_macro_category(category)
                    records.append((wallet_id, account, category, currency, amount, data_op, note, t_type, macro_cat))
                    esistenti_set.add(record_tuple)
                    parsed_rows += 1
                
            if records:
                conn.executemany('''
                    INSERT INTO wallet_transactions (wallet_id, account, category, currency, amount, date, note, type, macro_category)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', records)
                execute_wallet_triggers(conn, session['user_id'], records)
                conn.commit()
                
            if parsed_rows < total_rows:
                non_importati = total_rows - parsed_rows
                msg = _("Imported %(count)s new transactions. (Ignored %(ignored)s already present). WARNING: %(errors)s rows were not read correctly.", count=len(records), ignored=gia_importati, errors=non_importati)
            else:
                msg = _("Imported %(count)s new transactions successfully! (Ignored %(ignored)s already present).", count=len(records), ignored=gia_importati)
                
            return jsonify({"messaggio": msg}), 200
        except Exception as e:
            conn.rollback()
            return jsonify({"errore": f"Errore durante l'importazione: {str(e)}"}), 500
        finally: conn.close()
    return jsonify({"errore": _("Invalid file format. Expected CSV.")}), 400

@app.route('/api/wallet/import_custom_csv', methods=['POST'])
def import_custom_wallet_csv():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    wallet_id = request.args.get('wallet_id')
    
    if 'file' not in request.files:
        return jsonify({"errore": _("No file uploaded")}), 400

    file = request.files['file']
    mapping_str = request.form.get('mapping')
    if not mapping_str:
        return jsonify({"errore": _("Missing column mapping")}), 400
        
    try:
        mapping = json.loads(mapping_str)
    except json.JSONDecodeError:
        return jsonify({"errore": _("Invalid mapping format")}), 400

    raw_content = file.stream.read()
    try: content = raw_content.decode("utf-8-sig")
    except UnicodeDecodeError: content = raw_content.decode("latin1")
    
    lines = [line for line in content.splitlines() if line.strip()]
    if not lines: return jsonify({"errore": _("The uploaded file is empty.")}), 400
        
    header_line = lines[0]
    delimiter = ';' if header_line.count(';') >= header_line.count(',') else ','
    
    conn = get_db_connection()
    try:
        esistenti = conn.execute('SELECT account, category, currency, amount, date, note, type FROM wallet_transactions WHERE wallet_id = ?', (wallet_id,)).fetchall()
        esistenti_set = set()
        for r in esistenti:
            esistenti_set.add((
                r['account'] or '',
                r['category'] or '',
                r['currency'] or '',
                round(r['amount'], 2) if r['amount'] is not None else 0.0,
                r['date'] or '',
                r['note'] or '',
                r['type'] or ''
            ))

        stream = StringIO('\n'.join(lines), newline=None)
        csv_reader = csv.DictReader(stream, delimiter=delimiter)
        records = []
        gia_importati = 0
        parsed_rows = 0
        total_rows = 0
        
        for row in csv_reader:
            total_rows += 1
            col_date, col_account, col_amount = mapping.get('date'), mapping.get('account'), mapping.get('amount')
            col_category, col_type, col_note = mapping.get('category'), mapping.get('type'), mapping.get('note')
            
            if not col_date or not col_account or not col_amount: continue
            
            date_val, account = row.get(col_date, ''), row.get(col_account, '')
            if not date_val or not account: continue
            
            data_op = ""
            date_str_clean = date_val.replace('T', ' ').split(' ')[0]
            for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%m/%d/%Y'):
                try:
                    data_op = datetime.strptime(date_str_clean, fmt).strftime('%Y-%m-%d')
                    break
                except ValueError: pass
            if not data_op: continue
            
            val_str = str(row.get(col_amount, '0')).replace('€', '').replace('$', '').replace('+', '').replace(' ', '').strip()
            if not val_str: val_str = '0'
            if ',' in val_str and '.' in val_str:
                if val_str.rfind(',') > val_str.rfind('.'): val_str = val_str.replace('.', '').replace(',', '.')
                else: val_str = val_str.replace(',', '')
            else:
                val_str = val_str.replace(',', '.')
            
            try: amount = float(val_str)
            except ValueError: continue
            
            category = row.get(col_category, '') if col_category else ''
            note = row.get(col_note, '') if col_note else ''
            record_type = row.get(col_type, '') if col_type else ''
            
            rt_lower = record_type.lower()
            cat_lower = category.lower()
            
            is_transfer = any(kw in rt_lower or kw in cat_lower for kw in ['transfer', 'trasferiment', 'trasferisci', 'preleva', 'giroconto'])
            
            if is_transfer:
                t_type = 'Transfer'
                if any(kw in rt_lower for kw in ['expense', 'spesa', 'uscita', 'preleva', 'prelievo', 'debit', 'outflow']):
                    if amount > 0: amount = -amount
                elif any(kw in rt_lower for kw in ['income', 'entrata', 'ricarica', 'deposito', 'versamento', 'credit', 'inflow']):
                    if amount < 0: amount = -amount
            else:
                if 'expense' in rt_lower or 'spesa' in rt_lower or 'uscita' in rt_lower:
                    t_type = 'Expense'
                    if amount > 0: amount = -amount
                elif 'income' in rt_lower or 'entrata' in rt_lower:
                    t_type = 'Income'
                    if amount < 0: amount = -amount
                else:
                    t_type = 'Expense' if amount < 0 else 'Income'
                    
            record_tuple = (account, category, 'EUR', round(amount, 2), data_op, note, t_type)
            if record_tuple in esistenti_set:
                gia_importati += 1
                parsed_rows += 1
                continue
                
            macro_cat = get_macro_category(category)
            records.append((wallet_id, account, category, 'EUR', amount, data_op, note, t_type, macro_cat))
            esistenti_set.add(record_tuple)
            parsed_rows += 1
        
        if records:
            conn.executemany('INSERT INTO wallet_transactions (wallet_id, account, category, currency, amount, date, note, type, macro_category) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)', records)
            execute_wallet_triggers(conn, session['user_id'], records)
            conn.commit()
            
        if parsed_rows < total_rows:
            msg = _("Imported %(count)s new transactions. (Ignored %(ignored)s already present). WARNING: %(errors)s rows were not read correctly.", count=len(records), ignored=gia_importati, errors=total_rows - parsed_rows)
        else:
            msg = _("Imported %(count)s new transactions successfully! (Ignored %(ignored)s already present).", count=len(records), ignored=gia_importati)
            
        return jsonify({"messaggio": msg}), 200
    except Exception as e:
        conn.rollback()
        return jsonify({"errore": f"Errore durante l'importazione: {str(e)}"}), 500
    finally: conn.close()

@app.route('/api/wallet/budgetbakers/status', methods=['GET'])
def budgetbakers_status():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    user_id = session['user_id']
    conn = get_db_connection()
    configured = budgetbakers_service.is_configured(user_id=user_id, conn=conn)
    token = budgetbakers_service.get_token(user_id=user_id, conn=conn)
    conn.close()

    masked_token = ""
    if token:
        masked_token = token[:6] + "..." + token[-4:] if len(token) > 10 else "***"

    return jsonify({
        "configured": configured,
        "masked_token": masked_token
    })


@app.route('/api/wallet/budgetbakers/config', methods=['GET', 'POST'])
def budgetbakers_config():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    user_id = session['user_id']
    conn = get_db_connection()

    if request.method == 'POST':
        data = request.json or {}
        token = str(data.get('token', '')).strip()
        conn.execute(
            "INSERT OR REPLACE INTO configurations (key, value) VALUES (?, ?)",
            (f"user_config:{user_id}:budgetbakers_token", token)
        )
        conn.commit()
        conn.close()
        return jsonify({"messaggio": _("BudgetBakers token saved successfully!")})
    else:
        row = conn.execute(
            "SELECT value FROM configurations WHERE key = ?",
            (f"user_config:{user_id}:budgetbakers_token",)
        ).fetchone()
        conn.close()
        return jsonify({"token": row['value'] if row else ""})


@app.route('/api/wallet/budgetbakers/sync', methods=['POST'])
def sync_budgetbakers_wallet():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    user_id = session['user_id']
    data = request.json or {}
    wallet_id = data.get('wallet_id')
    start_date = data.get('start_date')
    end_date = data.get('end_date')

    conn = get_db_connection()
    if wallet_id:
        w = conn.execute("SELECT id FROM wallets WHERE id = ? AND user_id = ?", (wallet_id, user_id)).fetchone()
        if not w:
            conn.close()
            return jsonify({"errore": _("Wallet not found or unauthorized")}), 404
    else:
        w = conn.execute("SELECT id FROM wallets WHERE user_id = ? ORDER BY id ASC LIMIT 1", (user_id,)).fetchone()
        if not w:
            conn.close()
            return jsonify({"errore": _("No wallet found for this user")}), 404
        wallet_id = w['id']

    try:
        res = budgetbakers_service.sync_wallet(conn, wallet_id=wallet_id, user_id=user_id, start_date=start_date, end_date=end_date)
        if not res.get("success"):
            conn.close()
            return jsonify({"errore": res.get("error", _("Sync failed"))}), 400

        imported = res.get("imported", 0)
        ignored = res.get("ignored", 0)
        total_fetched = res.get("total_fetched", 0)
        s_date = res.get("start_date")
        e_date = res.get("end_date")

        msg = _("Sync completed! %(imported)s new transactions imported, %(ignored)s already present (total fetched: %(total)s from %(start)s to %(end)s).",
                imported=imported, ignored=ignored, total=total_fetched, start=s_date, end=e_date)
        conn.close()
        return jsonify({"messaggio": msg, "imported": imported, "ignored": ignored, "total_fetched": total_fetched}), 200
    except Exception as e:
        conn.close()
        return jsonify({"errore": f"Errore durante la sincronizzazione: {str(e)}"}), 500

# --- 5.4. GESTIONE TRIGGER WALLET AUTOMATICI ---
@app.route('/api/wallet/triggers', methods=['GET', 'POST'])
def manage_wallet_triggers():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    user_id = session['user_id']
    conn = get_db_connection()

    if request.method == 'POST':
        data = request.json or {}
        name = (data.get('name') or '').strip()
        source_field = data.get('source_field', 'any')
        match_operator = data.get('match_operator', 'contains')
        match_value = (data.get('match_value') or '').strip()
        target_tab = data.get('target_tab', 'stipendi')
        target_config = data.get('target_config', {})
        enabled = 1 if data.get('enabled', True) else 0

        if not name or not match_value or not target_tab:
            conn.close()
            return jsonify({"errore": _("Name, match value and target tab are required")}), 400

        target_config_str = json.dumps(target_config) if isinstance(target_config, dict) else str(target_config)
        cur = conn.execute(
            """INSERT INTO wallet_triggers (user_id, name, source_field, match_operator, match_value, target_tab, target_config, enabled)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, name, source_field, match_operator, match_value, target_tab, target_config_str, enabled)
        )
        conn.commit()
        trigger_id = cur.lastrowid
        row = conn.execute("SELECT * FROM wallet_triggers WHERE id = ?", (trigger_id,)).fetchone()
        conn.close()
        res_dict = dict(row)
        try: res_dict['target_config'] = json.loads(res_dict['target_config'])
        except Exception: res_dict['target_config'] = {}
        return jsonify(res_dict), 201

    # GET: return list of triggers + metadata for dropdowns
    exist = conn.execute("SELECT count(*) FROM wallet_triggers WHERE user_id = ?", (user_id,)).fetchone()[0]
    if exist == 0:
        default_cfg = json.dumps({"person_name": "Assegno Unico"})
        conn.execute(
            """INSERT INTO wallet_triggers (user_id, name, source_field, match_operator, match_value, target_tab, target_config, enabled)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
            (user_id, "Accredito Assegno Unico", "any", "contains", "ASSEGNO UNICO", "stipendi", default_cfg)
        )
        conn.commit()

    rows = conn.execute("SELECT * FROM wallet_triggers WHERE user_id = ? ORDER BY id ASC", (user_id,)).fetchall()
    triggers_list = []
    for r in rows:
        d = dict(r)
        try: d['target_config'] = json.loads(d['target_config'])
        except Exception: d['target_config'] = {}
        triggers_list.append(d)

    # Collect metadata for target entities:
    salary_groups = [dict(sg) for sg in conn.execute("SELECT id, name FROM salary_groups WHERE user_id = ?", (user_id,)).fetchall()]
    salary_persons = [r[0] for r in conn.execute("SELECT DISTINCT person_name FROM salaries s JOIN salary_groups g ON s.salary_group_id = g.id WHERE g.user_id = ?", (user_id,)).fetchall()]
    loans = [dict(l) for l in conn.execute("SELECT id, name FROM loans WHERE user_id = ?", (user_id,)).fetchall()]
    bills_profiles = [dict(bp) for bp in conn.execute("SELECT id, name FROM bills_profiles WHERE user_id = ?", (user_id,)).fetchall()]
    vehicles = [dict(v) for v in conn.execute("SELECT v.id, v.brand || ' ' || v.model AS name FROM vehicles v JOIN garages g ON v.garage_id = g.id WHERE g.user_id = ? AND v.archived = 0", (user_id,)).fetchall()]
    pension_funds = [dict(pf) for pf in conn.execute("SELECT pf.id, pf.name FROM pension_funds pf JOIN pension_fund_groups pfg ON pf.pension_fund_group_id = pfg.id WHERE pfg.user_id = ?", (user_id,)).fetchall()]

    conn.close()
    return jsonify({
        "triggers": triggers_list,
        "meta": {
            "salary_groups": salary_groups,
            "salary_persons": salary_persons,
            "loans": loans,
            "bills_profiles": bills_profiles,
            "vehicles": vehicles,
            "pension_funds": pension_funds
        }
    })

@app.route('/api/wallet/triggers/<int:trigger_id>', methods=['PUT', 'DELETE'])
def detail_wallet_trigger(trigger_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    user_id = session['user_id']
    conn = get_db_connection()

    trg = conn.execute("SELECT * FROM wallet_triggers WHERE id = ? AND user_id = ?", (trigger_id, user_id)).fetchone()
    if not trg:
        conn.close()
        return jsonify({"errore": _("Trigger rule not found")}), 404

    if request.method == 'DELETE':
        conn.execute("DELETE FROM wallet_triggers WHERE id = ?", (trigger_id,))
        conn.commit()
        conn.close()
        return jsonify({"messaggio": _("Trigger rule deleted successfully")}), 200

    data = request.json or {}
    name = (data.get('name') or trg['name']).strip()
    source_field = data.get('source_field', trg['source_field'])
    match_operator = data.get('match_operator', trg['match_operator'])
    match_value = (data.get('match_value') or trg['match_value']).strip()
    target_tab = data.get('target_tab', trg['target_tab'])
    target_config = data.get('target_config')
    if target_config is None:
        target_config_str = trg['target_config']
    else:
        target_config_str = json.dumps(target_config) if isinstance(target_config, dict) else str(target_config)
    enabled = 1 if data.get('enabled', bool(trg['enabled'])) else 0

    conn.execute(
        """UPDATE wallet_triggers 
           SET name = ?, source_field = ?, match_operator = ?, match_value = ?, target_tab = ?, target_config = ?, enabled = ?
           WHERE id = ?""",
        (name, source_field, match_operator, match_value, target_tab, target_config_str, enabled, trigger_id)
    )
    conn.commit()
    row = conn.execute("SELECT * FROM wallet_triggers WHERE id = ?", (trigger_id,)).fetchone()
    conn.close()
    res_dict = dict(row)
    try: res_dict['target_config'] = json.loads(res_dict['target_config'])
    except Exception: res_dict['target_config'] = {}
    return jsonify(res_dict), 200

@app.route('/api/wallet/triggers/apply', methods=['POST'])
def apply_wallet_triggers():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    user_id = session['user_id']
    conn = get_db_connection()

    rows = conn.execute("""
        SELECT wt.account, wt.category, wt.currency, wt.amount, wt.date, wt.note, wt.type
        FROM wallet_transactions wt
        JOIN wallets w ON wt.wallet_id = w.id
        WHERE w.user_id = ?
    """, (user_id,)).fetchall()

    applied_count = execute_wallet_triggers(conn, user_id, rows)
    conn.commit()
    conn.close()

    return jsonify({
        "success": True,
        "applied": applied_count,
        "messaggio": _("Applied triggers: %(count)s transaction actions processed.", count=applied_count)
    }), 200

# --- 6. GESTIONE BOLLETTE ---
@app.route('/api/bills', methods=['GET', 'POST'])
def manage_bills():
    if 'user_id' not in session: 
        return jsonify({"errore": _("Not authenticated")}), 401
    
    conn = get_db_connection()
    
    if request.method == 'POST':
        data = request.json
        bills_id = data.get('bills_id')
        year = data.get('year')
        month = data.get('month')
        
        if not bills_id or not year or not month:
            conn.close()
            return jsonify({"errore": _("Missing required fields")}), 400
        
        # Verify ownership of bills profile
        p = conn.execute("SELECT id FROM bills_profiles WHERE id = ? AND user_id = ?", (bills_id, session['user_id'])).fetchone()
        if not p:
            conn.close()
            return jsonify({"errore": _("Bills group not found or unauthorized")}), 404
            
        water_price = float(data.get('water_price', 0) or 0)
        water_consumption = float(data.get('water_consumption', 0) or 0)
        electricity_price = float(data.get('electricity_price', 0) or 0)
        electricity_consumption = float(data.get('electricity_consumption', 0) or 0)
        gas_price = float(data.get('gas_price', 0) or 0)
        gas_consumption = float(data.get('gas_consumption', 0) or 0)
        waste_price = float(data.get('waste_price', 0) or 0)
        solar_production = float(data.get('solar_production', 0) or 0)
        grid_feed_in = float(data.get('grid_feed_in', 0) or 0)
        
        try:
            conn.execute('''
                INSERT INTO bills (
                    bills_id, year, month, 
                    water_price, water_consumption, 
                    electricity_price, electricity_consumption, 
                    gas_price, gas_consumption,
                    waste_price,
                    solar_production, grid_feed_in
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(bills_id, year, month) DO UPDATE SET
                    water_price=excluded.water_price,
                    water_consumption=excluded.water_consumption,
                    electricity_price=excluded.electricity_price,
                    electricity_consumption=excluded.electricity_consumption,
                    gas_price=excluded.gas_price,
                    gas_consumption=excluded.gas_consumption,
                    waste_price=excluded.waste_price,
                    solar_production=excluded.solar_production,
                    grid_feed_in=excluded.grid_feed_in
            ''', (
                bills_id, year, month,
                water_price, water_consumption,
                electricity_price, electricity_consumption,
                gas_price, gas_consumption,
                waste_price,
                solar_production, grid_feed_in
            ))
            
            # Update appliances if passed
            appliances = data.get('appliances')
            if isinstance(appliances, list):
                for item in appliances:
                    app_id = item.get('appliance_id')
                    cons = float(item.get('consumption', 0) or 0)
                    if app_id:
                        conn.execute('''
                            INSERT INTO bills_appliance_consumptions (bills_id, appliance_id, year, month, consumption)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT(bills_id, appliance_id, year, month) DO UPDATE SET
                                consumption=excluded.consumption
                        ''', (bills_id, int(app_id), year, month, cons))
            
            conn.commit()
            return jsonify({"messaggio": _("Bill saved successfully")}), 200
        except Exception as e:
            conn.rollback()
            return jsonify({"errore": str(e)}), 500
        finally:
            conn.close()
            
    # GET method
    bills_id = request.args.get('bills_id')
    if not bills_id:
        conn.close()
        return jsonify({"errore": _("Missing bills_id")}), 400
        
    p = conn.execute("SELECT id FROM bills_profiles WHERE id = ? AND user_id = ?", (bills_id, session['user_id'])).fetchone()
    if not p:
        conn.close()
        return jsonify({"errore": _("Bills group not found or unauthorized")}), 404
        
    rows = conn.execute('SELECT * FROM bills WHERE bills_id = ? ORDER BY year DESC, month DESC', (bills_id,)).fetchall()
    
    app_cons = conn.execute('''
        SELECT c.year, c.month, c.appliance_id, c.consumption, a.name, a.icon, a.category, a.sum_to_total
        FROM bills_appliance_consumptions c
        JOIN bills_appliances a ON c.appliance_id = a.id
        WHERE c.bills_id = ?
    ''', (bills_id,)).fetchall()
    
    cons_by_period = {}
    for ac in app_cons:
        k = f"{ac['year']}_{ac['month']}"
        if k not in cons_by_period:
            cons_by_period[k] = []
        cons_by_period[k].append({
            'appliance_id': ac['appliance_id'],
            'name': ac['name'],
            'icon': ac['icon'] or '🔌',
            'category': ac['category'] or 'other',
            'sum_to_total': 1 if ac['sum_to_total'] else 0,
            'consumption': ac['consumption'] or 0.0
        })
        
    result = []
    for r in rows:
        d = dict(r)
        d['solar_production'] = d.get('solar_production') or 0.0
        d['grid_feed_in'] = d.get('grid_feed_in') or 0.0
        k = f"{d['year']}_{d['month']}"
        d['appliances'] = cons_by_period.get(k, [])
        result.append(d)
        
    conn.close()
    return jsonify(result)


@app.route('/api/bills/<int:bill_id>', methods=['DELETE'])
def delete_bill(bill_id):
    if 'user_id' not in session: 
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    # Check if bill belongs to a bills profile owned by this user
    bill = conn.execute('''
        SELECT b.id, b.bills_id, b.year, b.month FROM bills b 
        JOIN bills_profiles p ON b.bills_id = p.id 
        WHERE b.id = ? AND p.user_id = ?
    ''', (bill_id, session['user_id'])).fetchone()
    
    if not bill:
        conn.close()
        return jsonify({"errore": _("Bill not found or unauthorized")}), 404
        
    try:
        conn.execute('DELETE FROM bills WHERE id = ?', (bill_id,))
        conn.execute('DELETE FROM bills_appliance_consumptions WHERE bills_id = ? AND year = ? AND month = ?', (bill['bills_id'], bill['year'], bill['month']))
        conn.commit()
        return jsonify({"messaggio": _("Bill deleted successfully")}), 200
    except Exception as e:
        conn.rollback()
        return jsonify({"errore": str(e)}), 500
    finally:
        conn.close()


@app.route('/api/bills/appliances', methods=['GET', 'POST'])
def manage_bills_appliances():
    if 'user_id' not in session: 
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    if request.method == 'POST':
        data = request.json or {}
        bills_id = data.get('bills_id')
        name = (data.get('name') or '').strip()
        category = data.get('category', 'other')
        icon = data.get('icon', '🔌')
        sum_to_total = 1 if data.get('sum_to_total') else 0
        
        if not bills_id or not name:
            conn.close()
            return jsonify({"errore": _("Name and bills group are required")}), 400
            
        p = conn.execute("SELECT id FROM bills_profiles WHERE id = ? AND user_id = ?", (bills_id, session['user_id'])).fetchone()
        if not p:
            conn.close()
            return jsonify({"errore": _("Bills group not found or unauthorized")}), 404
            
        try:
            cursor = conn.execute(
                "INSERT INTO bills_appliances (bills_id, name, category, icon, sum_to_total) VALUES (?, ?, ?, ?, ?)",
                (bills_id, name, category, icon, sum_to_total)
            )
            appliance_id = cursor.lastrowid
            conn.commit()
            return jsonify({
                "messaggio": _("Appliance added successfully"),
                "appliance": {
                    "id": appliance_id,
                    "bills_id": bills_id,
                    "name": name,
                    "category": category,
                    "icon": icon,
                    "sum_to_total": sum_to_total
                }
            }), 201
        except Exception as e:
            conn.rollback()
            return jsonify({"errore": str(e)}), 500
        finally:
            conn.close()
            
    # GET method
    bills_id = request.args.get('bills_id')
    if not bills_id:
        conn.close()
        return jsonify({"errore": _("Missing bills_id")}), 400
        
    p = conn.execute("SELECT id FROM bills_profiles WHERE id = ? AND user_id = ?", (bills_id, session['user_id'])).fetchone()
    if not p:
        conn.close()
        return jsonify({"errore": _("Bills group not found or unauthorized")}), 404
        
    rows = conn.execute("SELECT * FROM bills_appliances WHERE bills_id = ? ORDER BY id ASC", (bills_id,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route('/api/bills/appliances/<int:appliance_id>', methods=['PUT', 'DELETE'])
def manage_single_bills_appliance(appliance_id):
    if 'user_id' not in session: 
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    appliance = conn.execute('''
        SELECT a.id, a.bills_id FROM bills_appliances a 
        JOIN bills_profiles p ON a.bills_id = p.id 
        WHERE a.id = ? AND p.user_id = ?
    ''', (appliance_id, session['user_id'])).fetchone()
    
    if not appliance:
        conn.close()
        return jsonify({"errore": _("Appliance not found or unauthorized")}), 404
        
    if request.method == 'PUT':
        data = request.json or {}
        name = (data.get('name') or '').strip()
        category = data.get('category', 'other')
        icon = data.get('icon', '🔌')
        sum_to_total = 1 if data.get('sum_to_total') else 0
        
        if not name:
            conn.close()
            return jsonify({"errore": _("Name cannot be empty")}), 400
            
        try:
            conn.execute(
                "UPDATE bills_appliances SET name = ?, category = ?, icon = ?, sum_to_total = ? WHERE id = ?",
                (name, category, icon, sum_to_total, appliance_id)
            )
            conn.commit()
            return jsonify({"messaggio": _("Appliance updated successfully")}), 200
        except Exception as e:
            conn.rollback()
            return jsonify({"errore": str(e)}), 500
        finally:
            conn.close()
            
    # DELETE method
    try:
        conn.execute("DELETE FROM bills_appliance_consumptions WHERE appliance_id = ?", (appliance_id,))
        conn.execute("DELETE FROM bills_appliances WHERE id = ?", (appliance_id,))
        conn.commit()
        return jsonify({"messaggio": _("Appliance deleted successfully")}), 200
    except Exception as e:
        conn.rollback()
        return jsonify({"errore": str(e)}), 500
    finally:
        conn.close()


@app.route('/api/bills/appliance_consumptions', methods=['GET', 'POST'])
def manage_bills_appliance_consumptions():
    if 'user_id' not in session: 
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    if request.method == 'POST':
        data = request.json or {}
        bills_id = data.get('bills_id')
        year = data.get('year')
        month = data.get('month')
        consumptions = data.get('consumptions', [])
        
        if not bills_id or not year or not month:
            conn.close()
            return jsonify({"errore": _("Missing required fields")}), 400
            
        p = conn.execute("SELECT id FROM bills_profiles WHERE id = ? AND user_id = ?", (bills_id, session['user_id'])).fetchone()
        if not p:
            conn.close()
            return jsonify({"errore": _("Bills group not found or unauthorized")}), 404
            
        try:
            for item in consumptions:
                app_id = item.get('appliance_id')
                val = float(item.get('consumption', 0) or 0)
                if app_id:
                    conn.execute('''
                        INSERT INTO bills_appliance_consumptions (bills_id, appliance_id, year, month, consumption)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(bills_id, appliance_id, year, month) DO UPDATE SET
                            consumption=excluded.consumption
                    ''', (bills_id, int(app_id), int(year), int(month), val))
            conn.commit()
            return jsonify({"messaggio": _("Appliance consumptions saved successfully")}), 200
        except Exception as e:
            conn.rollback()
            return jsonify({"errore": str(e)}), 500
        finally:
            conn.close()
            
    # GET method
    bills_id = request.args.get('bills_id')
    year = request.args.get('year')
    month = request.args.get('month')
    
    if not bills_id:
        conn.close()
        return jsonify({"errore": _("Missing bills_id")}), 400
        
    p = conn.execute("SELECT id FROM bills_profiles WHERE id = ? AND user_id = ?", (bills_id, session['user_id'])).fetchone()
    if not p:
        conn.close()
        return jsonify({"errore": _("Bills group not found or unauthorized")}), 404
        
    query = '''
        SELECT c.*, a.name, a.icon, a.category 
        FROM bills_appliance_consumptions c
        JOIN bills_appliances a ON c.appliance_id = a.id
        WHERE c.bills_id = ?
    '''
    params = [bills_id]
    if year:
        query += " AND c.year = ?"
        params.append(int(year))
    if month:
        query += " AND c.month = ?"
        params.append(int(month))
        
    query += " ORDER BY c.year DESC, c.month DESC, a.id ASC"
    rows = conn.execute(query, tuple(params)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route('/api/bills/config', methods=['GET', 'POST'])
def manage_bills_config():
    if 'user_id' not in session: 
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    
    if request.method == 'POST':
        data = request.json or {}
        bills_id = data.get('bills_id')
        water_unit = data.get('water_unit', 'm³')
        electricity_unit = data.get('electricity_unit', 'kWh')
        gas_unit = data.get('gas_unit', 'Smc')
        show_electricity = 1 if data.get('show_electricity', True) in [True, 1, '1', 'true'] else 0
        show_gas = 1 if data.get('show_gas', True) in [True, 1, '1', 'true'] else 0
        show_water = 1 if data.get('show_water', True) in [True, 1, '1', 'true'] else 0
        show_waste = 1 if data.get('show_waste', True) in [True, 1, '1', 'true'] else 0
        show_conto_energia = 1 if data.get('show_conto_energia', True) in [True, 1, '1', 'true'] else 0
        show_scambio_posto = 1 if data.get('show_scambio_posto', True) in [True, 1, '1', 'true'] else 0
        show_rid = 1 if data.get('show_rid', True) in [True, 1, '1', 'true'] else 0
        
        if not bills_id:
            conn.close()
            return jsonify({"errore": _("Missing bills_id")}), 400
            
        p = conn.execute("SELECT id FROM bills_profiles WHERE id = ? AND user_id = ?", (bills_id, session['user_id'])).fetchone()
        if not p:
            conn.close()
            return jsonify({"errore": _("Bills group not found or unauthorized")}), 404

        if 'rid_params' in data:
            # Salvataggio dal simulatore: non tocca unità e visibilità
            conn.execute('''
                INSERT INTO bills_config (bills_id, rid_params) VALUES (?, ?)
                ON CONFLICT(bills_id) DO UPDATE SET rid_params = excluded.rid_params
            ''', (bills_id, json.dumps(data['rid_params'])))
            conn.commit()
            conn.close()
            return jsonify({"messaggio": _("Config saved successfully")}), 200

        try:
            conn.execute('''
                INSERT INTO bills_config (bills_id, water_unit, electricity_unit, gas_unit,
                                         show_electricity, show_gas, show_water, show_waste,
                                         show_conto_energia, show_scambio_posto, show_rid)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(bills_id) DO UPDATE SET
                    water_unit=excluded.water_unit,
                    electricity_unit=excluded.electricity_unit,
                    gas_unit=excluded.gas_unit,
                    show_electricity=excluded.show_electricity,
                    show_gas=excluded.show_gas,
                    show_water=excluded.show_water,
                    show_waste=excluded.show_waste,
                    show_conto_energia=excluded.show_conto_energia,
                    show_scambio_posto=excluded.show_scambio_posto,
                    show_rid=excluded.show_rid
            ''', (bills_id, water_unit, electricity_unit, gas_unit,
                  show_electricity, show_gas, show_water, show_waste,
                  show_conto_energia, show_scambio_posto, show_rid))
            conn.commit()
            return jsonify({"messaggio": _("Config saved successfully")}), 200
        except Exception as e:
            conn.rollback()
            return jsonify({"errore": str(e)}), 500
        finally:
            conn.close()
            
    # GET method
    bills_id = request.args.get('bills_id')
    if not bills_id:
        conn.close()
        return jsonify({"errore": _("Missing bills_id")}), 400
        
    p = conn.execute("SELECT id FROM bills_profiles WHERE id = ? AND user_id = ?", (bills_id, session['user_id'])).fetchone()
    if not p:
        conn.close()
        return jsonify({"errore": _("Bills group not found or unauthorized")}), 404
        
    row = conn.execute('SELECT * FROM bills_config WHERE bills_id = ?', (bills_id,)).fetchone()
    conn.close()
    
    if row:
        cfg = dict(row)
        if cfg.get('show_electricity') is None: cfg['show_electricity'] = 1
        if cfg.get('show_gas') is None: cfg['show_gas'] = 1
        if cfg.get('show_water') is None: cfg['show_water'] = 1
        if cfg.get('show_waste') is None: cfg['show_waste'] = 1
        if cfg.get('show_conto_energia') is None: cfg['show_conto_energia'] = 1
        if cfg.get('show_scambio_posto') is None: cfg['show_scambio_posto'] = 1
        if cfg.get('show_rid') is None: cfg['show_rid'] = 1
        return jsonify(cfg)
    else:
        # Default configuration
        return jsonify({
            "bills_id": int(bills_id),
            "water_unit": "m³",
            "electricity_unit": "kWh",
            "gas_unit": "Smc",
            "show_electricity": 1,
            "show_gas": 1,
            "show_water": 1,
            "show_waste": 1,
            "show_conto_energia": 1,
            "show_scambio_posto": 1,
            "show_rid": 1
        })


@app.route('/api/bills/solar_incentives', methods=['GET', 'POST'])
def manage_bills_solar_incentives():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    
    conn = get_db_connection()
    if request.method == 'POST':
        data = request.json or {}
        bills_id = data.get('bills_id')
        inc_type = data.get('type')  # 'conto_energia', 'scambio_posto', or 'rid'
        description = (data.get('description') or '').strip()
        amount = data.get('amount')
        payment_date = (data.get('payment_date') or '').strip()
        notes = (data.get('notes') or '').strip()
        
        if not bills_id or not inc_type or not description or amount is None or not payment_date:
            conn.close()
            return jsonify({"errore": _("Missing required fields")}), 400
            
        try:
            amount = float(amount)
        except (ValueError, TypeError):
            conn.close()
            return jsonify({"errore": _("Invalid amount")}), 400
            
        p = conn.execute("SELECT id FROM bills_profiles WHERE id = ? AND user_id = ?", (bills_id, session['user_id'])).fetchone()
        if not p:
            conn.close()
            return jsonify({"errore": _("Bills group not found or unauthorized")}), 404
            
        try:
            cursor = conn.execute('''
                INSERT INTO bills_solar_incentives (bills_id, type, description, amount, payment_date, notes)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (bills_id, inc_type, description, amount, payment_date, notes))
            conn.commit()
            new_id = cursor.lastrowid
            conn.close()
            return jsonify({"messaggio": _("Payment saved successfully"), "id": new_id}), 201
        except Exception as e:
            conn.rollback()
            conn.close()
            return jsonify({"errore": str(e)}), 500
            
    # GET method
    bills_id = request.args.get('bills_id')
    if not bills_id:
        conn.close()
        return jsonify({"errore": _("Missing bills_id")}), 400
        
    p = conn.execute("SELECT id FROM bills_profiles WHERE id = ? AND user_id = ?", (bills_id, session['user_id'])).fetchone()
    if not p:
        conn.close()
        return jsonify({"errore": _("Bills group not found or unauthorized")}), 404
        
    rows = conn.execute('''
        SELECT * FROM bills_solar_incentives 
        WHERE bills_id = ? 
        ORDER BY payment_date DESC, id DESC
    ''', (bills_id,)).fetchall()
    
    total_conto_energia = 0.0
    count_conto_energia = 0
    total_scambio_posto = 0.0
    count_scambio_posto = 0
    total_rid = 0.0
    count_rid = 0
    
    items = []
    for r in rows:
        d = dict(r)
        amt = float(d.get('amount') or 0.0)
        t = d.get('type')
        if t == 'conto_energia':
            total_conto_energia += amt
            count_conto_energia += 1
        elif t == 'scambio_posto':
            total_scambio_posto += amt
            count_scambio_posto += 1
        elif t == 'rid':
            total_rid += amt
            count_rid += 1
        items.append(d)
        
    conn.close()
    return jsonify({
        "items": items,
        "summary": {
            "total_conto_energia": total_conto_energia,
            "count_conto_energia": count_conto_energia,
            "total_scambio_posto": total_scambio_posto,
            "count_scambio_posto": count_scambio_posto,
            "total_rid": total_rid,
            "count_rid": count_rid,
            "total_overall": total_conto_energia + total_scambio_posto + total_rid,
            "count_overall": len(items)
        }
    })


@app.route('/api/bills/solar_incentives/<int:incentive_id>', methods=['PUT', 'DELETE'])
def manage_single_bills_solar_incentive(incentive_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    row = conn.execute('''
        SELECT i.id, i.bills_id 
        FROM bills_solar_incentives i
        JOIN bills_profiles p ON i.bills_id = p.id
        WHERE i.id = ? AND p.user_id = ?
    ''', (incentive_id, session['user_id'])).fetchone()
    
    if not row:
        conn.close()
        return jsonify({"errore": _("Record not found or unauthorized")}), 404
        
    if request.method == 'DELETE':
        try:
            conn.execute('DELETE FROM bills_solar_incentives WHERE id = ?', (incentive_id,))
            conn.commit()
            conn.close()
            return jsonify({"messaggio": _("Payment deleted successfully")}), 200
        except Exception as e:
            conn.rollback()
            conn.close()
            return jsonify({"errore": str(e)}), 500
            
    if request.method == 'PUT':
        data = request.json or {}
        inc_type = data.get('type')
        description = (data.get('description') or '').strip()
        amount = data.get('amount')
        payment_date = (data.get('payment_date') or '').strip()
        notes = (data.get('notes') or '').strip()
        
        if not inc_type or not description or amount is None or not payment_date:
            conn.close()
            return jsonify({"errore": _("Missing required fields")}), 400
            
        try:
            amount = float(amount)
        except (ValueError, TypeError):
            conn.close()
            return jsonify({"errore": _("Invalid amount")}), 400
            
        try:
            conn.execute('''
                UPDATE bills_solar_incentives 
                SET type = ?, description = ?, amount = ?, payment_date = ?, notes = ?
                WHERE id = ?
            ''', (inc_type, description, amount, payment_date, notes, incentive_id))
            conn.commit()
            conn.close()
            return jsonify({"messaggio": _("Payment updated successfully")}), 200
        except Exception as e:
            conn.rollback()
            conn.close()
            return jsonify({"errore": str(e)}), 500


@app.route('/api/bills/export_csv', methods=['GET'])
def export_bills_csv():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    bills_id = request.args.get('bills_id')
    conn = get_db_connection()
    
    p_row = conn.execute('SELECT name FROM bills_profiles WHERE id = ? AND user_id = ?', (bills_id, session['user_id'])).fetchone()
    if not p_row:
        conn.close()
        return jsonify({"errore": _("Bills group not found or unauthorized")}), 404
        
    nome_portafoglio = p_row['name']
    
    bills = conn.execute('SELECT * FROM bills WHERE bills_id = ? ORDER BY year ASC, month ASC', (bills_id,)).fetchall()
    appliances = conn.execute('SELECT * FROM bills_appliances WHERE bills_id = ? ORDER BY id ASC', (bills_id,)).fetchall()
    
    # Pre-fetch appliance consumptions
    app_cons = conn.execute('SELECT year, month, appliance_id, consumption FROM bills_appliance_consumptions WHERE bills_id = ?', (bills_id,)).fetchall()
    cons_map = {}
    for ac in app_cons:
        cons_map[(ac['year'], ac['month'], ac['appliance_id'])] = ac['consumption']
        
    conn.close()

    si = StringIO()
    cw = csv.writer(si)
    
    base_headers = [
        'year', 'month', 
        'water_price', 'water_consumption', 
        'electricity_price', 'electricity_consumption', 
        'gas_price', 'gas_consumption', 
        'waste_price', 
        'solar_production', 'grid_feed_in'
    ]
    app_headers = [f"appliance:{app['name']}" for app in appliances]
    cw.writerow(base_headers + app_headers)
    
    for b in bills:
        row = [
            b['year'], b['month'], 
            b['water_price'], b['water_consumption'], 
            b['electricity_price'], b['electricity_consumption'], 
            b['gas_price'], b['gas_consumption'],
            b['waste_price'] if 'waste_price' in b.keys() and b['waste_price'] is not None else 0.0,
            b['solar_production'] if 'solar_production' in b.keys() and b['solar_production'] is not None else 0.0,
            b['grid_feed_in'] if 'grid_feed_in' in b.keys() and b['grid_feed_in'] is not None else 0.0
        ]
        for app in appliances:
            val = cons_map.get((b['year'], b['month'], app['id']), 0.0)
            row.append(val if val is not None else 0.0)
        cw.writerow(row)

    data_str = datetime.today().strftime('%Y%m%d')
    username = session.get('username', 'utente')
    nome_safe = "".join(c if c.isalnum() else "_" for c in nome_portafoglio)
    filename = f"{data_str}_{username}_{nome_safe}_bollette.csv"

    output = make_response(si.getvalue())
    output.headers["Content-Disposition"] = f"attachment; filename={filename}"
    output.headers["Content-type"] = "text/csv"
    return output

@app.route('/api/bills/import_csv', methods=['POST'])
def import_bills_csv():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    bills_id = request.args.get('bills_id')
    if 'file' not in request.files: return jsonify({"errore": _("No file uploaded")}), 400
    file = request.files['file']
    if file.filename == '': return jsonify({"errore": _("No file selected")}), 400
    
    conn = get_db_connection()
    p_row = conn.execute('SELECT name FROM bills_profiles WHERE id = ? AND user_id = ?', (bills_id, session['user_id'])).fetchone()
    if not p_row:
        conn.close()
        return jsonify({"errore": _("Bills group not found or unauthorized")}), 404
        
    if file and file.filename.endswith('.csv'):
        raw_content = file.stream.read()
        try: content = raw_content.decode("utf-8-sig")
        except UnicodeDecodeError: content = raw_content.decode("latin1")
        
        lines = [line for line in content.splitlines() if line.strip()]
        if not lines:
            conn.close()
            return jsonify({"errore": _("The uploaded file is empty.")}), 400
            
        header_line = lines[0]
        delimiter = ';' if header_line.count(';') >= header_line.count(',') else ','
        
        try:
            stream = StringIO('\n'.join(lines), newline=None)
            csv_reader = csv.DictReader(stream, delimiter=delimiter)
            
            # Preload existing appliances for this profile
            existing_apps = conn.execute('SELECT id, name FROM bills_appliances WHERE bills_id = ?', (bills_id,)).fetchall()
            app_name_to_id = {a['name'].strip().lower(): a['id'] for a in existing_apps}

            inserted_count = 0
            for row in csv_reader:
                if not any(row.values()): continue
                
                try:
                    year = int(row.get('year'))
                    month = int(row.get('month'))
                except (ValueError, TypeError):
                    continue  # Anno e mese sono obbligatori e devono essere interi
                    
                water_price = float(row.get('water_price', 0) or 0)
                water_consumption = float(row.get('water_consumption', 0) or 0)
                electricity_price = float(row.get('electricity_price', 0) or 0)
                electricity_consumption = float(row.get('electricity_consumption', 0) or 0)
                gas_price = float(row.get('gas_price', 0) or 0)
                gas_consumption = float(row.get('gas_consumption', 0) or 0)
                waste_price = float(row.get('waste_price', 0) or 0)
                solar_production = float(row.get('solar_production', 0) or 0)
                grid_feed_in = float(row.get('grid_feed_in', 0) or 0)
                
                conn.execute('''
                    INSERT INTO bills (
                        bills_id, year, month, 
                        water_price, water_consumption, 
                        electricity_price, electricity_consumption, 
                        gas_price, gas_consumption,
                        waste_price,
                        solar_production, grid_feed_in
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(bills_id, year, month) DO UPDATE SET
                        water_price=excluded.water_price,
                        water_consumption=excluded.water_consumption,
                        electricity_price=excluded.electricity_price,
                        electricity_consumption=excluded.electricity_consumption,
                        gas_price=excluded.gas_price,
                        gas_consumption=excluded.gas_consumption,
                        waste_price=excluded.waste_price,
                        solar_production=excluded.solar_production,
                        grid_feed_in=excluded.grid_feed_in
                ''', (
                    bills_id, year, month,
                    water_price, water_consumption,
                    electricity_price, electricity_consumption,
                    gas_price, gas_consumption,
                    waste_price,
                    solar_production, grid_feed_in
                ))
                
                # Check for any appliance columns: e.g. appliance:Pompa di calore, elettrodomestico:Lavatrice, etc.
                for col_name, col_val in row.items():
                    if not col_name: continue
                    clean_col = col_name.strip()
                    app_name = None
                    if clean_col.lower().startswith('appliance:'):
                        app_name = clean_col[10:].strip()
                    elif clean_col.lower().startswith('elettrodomestico:'):
                        app_name = clean_col[17:].strip()
                    elif clean_col.lower().startswith('appliance_'):
                        app_name = clean_col[10:].strip()
                    elif clean_col.lower().startswith('app_'):
                        app_name = clean_col[4:].strip()
                        
                    if app_name and col_val is not None and str(col_val).strip() != '':
                        try:
                            val_cons = float(col_val or 0)
                        except (ValueError, TypeError):
                            val_cons = 0.0
                            
                        app_key = app_name.lower()
                        if app_key not in app_name_to_id:
                            # Create new appliance
                            cur_ins = conn.execute('''
                                INSERT INTO bills_appliances (bills_id, name, category, icon, sum_to_total)
                                VALUES (?, ?, 'other', '🔌', 0)
                            ''', (bills_id, app_name))
                            new_app_id = cur_ins.lastrowid
                            app_name_to_id[app_key] = new_app_id
                            
                        app_id = app_name_to_id[app_key]
                        conn.execute('''
                            INSERT INTO bills_appliance_consumptions (bills_id, appliance_id, year, month, consumption)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT(bills_id, appliance_id, year, month) DO UPDATE SET
                                consumption=excluded.consumption
                        ''', (bills_id, app_id, year, month, val_cons))

                inserted_count += 1
                
            conn.commit()
            return jsonify({"messaggio": _("Imported %(count)s bills successfully!", count=inserted_count)}), 200
        except Exception as e:
            conn.rollback()
            return jsonify({"errore": f"Errore durante l'importazione: {str(e)}"}), 500
        finally:
            conn.close()
    else:
        conn.close()
        return jsonify({"errore": _("Invalid file type")}), 400

# =============================================================
# --- HOME ASSISTANT WEBHOOK (BOLLETTE / ENERGIA) ---
# =============================================================

@app.route('/api/webhooks/bills/energy', methods=['POST'])
@app.route('/api/webhooks/bills/energy/<path:token>', methods=['POST'])
def webhook_bills_energy(token=None):
    """
    Riceve i consumi energetici (luce da rete, produzione solare, immissione, elettrodomestici)
    inviati da un'automazione di Home Assistant (es. rilevati da Shelly) e li memorizza nella
    sezione Bollette di CoTrack.
    """
    expected_token = app.config.get('HASS_WEBHOOK_TOKEN') or os.environ.get('HASS_WEBHOOK_TOKEN')
    if not expected_token or not expected_token.strip():
        return jsonify({
            "success": False,
            "error": "HASS_WEBHOOK_TOKEN non configurato sul server nel file .env."
        }), 503

    # Verifica token di autenticazione da path, query param o header
    provided_token = token or request.args.get('token') or request.headers.get('X-Webhook-Token')
    if not provided_token:
        auth_header = request.headers.get('Authorization', '')
        if auth_header.startswith('Bearer '):
            provided_token = auth_header[7:].strip()

    if not provided_token or not hmac.compare_digest(str(provided_token).strip(), str(expected_token).strip()):
        return jsonify({
            "success": False,
            "error": "Token di autenticazione non valido o assente."
        }), 401

    payload = request.get_json(silent=True)
    if payload is None:
        payload = request.form.to_dict()
    if not payload or not isinstance(payload, dict):
        return jsonify({
            "success": False,
            "error": "Payload JSON vuoto o formato non valido."
        }), 400

    # Risoluzione periodo (anno e mese)
    # Se omessi, di default attribuisce i dati al mese corrente (eseguito a fine mese)
    now = datetime.now()
    target_year = None
    target_month = None

    if 'year' in payload and payload['year']:
        try:
            target_year = int(payload['year'])
        except (ValueError, TypeError):
            pass

    if 'month' in payload and payload['month']:
        try:
            target_month = int(payload['month'])
        except (ValueError, TypeError):
            pass

    target_year = target_year or now.year
    target_month = target_month or now.month

    if not (1 <= target_month <= 12):
        return jsonify({
            "success": False,
            "error": f"Mese specificato non valido: {target_month} (deve essere compreso tra 1 e 12)."
        }), 400

    conn = get_db_connection()
    try:
        # Risoluzione profilo bollette
        bills_id_req = payload.get('bills_id')
        if bills_id_req:
            p_row = conn.execute('SELECT id, user_id, name FROM bills_profiles WHERE id = ?', (bills_id_req,)).fetchone()
        else:
            p_row = conn.execute('SELECT id, user_id, name FROM bills_profiles ORDER BY id ASC LIMIT 1').fetchone()

        if not p_row:
            return jsonify({
                "success": False,
                "error": "Nessun profilo bollette trovato nel database."
            }), 404

        actual_bills_id = p_row['id']
        profile_name = p_row['name']

        # Estrazione valori energetici generali (supporta alias comuni)
        def extract_float(keys):
            for k in keys:
                if k in payload and payload[k] is not None and str(payload[k]).strip() != '':
                    try:
                        return float(payload[k])
                    except (ValueError, TypeError):
                        pass
            return None

        elec_cons = extract_float(['electricity_consumption', 'electricity', 'consumo_elettrico', 'consumo_luce', 'grid_consumption'])
        solar_prod = extract_float(['solar_production', 'solar', 'produzione_solare', 'fotovoltaico'])
        grid_feed = extract_float(['grid_feed_in', 'feed_in', 'immissione_rete', 'immissione'])
        water_cons = extract_float(['water_consumption', 'water', 'consumo_acqua', 'acqua'])

        # Controllo esistenza bolletta per (bills_id, year, month)
        existing_bill = conn.execute('''
            SELECT * FROM bills WHERE bills_id = ? AND year = ? AND month = ?
        ''', (actual_bills_id, target_year, target_month)).fetchone()

        if not existing_bill:
            conn.execute('''
                INSERT INTO bills (
                    bills_id, year, month,
                    electricity_consumption, solar_production, grid_feed_in,
                    water_consumption, gas_consumption,
                    electricity_price, water_price, gas_price, waste_price
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 0, 0)
            ''', (
                actual_bills_id, target_year, target_month,
                elec_cons or 0.0, solar_prod or 0.0, grid_feed or 0.0,
                water_cons or 0.0
            ))
        else:
            updates = []
            params = []
            if elec_cons is not None:
                updates.append("electricity_consumption = ?")
                params.append(elec_cons)
            if solar_prod is not None:
                updates.append("solar_production = ?")
                params.append(solar_prod)
            if grid_feed is not None:
                updates.append("grid_feed_in = ?")
                params.append(grid_feed)
            if water_cons is not None:
                updates.append("water_consumption = ?")
                params.append(water_cons)

            if updates:
                params.extend([actual_bills_id, target_year, target_month])
                conn.execute(f'''
                    UPDATE bills SET {", ".join(updates)}
                    WHERE bills_id = ? AND year = ? AND month = ?
                ''', params)

        # Gestione consumi singoli elettrodomestici
        appliances_data = payload.get('appliances') or payload.get('elettrodomestici') or {}
        appliances_updated = []

        if isinstance(appliances_data, dict):
            items_to_process = list(appliances_data.items())
        elif isinstance(appliances_data, list):
            items_to_process = []
            for item in appliances_data:
                if isinstance(item, dict) and 'name' in item:
                    val = item.get('consumption') or item.get('kwh') or item.get('value') or 0.0
                    items_to_process.append((item['name'], val))
        else:
            items_to_process = []

        if items_to_process:
            existing_apps = conn.execute('SELECT id, name FROM bills_appliances WHERE bills_id = ?', (actual_bills_id,)).fetchall()
            app_name_to_id = {a['name'].strip().lower(): (a['id'], a['name']) for a in existing_apps}

            alias_map = {
                'boiler': 'acqua calda',
                'scaldabagno': 'acqua calda',
                'riscaldamento': 'pompa di calore',
                'pompa calore': 'pompa di calore'
            }

            for raw_name, raw_val in items_to_process:
                if not raw_name or str(raw_name).strip() == '':
                    continue
                try:
                    val_kwh = float(raw_val or 0.0)
                except (ValueError, TypeError):
                    val_kwh = 0.0

                name_clean = str(raw_name).strip()
                key = name_clean.lower()
                target_key = alias_map.get(key, key)

                created_new = False
                if target_key in app_name_to_id:
                    app_id, canonical_name = app_name_to_id[target_key]
                elif key in app_name_to_id:
                    app_id, canonical_name = app_name_to_id[key]
                else:
                    # Creazione automatica nuovo elettrodomestico
                    cur_app = conn.execute('''
                        INSERT INTO bills_appliances (bills_id, name, category, icon, sum_to_total)
                        VALUES (?, ?, 'other', '🔌', 0)
                    ''', (actual_bills_id, name_clean))
                    app_id = cur_app.lastrowid
                    canonical_name = name_clean
                    app_name_to_id[key] = (app_id, canonical_name)
                    created_new = True

                conn.execute('''
                    INSERT INTO bills_appliance_consumptions (bills_id, appliance_id, year, month, consumption)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(bills_id, appliance_id, year, month) DO UPDATE SET
                        consumption = excluded.consumption
                ''', (actual_bills_id, app_id, target_year, target_month, val_kwh))

                appliances_updated.append({
                    "appliance_id": app_id,
                    "name": canonical_name,
                    "consumption_kwh": val_kwh,
                    "auto_created": created_new
                })

        conn.commit()

        return jsonify({
            "success": True,
            "message": f"Dati energetici salvati con successo per {target_month:02d}/{target_year}",
            "profile": {
                "id": actual_bills_id,
                "name": profile_name
            },
            "period": {
                "year": target_year,
                "month": target_month
            },
            "energy_totals": {
                "electricity_consumption": elec_cons,
                "solar_production": solar_prod,
                "grid_feed_in": grid_feed,
                "water_consumption": water_cons
            },
            "appliances_updated": appliances_updated
        }), 200

    except Exception as e:
        conn.rollback()
        return jsonify({
            "success": False,
            "error": f"Errore durante l'elaborazione del webhook: {str(e)}"
        }), 500
    finally:
        conn.close()

# ==========================================
# --- VEHICLE MANAGEMENT (FLASK) ---
# ==========================================

import csv
import random
import string

def parse_and_insert_csv(conn, vehicle_id, csv_content):
    import json as _json
    lines = csv_content.splitlines()
    current_section = None
    import_count = {"refuel": 0, "expense": 0, "service": 0, "duplicates": 0}
    max_odometer = 0.0

    def insert_activity(act_type, **fields):
        """Inserisce l'attivita', salvo che ne esista una con tutti i campi uguali (vuoto, zero e NULL si equivalgono)."""
        fields = {'vehicleId': vehicle_id, 'type': act_type, **fields}
        same = ' AND '.join(f"COALESCE(NULLIF({col}, 0), '') = COALESCE(NULLIF(?, 0), '')" for col in fields)
        if conn.execute(f"SELECT 1 FROM vehicle_activities WHERE {same}", list(fields.values())).fetchone():
            import_count["duplicates"] += 1
            return
        rand_suffix = ''.join(random.choices(string.ascii_lowercase + string.digits, k=9))
        act_id = f"act-{act_type}-{int(datetime.now().timestamp())}-{rand_suffix}"
        conn.execute(f"INSERT INTO vehicle_activities (id, {', '.join(fields)}) VALUES (?{', ?' * len(fields)})",
                     [act_id, *fields.values()])
        import_count[act_type] += 1

    # Collect raw rows per section before inserting
    raw_refuels = []
    raw_expenses = []
    raw_services = []  # list of dicts, will be grouped

    for line in lines:
        line_str = line.strip()
        if not line_str:
            continue
        if line_str.startswith('##Refuelling'):
            current_section = 'refuel'
            continue
        elif line_str.startswith('##Expense'):
            current_section = 'expense'
            continue
        elif line_str.startswith('##Service'):
            current_section = 'service'
            continue

        try:
            row = next(csv.reader([line_str]))
        except Exception:
            continue

        # Il chilometraggio puo' mancare, purche' ci sia la data
        if not row or (row[0] == '' and not any(row[1:2])):
            continue
        if 'Contachilometri' in row[0]:
            continue

        odometer_val = None if row[0] == '' else 0.0
        try:
            odometer_val = float(row[0])
        except ValueError:
            pass

        if (odometer_val or 0.0) > max_odometer:
            max_odometer = odometer_val

        date_val = row[1] if len(row) > 1 and row[1] else datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        if current_section == 'refuel':
            raw_refuels.append((row, odometer_val, date_val))
        elif current_section == 'expense':
            raw_expenses.append((row, odometer_val, date_val))
        elif current_section == 'service':
            cost_val = float(row[2]) if len(row) > 2 and row[2] else 0.0
            description = row[3] if len(row) > 3 and row[3] else 'Altro'
            provider = row[4] if len(row) > 4 else ''
            driver = row[5] if len(row) > 5 else ''
            payment_method = row[6] if len(row) > 6 else ''
            notes = row[7] if len(row) > 7 else ''
            raw_services.append({
                'odometer': odometer_val,
                'date': date_val,
                'cost': cost_val,
                'description': description,
                'provider': provider,
                'driver': driver,
                'payment_method': payment_method,
                'notes': notes,
            })

    # --- INSERT REFUELS ---
    for (row, odometer_val, date_val) in raw_refuels:
        fuel_type = row[2] if len(row) > 2 else ''
        price_unit = float(row[3]) if len(row) > 3 and row[3] else 0.0
        total_cost = float(row[4]) if len(row) > 4 and row[4] else 0.0
        liters = float(row[5]) if len(row) > 5 and row[5] else 0.0
        is_full = 1 if len(row) > 6 and row[6] == 'Sì' else 0
        fuel2 = row[7] if len(row) > 7 else ''
        price_unit2 = float(row[8]) if len(row) > 8 and row[8] else 0.0
        total_cost2 = float(row[9]) if len(row) > 9 and row[9] else 0.0
        liters2 = float(row[10]) if len(row) > 10 and row[10] else 0.0
        is_full2 = 1 if len(row) > 11 and row[11] == 'Sì' else 0
        fuel3 = row[12] if len(row) > 12 else ''
        price_unit3 = float(row[13]) if len(row) > 13 and row[13] else 0.0
        total_cost3 = float(row[14]) if len(row) > 14 and row[14] else 0.0
        liters3 = float(row[15]) if len(row) > 15 and row[15] else 0.0
        is_full3 = 1 if len(row) > 16 and row[16] == 'Sì' else 0
        consumption = row[17] if len(row) > 17 else ''
        distance = float(row[18]) if len(row) > 18 and row[18] else 0.0
        gas_station = row[19] if len(row) > 19 else ''
        driver = row[20] if len(row) > 20 else ''
        reason = row[21] if len(row) > 21 else ''
        payment_method = row[22] if len(row) > 22 else ''
        notes = row[23] if len(row) > 23 else ''
        insert_activity(
            'refuel',
            date=date_val, odometer=odometer_val, notes=notes,
            fuelType=fuel_type, priceUnit=price_unit, totalCost=total_cost, liters=liters, isFull=is_full,
            fuel2=fuel2, priceUnit2=price_unit2, totalCost2=total_cost2, liters2=liters2, isFull2=is_full2,
            fuel3=fuel3, priceUnit3=price_unit3, totalCost3=total_cost3, liters3=liters3, isFull3=is_full3,
            consumption=consumption, distance=distance, gasStation=gas_station,
            driver=driver, reason=reason, paymentMethod=payment_method,
        )

    # --- INSERT EXPENSES ---
    for (row, odometer_val, date_val) in raw_expenses:
        total_cost = float(row[2]) if len(row) > 2 and row[2] else 0.0
        category = row[3] if len(row) > 3 and row[3] else 'Altro'
        location = row[4] if len(row) > 4 else ''
        driver = row[5] if len(row) > 5 else ''
        reason = row[6] if len(row) > 6 else ''
        payment_method = row[7] if len(row) > 7 else ''
        notes = row[8] if len(row) > 8 else ''
        insert_activity(
            'expense',
            date=date_val, odometer=odometer_val, notes=notes,
            cost=total_cost, category=category, location=location,
            driver=driver, reason=reason, paymentMethod=payment_method,
        )

    # --- INSERT SERVICES (grouped by odometer+date) ---
    # In Drivvo each maintenance item is a separate row with the same odometer+date.
    # CoTrack stores a service as a single entry with description = JSON {"item": cost}
    # and cost = sum of all items. Group rows sharing the same (odometer, date) key.
    from collections import OrderedDict
    service_groups = OrderedDict()  # key=(odometer, date) -> group dict
    for s in raw_services:
        if s['description'].startswith('{'):
            # Esportazione di CoTrack: la riga e' gia' una manutenzione completa, con il dettaglio in JSON
            insert_activity(
                'service',
                date=s['date'], odometer=s['odometer'], notes=s['notes'],
                cost=s['cost'], description=s['description'],
                provider=s['provider'], driver=s['driver'], paymentMethod=s['payment_method'],
            )
            continue
        key = (s['odometer'], s['date'])
        if key not in service_groups:
            service_groups[key] = {
                'odometer': s['odometer'],
                'date': s['date'],
                'items': {},          # {description: cost}
                'provider': s['provider'],
                'driver': s['driver'],
                'payment_method': s['payment_method'],
                'notes': s['notes'],
            }
        g = service_groups[key]
        # Accumulate items — if same description appears twice, sum costs
        desc = s['description']
        g['items'][desc] = g['items'].get(desc, 0.0) + s['cost']
        # Take non-empty provider/notes from any row in the group
        if not g['provider'] and s['provider']:
            g['provider'] = s['provider']
        if not g['notes'] and s['notes']:
            g['notes'] = s['notes']

    for g in service_groups.values():
        total_cost = round(sum(g['items'].values()), 2)
        # Store items as JSON string (CoTrack multi-select format)
        description_json = _json.dumps(g['items'], ensure_ascii=False)
        insert_activity(
            'service',
            date=g['date'], odometer=g['odometer'], notes=g['notes'],
            cost=total_cost, description=description_json,
            provider=g['provider'], driver=g['driver'], paymentMethod=g['payment_method'],
        )

    if max_odometer > 0:
        # Importare uno storico piu' vecchio non deve far tornare indietro il contachilometri
        conn.execute("UPDATE vehicles SET odometer = MAX(COALESCE(odometer, 0), ?) WHERE id = ?", (max_odometer, vehicle_id))
        
    return import_count

@app.route('/api/vehicles', methods=['GET', 'POST'])
def vehicles_route():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    
    garage_id = request.args.get('garage_id', type=int) or (request.json.get('garage_id') if request.is_json else None)
    if not garage_id:
        return jsonify({"errore": _("Missing garage_id")}), 400
        
    conn = get_db_connection()
    p = conn.execute("SELECT id FROM garages WHERE id = ? AND user_id = ?", (garage_id, session['user_id'])).fetchone()
    if not p:
        conn.close()
        return jsonify({"errore": _("Garage not found or unauthorized")}), 404
        
    if request.method == 'POST':
        data = request.json
        veh_id = data.get('id')
        brand = data.get('brand')
        model = data.get('model')
        v_type = data.get('type', 'Auto')
        fuel = data.get('fuel', '')
        plate = data.get('plate', '')
        year = int(data.get('year')) if data.get('year') else 2020
        odometer = float(data.get('odometer')) if data.get('odometer') else 0.0
        tank_size = float(data.get('tankSize')) if data.get('tankSize') else 40.0
        
        battery_capacity = float(data.get('batteryCapacity')) if data.get('batteryCapacity') is not None and data.get('batteryCapacity') != '' else None
        battery_capacity_unit = data.get('batteryCapacityUnit', 'Wh')
        battery_voltage = float(data.get('batteryVoltage')) if data.get('batteryVoltage') is not None and data.get('batteryVoltage') != '' else None
        battery_amp_hours = float(data.get('batteryAmpHours')) if data.get('batteryAmpHours') is not None and data.get('batteryAmpHours') != '' else None
        
        vin = (data.get('vin') or '').strip().upper() or None
        engine_capacity = int(data.get('engineCapacity')) if data.get('engineCapacity') not in (None, '') else None
        power_kw = float(data.get('powerKw')) if data.get('powerKw') not in (None, '') else None
        horse_power = int(data.get('horsePower')) if data.get('horsePower') not in (None, '') else None
        fiscal_hp = int(data.get('fiscalHp')) if data.get('fiscalHp') not in (None, '') else None
        euro_class = (data.get('euroClass') or '').strip() or None
        
        if not veh_id or not brand or not model:
            conn.close()
            return jsonify({"errore": "Missing required fields"}), 400
            
        try:
            conn.execute('''
                INSERT INTO vehicles (id, brand, model, type, fuel, plate, year, odometer, tankSize, garage_id, archived, batteryCapacity, batteryCapacityUnit, batteryVoltage, batteryAmpHours, vin, engineCapacity, powerKw, horsePower, fiscalHp, euroClass)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (veh_id, brand, model, v_type, fuel, plate, year, odometer, tank_size, garage_id, 0, battery_capacity, battery_capacity_unit, battery_voltage, battery_amp_hours, vin, engine_capacity, power_kw, horse_power, fiscal_hp, euro_class))
            conn.commit()
        except sqlite3.IntegrityError as e:
            conn.close()
            return jsonify({"errore": f"Vehicle already exists: {str(e)}"}), 400
        
        row = conn.execute("SELECT * FROM vehicles WHERE id = ?", (veh_id,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201
        
    rows = conn.execute("SELECT * FROM vehicles WHERE garage_id = ?", (garage_id,)).fetchall()
    conn.close()
    return jsonify([dict(row) for row in rows])

@app.route('/api/vehicles/<vehicle_id>', methods=['PUT', 'DELETE'])
def vehicle_detail_route(vehicle_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    v = conn.execute('''
        SELECT v.* FROM vehicles v
        JOIN garages p ON v.garage_id = p.id
        WHERE v.id = ? AND p.user_id = ?
    ''', (vehicle_id, session['user_id'])).fetchone()
    if not v:
        conn.close()
        return jsonify({"errore": _("Vehicle not found or unauthorized")}), 404
        
    if request.method == 'DELETE':
        conn.execute("DELETE FROM vehicle_activities WHERE vehicleId = ?", (vehicle_id,))
        conn.execute("DELETE FROM vehicles WHERE id = ?", (vehicle_id,))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
        
    data = request.json
    brand = data.get('brand', v['brand'])
    model = data.get('model', v['model'])
    v_type = data.get('type', v['type'])
    fuel = data.get('fuel', v['fuel'])
    plate = data.get('plate', v['plate'])
    year = int(data.get('year')) if data.get('year') else v['year']
    odometer = float(data.get('odometer')) if data.get('odometer') else v['odometer']
    tank_size = float(data.get('tankSize')) if data.get('tankSize') else v['tankSize']
    archived = int(data.get('archived', v['archived'])) if 'archived' in data else v['archived']
    
    battery_capacity = float(data.get('batteryCapacity')) if 'batteryCapacity' in data and data.get('batteryCapacity') not in (None, '') else (None if 'batteryCapacity' in data else (v['batteryCapacity'] if 'batteryCapacity' in v.keys() else None))
    battery_capacity_unit = data.get('batteryCapacityUnit', v['batteryCapacityUnit'] if 'batteryCapacityUnit' in v.keys() else 'Wh')
    battery_voltage = float(data.get('batteryVoltage')) if 'batteryVoltage' in data and data.get('batteryVoltage') not in (None, '') else (None if 'batteryVoltage' in data else (v['batteryVoltage'] if 'batteryVoltage' in v.keys() else None))
    battery_amp_hours = float(data.get('batteryAmpHours')) if 'batteryAmpHours' in data and data.get('batteryAmpHours') not in (None, '') else (None if 'batteryAmpHours' in data else (v['batteryAmpHours'] if 'batteryAmpHours' in v.keys() else None))
    
    vin = (data.get('vin') or '').strip().upper() if 'vin' in data else (v['vin'] if 'vin' in v.keys() else None)
    if not vin:
        vin = None
    engine_capacity = int(data.get('engineCapacity')) if 'engineCapacity' in data and data.get('engineCapacity') not in (None, '') else (None if 'engineCapacity' in data else (v['engineCapacity'] if 'engineCapacity' in v.keys() else None))
    power_kw = float(data.get('powerKw')) if 'powerKw' in data and data.get('powerKw') not in (None, '') else (None if 'powerKw' in data else (v['powerKw'] if 'powerKw' in v.keys() else None))
    horse_power = int(data.get('horsePower')) if 'horsePower' in data and data.get('horsePower') not in (None, '') else (None if 'horsePower' in data else (v['horsePower'] if 'horsePower' in v.keys() else None))
    fiscal_hp = int(data.get('fiscalHp')) if 'fiscalHp' in data and data.get('fiscalHp') not in (None, '') else (None if 'fiscalHp' in data else (v['fiscalHp'] if 'fiscalHp' in v.keys() else None))
    euro_class = (data.get('euroClass') or '').strip() if 'euroClass' in data else (v['euroClass'] if 'euroClass' in v.keys() else None)
    if not euro_class:
        euro_class = None
    
    conn.execute('''
        UPDATE vehicles 
        SET brand = ?, model = ?, type = ?, fuel = ?, plate = ?, year = ?, odometer = ?, tankSize = ?, archived = ?,
            batteryCapacity = ?, batteryCapacityUnit = ?, batteryVoltage = ?, batteryAmpHours = ?,
            vin = ?, engineCapacity = ?, powerKw = ?, horsePower = ?, fiscalHp = ?, euroClass = ?
        WHERE id = ?
    ''', (brand, model, v_type, fuel, plate, year, odometer, tank_size, archived, battery_capacity, battery_capacity_unit, battery_voltage, battery_amp_hours, vin, engine_capacity, power_kw, horse_power, fiscal_hp, euro_class, vehicle_id))
    conn.commit()
    
    row = conn.execute("SELECT * FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))

@app.route('/api/vehicles/<vehicle_id>/check-recall', methods=['POST'])
def check_vehicle_recall_route(vehicle_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    v = conn.execute('''
        SELECT v.*, u.username AS user_email
        FROM vehicles v
        JOIN garages g ON v.garage_id = g.id
        JOIN users u ON g.user_id = u.id
        WHERE v.id = ? AND g.user_id = ?
    ''', (vehicle_id, session['user_id'])).fetchone()
    
    if not v:
        conn.close()
        return jsonify({"errore": _("Vehicle not found or unauthorized")}), 404
        
    vin = (v['vin'] or '').strip()
    brand = (v['brand'] or '').strip()
    if not vin:
        conn.close()
        return jsonify({"errore": _("Vehicle has no chassis number (VIN) registered")}), 400
        
    try:
        res = check_vin_recall(brand, vin)
        now_str = datetime.now().isoformat()
        status = res.get('status')
        details = res.get('details', '')
        
        conn.execute('''
            UPDATE vehicles
            SET recall_status = ?, recall_details = ?, last_recall_check = ?
            WHERE id = ?
        ''', (status, details, now_str, vehicle_id))
        conn.commit()
        
        email_sent = False
        if res.get('has_recall') or status == 'found':
            row_email = conn.execute(
                "SELECT value FROM configurations WHERE key = ?",
                (f"user_config:{session['user_id']}:vehicle_recalls_email",)
            ).fetchone()
            custom_email = (row_email['value'] or '').strip() if row_email else ''
            user_email = custom_email or v['user_email']
            if user_email and '@' in user_email:
                email_sent = send_recall_alert_email(user_email, dict(v), details)
                
        row = conn.execute("SELECT * FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
        conn.close()
        
        return jsonify({
            "success": True,
            "vehicle": dict(row),
            "recall_status": status,
            "recall_details": details,
            "last_recall_check": now_str,
            "has_recall": res.get('has_recall', False),
            "email_sent": email_sent
        })
    except Exception as e:
        conn.close()
        return jsonify({"errore": f"Errore durante la verifica del richiamo: {str(e)}"}), 500

def calculate_next_target_date(base_date_str, recurrence_val, recurrence_unit):
    """Calculates the next target date string (YYYY-MM-DD) based on a base date and recurrence rule."""
    if not base_date_str or not recurrence_val or not recurrence_unit:
        return None
    try:
        parts = str(base_date_str).split('T')[0].split(' ')[0].split('-')
        if len(parts) == 3:
            y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
            base_date = datetime(y, m, d)
            rec_val = int(recurrence_val)
            if recurrence_unit == 'days':
                next_date = base_date + timedelta(days=rec_val)
            elif recurrence_unit == 'months':
                month = base_date.month - 1 + rec_val
                year = base_date.year + month // 12
                month = month % 12 + 1
                is_leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
                max_days = [31, 29 if is_leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1]
                day = min(base_date.day, max_days)
                next_date = base_date.replace(year=year, month=month, day=day)
            elif recurrence_unit == 'years':
                year = base_date.year + rec_val
                month = base_date.month
                is_leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
                max_days = [31, 29 if is_leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1]
                day = min(base_date.day, max_days)
                next_date = base_date.replace(year=year, month=month, day=day)
            else:
                return None
            return next_date.strftime('%Y-%m-%d')
    except Exception as e:
        app.logger.error(f"Errore calcolo next_target_date: {e}")
    return None

def check_and_handle_triggered_reminders(conn, vehicle_id, activity_data, vehicle_odometer=0):
    """
    Automatically advances recurring reminders matching a newly recorded expense or service activity.
    """
    act_type = activity_data.get('type')
    if act_type not in ('expense', 'service'):
        return []

    date_str = str(activity_data.get('date') or datetime.now().strftime('%Y-%m-%d')).split('T')[0].split(' ')[0]
    odometer_val = activity_data.get('odometer')
    if odometer_val is None:
        odometer_val = vehicle_odometer or 0.0
    else:
        try:
            odometer_val = float(odometer_val)
        except (ValueError, TypeError):
            odometer_val = vehicle_odometer or 0.0

    reminders = conn.execute(
        "SELECT * FROM vehicle_activities WHERE type = 'reminder' AND vehicleId = ?",
        (vehicle_id,)
    ).fetchall()

    updated_reminders = []
    category_raw = (activity_data.get('category') or '').strip().lower()
    desc_raw = (activity_data.get('description') or '').strip().lower()

    service_items = set()
    if act_type == 'service':
        raw_desc = activity_data.get('description') or ''
        if raw_desc.startswith('{') and raw_desc.endswith('}'):
            try:
                parsed = json.loads(raw_desc)
                if isinstance(parsed, dict):
                    service_items = {k.strip().lower() for k in parsed.keys()}
            except Exception:
                pass
        if desc_raw:
            service_items.add(desc_raw)

    for rem in reminders:
        if not rem['isRecurring']:
            continue

        rem_desc = (rem['description'] or '').strip().lower()
        is_match = False

        if act_type == 'expense':
            if category_raw and category_raw == rem_desc:
                is_match = True
            elif desc_raw and desc_raw == rem_desc:
                is_match = True
        elif act_type == 'service':
            if rem_desc in service_items:
                is_match = True
            elif category_raw and category_raw == rem_desc:
                is_match = True

        if is_match:
            new_target_date = rem['targetDate']
            new_next_target_date = rem['nextTargetDate']
            new_target_odometer = rem['targetOdometer']

            if rem['triggerType'] in ('date', 'both') and rem['recurrenceVal'] and rem['recurrenceUnit']:
                calculated_next = calculate_next_target_date(date_str, rem['recurrenceVal'], rem['recurrenceUnit'])
                if calculated_next:
                    new_target_date = date_str
                    new_next_target_date = calculated_next

            if rem['triggerType'] in ('odometer', 'both') and rem['recurrenceKm']:
                new_target_odometer = odometer_val + float(rem['recurrenceKm'])

            conn.execute('''
                UPDATE vehicle_activities
                SET targetDate = ?, targetOdometer = ?, nextTargetDate = ?
                WHERE id = ?
            ''', (new_target_date, new_target_odometer, new_next_target_date, rem['id']))

            updated_row = conn.execute("SELECT * FROM vehicle_activities WHERE id = ?", (rem['id'],)).fetchone()
            if updated_row:
                updated_reminders.append(dict(updated_row))

    return updated_reminders

def ensure_tire_rotation_reminder(conn, vehicle_id, activity_data, vehicle_odometer=0):
    """
    When a 'Nuovi pneumatici' maintenance is recorded, automatically create (or refresh)
    a recurring 'Inversione gomme' reminder every 10000 km.
    Returns the created/updated reminder row as a dict, or None if not applicable.
    """
    if activity_data.get('type') != 'service':
        return None

    raw_desc = activity_data.get('description') or ''
    is_tire_change = False
    if raw_desc.startswith('{') and raw_desc.endswith('}'):
        try:
            parsed = json.loads(raw_desc)
            if isinstance(parsed, dict):
                is_tire_change = any(k.strip().lower() == 'nuovi pneumatici' for k in parsed.keys())
        except Exception:
            pass
    if not is_tire_change:
        return None

    date_str = str(activity_data.get('date') or datetime.now().strftime('%Y-%m-%d')).split('T')[0].split(' ')[0]
    odometer_val = activity_data.get('odometer')
    if odometer_val is None:
        odometer_val = vehicle_odometer or 0.0
    else:
        try:
            odometer_val = float(odometer_val)
        except (ValueError, TypeError):
            odometer_val = vehicle_odometer or 0.0

    reminder_label = 'Inversione gomme'
    existing = conn.execute(
        "SELECT * FROM vehicle_activities WHERE type = 'reminder' AND vehicleId = ? AND lower(description) = ?",
        (vehicle_id, reminder_label.lower())
    ).fetchone()

    target_odometer = odometer_val + 10000

    if existing:
        conn.execute('''
            UPDATE vehicle_activities
            SET targetOdometer = ?, recurrenceKm = ?, isRecurring = 1,
                triggerType = 'odometer', targetDate = NULL, nextTargetDate = NULL
            WHERE id = ?
        ''', (target_odometer, 10000, existing['id']))
        reminder_id = existing['id']
    else:
        reminder_id = f"ent-reminder-{secrets.token_hex(8)}"
        conn.execute('''
            INSERT INTO vehicle_activities
                (id, vehicleId, type, date, description, triggerType, targetOdometer,
                 isRecurring, recurrenceKm, notes)
            VALUES (?, ?, 'reminder', ?, ?, 'odometer', ?, 1, ?, ?)
        ''', (reminder_id, vehicle_id, date_str, reminder_label, target_odometer, 10000,
              'Generato automaticamente dopo il montaggio di nuovi pneumatici.'))

    row = conn.execute("SELECT * FROM vehicle_activities WHERE id = ?", (reminder_id,)).fetchone()
    return dict(row) if row else None

@app.route('/api/vehicle-entries', methods=['GET', 'POST'])
def vehicle_entries_route():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    garage_id = request.args.get('garage_id', type=int) or (request.json.get('garage_id') if request.is_json else None)
    if not garage_id:
        return jsonify({"errore": _("Missing garage_id")}), 400
        
    conn = get_db_connection()
    p = conn.execute("SELECT id FROM garages WHERE id = ? AND user_id = ?", (garage_id, session['user_id'])).fetchone()
    if not p:
        conn.close()
        return jsonify({"errore": _("Garage not found or unauthorized")}), 404
        
    if request.method == 'POST':
        data = request.json
        act_id = data.get('id')
        vehicle_id = data.get('vehicleId')
        v_type = data.get('type')
        date_val = data.get('date')
        odometer_val = float(data.get('odometer')) if data.get('odometer') is not None else None
        
        if not act_id or not vehicle_id or not v_type or not date_val:
            conn.close()
            return jsonify({"errore": "Missing required fields"}), 400
            
        v = conn.execute("SELECT id, brand, model, plate, odometer FROM vehicles WHERE id = ? AND garage_id = ?", (vehicle_id, garage_id)).fetchone()
        if not v:
            conn.close()
            return jsonify({"errore": "Vehicle not found in active garage"}), 404
            
        cursor = conn.execute("PRAGMA table_info(vehicle_activities)")
        valid_cols = set(row['name'] for row in cursor.fetchall())

        keys = list(data.keys())
        db_keys = []
        db_vals = []
        for k in keys:
            if k not in valid_cols or k in ('garage_id', 'portfolio_id'):
                continue
            val = data[k]
            if isinstance(val, bool):
                val = 1 if val else 0
            db_keys.append(k)
            db_vals.append(val)
            
        fields_str = ', '.join(db_keys)
        placeholders = ', '.join(['?'] * len(db_keys))
        
        conn.execute(f"INSERT INTO vehicle_activities ({fields_str}) VALUES ({placeholders})", db_vals)
        
        if odometer_val is not None and v_type != 'reminder':
            if odometer_val > (v['odometer'] or 0):
                conn.execute("UPDATE vehicles SET odometer = ? WHERE id = ?", (odometer_val, vehicle_id))

        # Aggiornamento automatico dei promemoria ricorrenti corrispondenti
        updated_reminders = []
        if v_type in ('expense', 'service'):
            try:
                updated_reminders = check_and_handle_triggered_reminders(
                    conn, vehicle_id, data, vehicle_odometer=v['odometer']
                )
            except Exception as rem_err:
                app.logger.error(f"Errore gestione promemoria ricorrenti: {rem_err}")

        # Auto-creazione del promemoria "Inversione gomme" dopo un montaggio di nuovi pneumatici
        auto_reminder = None
        if v_type == 'service':
            try:
                auto_reminder = ensure_tire_rotation_reminder(
                    conn, vehicle_id, data, vehicle_odometer=v['odometer']
                )
                if auto_reminder:
                    updated_reminders.append(auto_reminder)
            except Exception as tire_err:
                app.logger.error(f"Errore creazione promemoria inversione gomme: {tire_err}")

        conn.commit()
        row = conn.execute("SELECT * FROM vehicle_activities WHERE id = ?", (act_id,)).fetchone()
        row_dict = dict(row) if row else {}
        drivvo_service = get_drivvo_service(conn, session['user_id'])
        conn.close()
        
        # Sincronizzazione automatica verso Drivvo
        if row_dict:
            try:
                v_plate = v['plate'] if 'plate' in v.keys() else None
                v_brand = v['brand'] if 'brand' in v.keys() else None
                v_model = v['model'] if 'model' in v.keys() else None
                drivvo_service.sync_activity_async(row_dict, vehicle_plate=v_plate, vehicle_brand=v_brand, vehicle_model=v_model)
                for ur in updated_reminders:
                    drivvo_service.sync_activity_async(ur, vehicle_plate=v_plate, vehicle_brand=v_brand, vehicle_model=v_model)
            except Exception as sync_err:
                app.logger.error(f"Errore avvio sync Drivvo: {sync_err}")

        return jsonify(row_dict), 201
        
    vehicle_id = request.args.get('vehicle_id')
    if vehicle_id:
        rows = conn.execute('''
            SELECT a.* FROM vehicle_activities a
            JOIN vehicles v ON a.vehicleId = v.id
            WHERE v.garage_id = ? AND a.vehicleId = ?
            ORDER BY a.date DESC, a.odometer DESC
        ''', (garage_id, vehicle_id)).fetchall()
    else:
        rows = conn.execute('''
            SELECT a.* FROM vehicle_activities a
            JOIN vehicles v ON a.vehicleId = v.id
            WHERE v.garage_id = ?
            ORDER BY a.date DESC, a.odometer DESC
        ''', (garage_id,)).fetchall()
        
    conn.close()
    return jsonify([dict(row) for row in rows])

@app.route('/api/vehicle-entries/<entry_id>', methods=['PUT', 'DELETE'])
def vehicle_entry_detail_route(entry_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    e = conn.execute('''
        SELECT a.*, v.garage_id FROM vehicle_activities a
        JOIN vehicles v ON a.vehicleId = v.id
        JOIN garages p ON v.garage_id = p.id
        WHERE a.id = ? AND p.user_id = ?
    ''', (entry_id, session['user_id'])).fetchone()
    if not e:
        conn.close()
        return jsonify({"errore": _("Activity not found or unauthorized")}), 404
        
    if request.method == 'DELETE':
        conn.execute("DELETE FROM vehicle_activities WHERE id = ?", (entry_id,))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
        
    data = request.json or {}
    cursor = conn.execute("PRAGMA table_info(vehicle_activities)")
    valid_cols = set(row['name'] for row in cursor.fetchall()) - {'id', 'type'}
    
    keys = list(data.keys())
    update_pairs = []
    vals = []
    for k in keys:
        if k not in valid_cols or k in ('garage_id', 'portfolio_id'):
            continue
        val = data[k]
        if isinstance(val, bool):
            val = 1 if val else 0
        update_pairs.append(f"{k} = ?")
        vals.append(val)
        
    if update_pairs:
        vals.append(entry_id)
        update_str = ', '.join(update_pairs)
        conn.execute(f"UPDATE vehicle_activities SET {update_str} WHERE id = ?", vals)
    
    updated = conn.execute("SELECT * FROM vehicle_activities WHERE id = ?", (entry_id,)).fetchone()
    if updated and updated['odometer'] is not None and e['type'] != 'reminder':
        v = conn.execute("SELECT odometer FROM vehicles WHERE id = ?", (updated['vehicleId'],)).fetchone()
        if v and updated['odometer'] > v['odometer']:
            conn.execute("UPDATE vehicles SET odometer = ? WHERE id = ?", (updated['odometer'], updated['vehicleId']))
            
    conn.commit()
    conn.close()
    return jsonify(dict(updated)) if updated else jsonify({})

@app.route('/api/vehicles/import-historical', methods=['POST'])
def vehicles_import_historical():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    garage_id = request.json.get('garage_id')
    if not garage_id:
        return jsonify({"errore": _("Missing garage_id")}), 400
        
    conn = get_db_connection()
    p = conn.execute("SELECT id FROM garages WHERE id = ? AND user_id = ?", (garage_id, session['user_id'])).fetchone()
    if not p:
        conn.close()
        return jsonify({"errore": _("Garage not found or unauthorized")}), 404
        
    try:
        import_dir = os.path.join(os.path.dirname(__file__), 'import')
        if not os.path.exists(import_dir):
            conn.close()
            return jsonify({"errore": "Cartella import/ non trovata"}), 404
            
        files = os.listdir(import_dir)
        csv_files = [f for f in files if f.lower().endswith('.csv')]
        
        imported_stats = {}
        for file in csv_files:
            filepath = os.path.join(import_dir, file)
            match = re.search(r'VEICOLO-(.*)\.csv$', file, re.IGNORECASE)
            name = match.group(1).upper() if match else 'VEICOLO'
            veh_id = f"veh-{name.lower()}-{garage_id}"
            
            brand = name
            model = name
            fuel = 'Benzina'
            plate = 'XX 000 YY'
            tank_size = 40.0
            v_type = 'Auto'
            
            if 'PANDA' in name:
                brand = 'Fiat'
                model = 'Panda'
                fuel = 'Metano'
                plate = 'AB 123 CD'
                tank_size = 38.0
            elif 'SKODA' in name:
                brand = 'Skoda'
                model = 'Kamiq'
                fuel = 'Metano'
                plate = 'XY 987 ZW'
                tank_size = 50.0
                
            conn.execute('''
                INSERT OR REPLACE INTO vehicles (id, brand, model, type, fuel, plate, year, odometer, tankSize, garage_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (veh_id, brand, model, v_type, fuel, plate, 2020, 0.0, tank_size, garage_id))
            
            with open(filepath, 'r', encoding='utf-8') as f:
                csv_content = f.read()
                
            stats = parse_and_insert_csv(conn, veh_id, csv_content)
            imported_stats[name] = stats
            
        conn.commit()
        conn.close()
        return jsonify({"success": True, "imported": imported_stats})
    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({"errore": f"Errore durante l'importazione: {str(e)}"}), 500

@app.route('/api/vehicles/<vehicle_id>/import', methods=['POST'])
def vehicle_custom_import(vehicle_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    csv_content = request.json.get('csvContent')
    if not csv_content:
        return jsonify({"errore": "Missing csvContent"}), 400
        
    conn = get_db_connection()
    v = conn.execute('''
        SELECT v.* FROM vehicles v
        JOIN garages p ON v.garage_id = p.id
        WHERE v.id = ? AND p.user_id = ?
    ''', (vehicle_id, session['user_id'])).fetchone()
    if not v:
        conn.close()
        return jsonify({"errore": "Vehicle not found or unauthorized"}), 404
        
    try:
        stats = parse_and_insert_csv(conn, vehicle_id, csv_content)
        conn.commit()
        conn.close()
        return jsonify({"success": True, "count": stats})
    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({"errore": f"Errore durante l'importazione CSV: {str(e)}"}), 500

@app.route('/api/vehicles/<vehicle_id>/export', methods=['GET'])
def vehicle_custom_export(vehicle_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    v = conn.execute('''
        SELECT v.* FROM vehicles v
        JOIN garages p ON v.garage_id = p.id
        WHERE v.id = ? AND p.user_id = ?
    ''', (vehicle_id, session['user_id'])).fetchone()
    if not v:
        conn.close()
        return "Vehicle not found", 404
        
    try:
        refuels = conn.execute("SELECT * FROM vehicle_activities WHERE vehicleId = ? AND type = 'refuel' ORDER BY odometer DESC, date DESC", (vehicle_id,)).fetchall()
        expenses = conn.execute("SELECT * FROM vehicle_activities WHERE vehicleId = ? AND type = 'expense' ORDER BY odometer DESC, date DESC", (vehicle_id,)).fetchall()
        services = conn.execute("SELECT * FROM vehicle_activities WHERE vehicleId = ? AND type = 'service' ORDER BY odometer DESC, date DESC", (vehicle_id,)).fetchall()
        conn.close()
        
        lines = []
        def q(val):
            if val is None:
                return '""'
            return f'"{str(val).replace(chr(34), chr(34)+chr(34))}"'
            
        lines.append('##Refuelling')
        lines.append('"Contachilometri (km)","Data","Carburante","Prezzo / kg","Costo totale","Volume","Pieno","Secondo carburante","Prezzo / kg","Costo totale","Volume","Pieno" 2,"Terzo carburante","Prezzo / kg","Costo totale","Volume","Pieno" 3,"Consumo","Distanza","Distributore di benzina","Guidatore","Motivo","Metodo di pagamento","Note"')
        for r in refuels:
            lines.append(','.join([
                q(r['odometer']), q(r['date']), q(r['fuelType']), q(r['priceUnit']), q(r['totalCost']), q(r['liters']),
                q('Sì' if r['isFull'] else 'No'), q(r['fuel2']), q(r['priceUnit2']), q(r['totalCost2']), q(r['liters2']),
                q('Sì' if r['isFull2'] else 'No'), q(r['fuel3']), q(r['priceUnit3']), q(r['totalCost3']), q(r['liters3']),
                q('Sì' if r['isFull3'] else 'No'), q(r['consumption']), q(r['distance']), q(r['gasStation']), q(r['driver']),
                q(r['reason']), q(r['paymentMethod']), q(r['notes'])
            ]))
            
        lines.append('')
        
        lines.append('##Expense')
        lines.append('"Contachilometri (km)","Data","Costo totale","Tipologia di spesa","Spesa locale","Guidatore","Motivo","Metodo di pagamento","Note"')
        for e in expenses:
            lines.append(','.join([
                q(e['odometer']), q(e['date']), q(e['cost']), q(e['category']), q(e['location']), q(e['driver']),
                q(e['reason']), q(e['paymentMethod']), q(e['notes'])
            ]))
            
        lines.append('')
        
        lines.append('##Service')
        lines.append('"Contachilometri (km)","Data","Costo totale","Tipologia di manutenzione","Manutenzione locale","Guidatore","Metodo di pagamento","Note"')
        for s in services:
            lines.append(','.join([
                q(s['odometer']), q(s['date']), q(s['cost']), q(s['description']), q(s['provider']), q(s['driver']),
                q(s['paymentMethod']), q(s['notes'])
            ]))
            
        lines.append('')
        csv_content = '\n'.join(lines)
        
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
        filename = f"{timestamp}_VEICOLO-{v['brand'].upper()}-{v['model'].upper()}.csv"
        
        response = make_response(csv_content)
        response.headers['Content-Type'] = 'text/csv'
        response.headers['Content-Disposition'] = f'attachment; filename={filename}'
        return response
    except Exception as e:
        return f"Error: {str(e)}", 500

@app.route('/api/vehicles/reset', methods=['POST'])
def vehicle_reset_route():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    garage_id = request.json.get('garage_id')
    if not garage_id:
        return jsonify({"errore": _("Missing garage_id")}), 400
        
    conn = get_db_connection()
    p = conn.execute("SELECT id FROM garages WHERE id = ? AND user_id = ?", (garage_id, session['user_id'])).fetchone()
    if not p:
        conn.close()
        return jsonify({"errore": _("Garage not found or unauthorized")}), 404
        
    try:
        conn.execute('''
            DELETE FROM vehicle_activities 
            WHERE vehicleId IN (SELECT id FROM vehicles WHERE garage_id = ?)
        ''', (garage_id,))
        conn.execute("DELETE FROM vehicles WHERE garage_id = ?", (garage_id,))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({"errore": f"Errore durante il reset: {str(e)}"}), 500

@app.route('/api/vehicles/import-backup', methods=['POST'])
def vehicle_import_backup():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    garage_id = request.json.get('garage_id')
    vehicles = request.json.get('vehicles', [])
    entries = request.json.get('entries', [])
    
    if not garage_id:
        return jsonify({"errore": _("Missing garage_id")}), 400
        
    conn = get_db_connection()
    p = conn.execute("SELECT id FROM garages WHERE id = ? AND user_id = ?", (garage_id, session['user_id'])).fetchone()
    if not p:
        conn.close()
        return jsonify({"errore": _("Garage not found or unauthorized")}), 404
        
    try:
        conn.execute("DELETE FROM vehicle_activities WHERE vehicleId IN (SELECT id FROM vehicles WHERE garage_id = ?)", (garage_id,))
        conn.execute("DELETE FROM vehicles WHERE garage_id = ?", (garage_id,))
        
        for v in vehicles:
            conn.execute('''
                INSERT INTO vehicles (id, brand, model, type, fuel, plate, year, odometer, tankSize, garage_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (v['id'], v['brand'], v['model'], v['type'], v['fuel'], v.get('plate'), v.get('year'), v.get('odometer', 0.0), v.get('tankSize'), garage_id))
            
        # I nomi delle colonne finiscono nella query: accetta solo quelli reali
        valid_cols = {row['name'] for row in conn.execute("PRAGMA table_info(vehicle_activities)")}
        vehicle_ids = {v['id'] for v in vehicles}
        for e in entries:
            if e.get('vehicleId') not in vehicle_ids:
                continue
            keys = [k for k in e.keys() if k in valid_cols]
            vals = []
            for k in keys:
                val = e[k]
                if isinstance(val, bool):
                    val = 1 if val else 0
                vals.append(val)
                
            fields_str = ', '.join(keys)
            placeholders = ', '.join(['?'] * len(keys))
            conn.execute(f"INSERT INTO vehicle_activities ({fields_str}) VALUES ({placeholders})", vals)
            
        conn.commit()
        conn.close()
        return jsonify({"success": True})
    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({"errore": f"Errore durante l'importazione backup: {str(e)}"}), 500

# --- API PRESTITI (LOANS) ---

# --- LOAN GROUPS CRUD ---
@app.route('/api/loan_groups', methods=['GET', 'POST'])
def manage_loan_groups():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    if request.method == 'POST':
        nome = request.json.get('name') or request.json.get('nome') or 'Nuovo Gruppo'
        cursor = conn.execute("INSERT INTO loan_groups (user_id, name) VALUES (?, ?)", (session['user_id'], nome))
        conn.commit()
        group_id = cursor.lastrowid
        conn.close()
        return jsonify({"messaggio": "Group created", "id": group_id}), 201
    rows = conn.execute("SELECT * FROM loan_groups WHERE user_id = ?", (session['user_id'],)).fetchall()
    conn.close()
    return jsonify([dict(row) for row in rows])

@app.route('/api/loan_groups/<int:group_id>', methods=['PUT'])
def rename_loan_group(group_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    nuovo_nome = request.json.get('name') or request.json.get('nome')
    if not nuovo_nome or not nuovo_nome.strip():
        return jsonify({"errore": "Name cannot be empty"}), 400
    conn = get_db_connection()
    cursor = conn.execute(
        'UPDATE loan_groups SET name = ? WHERE id = ? AND user_id = ?',
        (nuovo_nome.strip(), group_id, session['user_id'])
    )
    conn.commit()
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({"errore": "Loan group not found or unauthorized"}), 404
    conn.close()
    return jsonify({"messaggio": "Group renamed successfully"}), 200

@app.route('/api/loan_groups/<int:group_id>', methods=['DELETE'])
def delete_loan_group(group_id):
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    g = conn.execute("SELECT id FROM loan_groups WHERE id = ? AND user_id = ?", (group_id, session['user_id'])).fetchone()
    if not g:
        conn.close()
        return jsonify({"errore": "Loan group not found or unauthorized"}), 404
    loans = conn.execute("SELECT id FROM loans WHERE loan_group_id = ?", (group_id,)).fetchall()
    for l in loans:
        conn.execute("DELETE FROM loan_payments WHERE loan_id = ?", (l['id'],))
    conn.execute("DELETE FROM loans WHERE loan_group_id = ?", (group_id,))
    conn.execute("DELETE FROM loan_groups WHERE id = ?", (group_id,))
    conn.commit()
    conn.close()
    return jsonify({"messaggio": "Loan group deleted successfully"}), 200

@app.route('/api/loans', methods=['GET', 'POST'])
def loans_route():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    loan_group_id = request.args.get('loan_group_id', type=int) or (request.json.get('loan_group_id') if (request.is_json and request.json) else None)
    if not loan_group_id:
        return jsonify({"errore": "Missing loan_group_id"}), 400
        
    conn = get_db_connection()
    gp = conn.execute("SELECT id FROM loan_groups WHERE id = ? AND user_id = ?", (loan_group_id, session['user_id'])).fetchone()
    if not gp:
        conn.close()
        return jsonify({"errore": "Loan group not found or unauthorized"}), 404
        
    if request.method == 'POST':
        data = request.json
        loan_id = data.get('id') or f"loan-{int(time.time() * 1000)}"
        name = data.get('name')
        principal = float(data.get('principal', 0))
        interest_rate = float(data.get('interest_rate', 0))
        term_months = int(data.get('term_months', 0))
        start_date = data.get('start_date')
        monthly_payment = data.get('monthly_payment')
        rate_type = data.get('rate_type', 'fixed')
        additional_charges = float(data.get('additional_charges') or 0.0)
        payment_day = data.get('payment_day') or 'last'
        if monthly_payment is not None and monthly_payment != '':
            monthly_payment = float(monthly_payment)
        else:
            monthly_payment = None
            
        if not name or principal <= 0 or interest_rate < 0 or term_months <= 0 or not start_date:
            conn.close()
            return jsonify({"errore": "Missing or invalid required fields"}), 400
            
        try:
            conn.execute('''
                INSERT INTO loans (id, name, principal, interest_rate, term_months, start_date, monthly_payment, user_id, loan_group_id, rate_type, additional_charges, payment_day)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (loan_id, name, principal, interest_rate, term_months, start_date, monthly_payment, session['user_id'], loan_group_id, rate_type, additional_charges, payment_day))
            conn.commit()
        except sqlite3.IntegrityError as e:
            conn.close()
            return jsonify({"errore": f"Loan already exists or database error: {str(e)}"}), 400
            
        row = conn.execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201
        
    rows = conn.execute("SELECT * FROM loans WHERE loan_group_id = ? AND user_id = ? ORDER BY name ASC", (loan_group_id, session['user_id'])).fetchall()
    conn.close()
    return jsonify([dict(row) for row in rows])

@app.route('/api/loans/<loan_id>', methods=['PUT', 'DELETE'])
def loan_detail_route(loan_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    loan = conn.execute("SELECT * FROM loans WHERE id = ? AND user_id = ?", (loan_id, session['user_id'])).fetchone()
    if not loan:
        conn.close()
        return jsonify({"errore": _("Loan not found or unauthorized")}), 404
        
    if request.method == 'DELETE':
        conn.execute("DELETE FROM loan_payments WHERE loan_id = ?", (loan_id,))
        conn.execute("DELETE FROM loans WHERE id = ?", (loan_id,))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
        
    data = request.json
    name = data.get('name', loan['name'])
    principal = float(data.get('principal', loan['principal']))
    interest_rate = float(data.get('interest_rate', loan['interest_rate']))
    term_months = int(data.get('term_months', loan['term_months']))
    start_date = data.get('start_date', loan['start_date'])
    monthly_payment = data.get('monthly_payment')
    if monthly_payment is not None and monthly_payment != '':
        monthly_payment = float(monthly_payment)
    else:
        monthly_payment = None
    loan_group_id = data.get('loan_group_id', loan['loan_group_id'])
    rate_type = data.get('rate_type', loan['rate_type'])
    additional_charges = float(data.get('additional_charges', loan['additional_charges'] if 'additional_charges' in loan.keys() else 0.0) or 0.0)
    payment_day = data.get('payment_day', loan['payment_day'] if 'payment_day' in loan.keys() else 'last') or 'last'
        
    conn.execute('''
        UPDATE loans 
        SET name = ?, principal = ?, interest_rate = ?, term_months = ?, start_date = ?, monthly_payment = ?, loan_group_id = ?, rate_type = ?, additional_charges = ?, payment_day = ?
        WHERE id = ?
    ''', (name, principal, interest_rate, term_months, start_date, monthly_payment, loan_group_id, rate_type, additional_charges, payment_day, loan_id))
    conn.commit()
    
    row = conn.execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))

@app.route('/api/loans/<loan_id>/payments', methods=['GET', 'POST'])
def loan_payments_route(loan_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    # verify ownership of the loan
    loan = conn.execute("SELECT * FROM loans WHERE id = ? AND user_id = ?", (loan_id, session['user_id'])).fetchone()
    if not loan:
        conn.close()
        return jsonify({"errore": _("Loan not found or unauthorized")}), 404
        
    if request.method == 'POST':
        data = request.json
        payment_id = data.get('id') or f"pay-{int(time.time() * 1000)}"
        date = data.get('date')
        amount = float(data.get('amount', 0))
        p_type = data.get('type', 'regular') # 'regular' or 'extra'
        notes = data.get('notes', '')
        
        if not date or amount <= 0:
            conn.close()
            return jsonify({"errore": "Missing or invalid payment fields"}), 400
            
        # Evita duplicati (stessa data, tipo e importo per lo stesso prestito)
        duplicato = conn.execute('''
            SELECT id FROM loan_payments
            WHERE loan_id = ? AND date = ? AND type = ? AND amount = ?
        ''', (loan_id, date, p_type, amount)).fetchone()
        
        if duplicato:
            conn.close()
            return jsonify({"errore": "Pagamento duplicato", "duplicato": True}), 409
            
        try:
            conn.execute('''
                INSERT INTO loan_payments (id, loan_id, date, amount, type, notes)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (payment_id, loan_id, date, amount, p_type, notes))
            conn.commit()
        except sqlite3.IntegrityError as e:
            conn.close()
            return jsonify({"errore": f"Payment error: {str(e)}"}), 400
            
        row = conn.execute("SELECT * FROM loan_payments WHERE id = ?", (payment_id,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201
        
    rows = conn.execute("SELECT * FROM loan_payments WHERE loan_id = ? ORDER BY date ASC, id ASC", (loan_id,)).fetchall()
    conn.close()
    return jsonify([dict(row) for row in rows])

@app.route('/api/loans/payments/<payment_id>', methods=['PUT', 'DELETE'])
def loan_payment_detail_route(payment_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    # verify ownership through join
    payment = conn.execute('''
        SELECT p.* FROM loan_payments p
        JOIN loans l ON p.loan_id = l.id
        WHERE p.id = ? AND l.user_id = ?
    ''', (payment_id, session['user_id'])).fetchone()
    
    if not payment:
        conn.close()
        return jsonify({"errore": _("Payment not found or unauthorized")}), 404
        
    if request.method == 'DELETE':
        conn.execute("DELETE FROM loan_payments WHERE id = ?", (payment_id,))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
        
    data = request.json
    date = data.get('date', payment['date'])
    amount = float(data.get('amount', payment['amount']))
    p_type = data.get('type', payment['type'])
    notes = data.get('notes', payment['notes'])
    
    conn.execute('''
        UPDATE loan_payments 
        SET date = ?, amount = ?, type = ?, notes = ?
        WHERE id = ?
    ''', (date, amount, p_type, notes, payment_id))
    conn.commit()
    
    row = conn.execute("SELECT * FROM loan_payments WHERE id = ?", (payment_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))

@app.route('/api/loans/<loan_id>/import_custom_csv', methods=['POST'])
def import_custom_loan_csv(loan_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
        
    conn = get_db_connection()
    loan = conn.execute("SELECT * FROM loans WHERE id = ? AND user_id = ?", (loan_id, session['user_id'])).fetchone()
    if not loan:
        conn.close()
        return jsonify({"errore": _("Loan not found or unauthorized")}), 404
        
    if 'file' not in request.files:
        conn.close()
        return jsonify({"errore": _("No file uploaded")}), 400

    file = request.files['file']
    mapping_str = request.form.get('mapping')
    if not mapping_str:
        conn.close()
        return jsonify({"errore": _("Missing column mapping")}), 400
        
    try:
        mapping = json.loads(mapping_str)
    except json.JSONDecodeError:
        conn.close()
        return jsonify({"errore": _("Invalid mapping format")}), 400

    raw_content = file.stream.read()
    try:
        content = raw_content.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw_content.decode("latin1")
    
    lines = [line for line in content.splitlines() if line.strip()]
    if not lines:
        conn.close()
        return jsonify({"errore": _("The uploaded file is empty.")}), 400
        
    header_line = lines[0]
    delimiter = ';' if header_line.count(';') >= header_line.count(',') else ','
    
    try:
        stream = StringIO('\n'.join(lines), newline=None)
        csv_reader = csv.DictReader(stream, delimiter=delimiter)
        import random
        imported = 0
        skipped = 0
        
        for row in csv_reader:
            col_date = mapping.get('date')
            col_amount = mapping.get('amount')
            col_type = mapping.get('type')
            col_notes = mapping.get('notes')
            
            if not col_date or not col_amount:
                continue
                
            date_val = (row.get(col_date) or '').strip()
            if not date_val:
                continue
                
            date_op = ""
            date_str_clean = date_val.replace('T', ' ').split(' ')[0]
            for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%m/%d/%Y'):
                try:
                    date_op = datetime.strptime(date_str_clean, fmt).strftime('%Y-%m-%d')
                    break
                except ValueError:
                    pass
            if not date_op:
                continue
                
            val_str = str(row.get(col_amount, '0')).replace('€', '').replace('$', '').replace('+', '').replace(' ', '').strip()
            if not val_str:
                val_str = '0'
            if ',' in val_str and '.' in val_str:
                if val_str.rfind(',') > val_str.rfind('.'):
                    val_str = val_str.replace('.', '').replace(',', '.')
                else:
                    val_str = val_str.replace(',', '')
            else:
                val_str = val_str.replace(',', '.')
                
            try:
                amount = float(val_str)
            except ValueError:
                continue
                
            if amount <= 0:
                continue
                
            p_type = 'regular'
            if col_type:
                raw_type = (row.get(col_type) or '').strip().lower()
                if 'extra' in raw_type or 'rimb' in raw_type or 'straordinari' in raw_type:
                    p_type = 'extra'
                elif 'rate_change' in raw_type or 'tasso' in raw_type or 'tan' in raw_type or 'tass' in raw_type:
                    p_type = 'rate_change'
                elif 'regular' in raw_type or 'rata' in raw_type:
                    p_type = 'regular'
                    
            notes = ''
            if col_notes:
                notes = (row.get(col_notes) or '').strip()
                
            duplicato = conn.execute('''
                SELECT id FROM loan_payments
                WHERE loan_id = ? AND date = ? AND type = ? AND amount = ?
            ''', (loan_id, date_op, p_type, amount)).fetchone()
            
            if duplicato:
                skipped += 1
                continue
                
            payment_id = f"pay-{int(time.time() * 1000)}-{random.randint(1000, 9999)}"
            conn.execute('''
                INSERT INTO loan_payments (id, loan_id, date, amount, type, notes)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (payment_id, loan_id, date_op, amount, p_type, notes))
            imported += 1
            
        conn.commit()
        return jsonify({"messaggio": _("Import completed: %(imported)d payments imported, %(skipped)d skipped as duplicates.", imported=imported, skipped=skipped)})
    except Exception as e:
        print(f"Error in import_custom_loan_csv: {e}")
        return jsonify({"errore": f"Errore durante l'importazione: {str(e)}"}), 500
    finally:
        conn.close()

@app.route('/api/loans/parse_statement_pdf', methods=['POST'])
def parse_statement_pdf():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401

    if 'file' not in request.files:
        return jsonify({"errore": "No file uploaded"}), 400

    pdf_file = request.files['file']
    if not pdf_file.filename.lower().endswith('.pdf'):
        return jsonify({"errore": "File must be a PDF"}), 400

    try:
        import PyPDF2
        reader = PyPDF2.PdfReader(pdf_file)
        text = ""
        for page in reader.pages:
            t = page.extract_text()
            if t:
                text += t + "\n"

        if not text.strip():
            return jsonify({"errore": "Could not extract text from PDF (it might be an image/scanned PDF)"}), 400

        def run_statement_regex_fallback():
            import re
            transactions = []
            lines = text.split('\n')
            for line in lines:
                date_match = re.search(r'(\d{2})[/\.-](\d{2})[/\.-](\d{4})', line)
                money_matches = re.findall(MONEY_PATTERN, line)
                if date_match and money_matches:
                    day, month, year = date_match.groups()
                    iso_date = f"{year}-{month}-{day}"
                    for m in money_matches:
                        val = parse_price(m)
                        if val > 0:
                            transactions.append({
                                "date": iso_date,
                                "amount": val,
                                "type": "regular",
                                "notes": f"Rilevato: {line.strip()[:40]}"
                            })
                            break
            return jsonify({"transactions": transactions, "method": "regex_fallback"})

        if not get_available_ai_providers():
            return run_statement_regex_fallback()

        prompt = (
            "Sei un assistente contabile esperto. Analizza il seguente testo estratto da un "
            "estratto conto / documento finanziario di un intermediario di prestiti/finanziamenti.\n"
            "Trova tutte le transazioni di rimborso del debito (rate mensili pagate, pagamenti di addebito SDD, "
            "o eventuali rimborsi anticipati/straordinari).\n\n"
            "Restituisci esclusivamente un array JSON valido con oggetti strutturati in questo modo (non aggiungere markdown o altro testo prima o dopo):\n"
            "[\n"
            "  {\n"
            "    \"date\": \"YYYY-MM-DD\",\n"
            "    \"amount\": float,\n"
            "    \"type\": \"regular\" o \"extra\",\n"
            "    \"notes\": \"descrizione breve (es. Rata Prestito, Rimborso Straordinario)\"\n"
            "  }\n"
            "]\n\n"
            "Note per il parsing:\n"
            "- Il campo 'type' deve essere 'regular' per le rate periodiche ordinarie e 'extra' per pagamenti straordinari/rimborsi parziali.\n"
            "- Converti le date nel formato YYYY-MM-DD.\n"
            "- L'importo deve essere un valore numerico positivo (float).\n\n"
            f"Testo estratto:\n{text}"
        )

        user_id = session.get('user_id')
        res = execute_ai_completion(prompt, user_id=user_id, json_mode=True)
        if not res['success']:
            print(f"AI completion error in parse_statement_pdf: {res.get('error')}. Falling back to regex.")
            return run_statement_regex_fallback()

        resp_text = strip_markdown_fences(res['text'])
        try:
            import json
            transactions = json.loads(resp_text.strip())
            if isinstance(transactions, dict):
                # In modalita' JSON alcuni modelli racchiudono l'elenco in un oggetto
                transactions = next(v for v in transactions.values() if isinstance(v, list))
            return jsonify({
                "transactions": transactions,
                "method": res.get('provider') or "ai",
                "model": res.get('model')
            })
        except Exception as json_err:
            print(f"JSON parsing error from AI in parse_statement_pdf: {json_err}. Falling back to regex.")
            return run_statement_regex_fallback()

    except Exception as e:
        print(f"Error in parse_statement_pdf: {e}")
        return jsonify({"errore": f"Errore durante l'elaborazione del PDF: {str(e)}"}), 500



# ═══════════════════════════════════════════════════════════════════════════════
# STIPENDI API
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/salary_groups', methods=['GET', 'POST'])
def salary_groups_route():
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    if request.method == 'POST':
        data = request.json
        name = (data.get('name') or '').strip()
        if not name:
            conn.close()
            return jsonify({"errore": "Nome gruppo mancante"}), 400
        cur = conn.execute("INSERT INTO salary_groups (name, user_id) VALUES (?, ?)", (name, session['user_id']))
        conn.commit()
        row = conn.execute("SELECT * FROM salary_groups WHERE id = ?", (cur.lastrowid,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201
    rows = conn.execute("SELECT * FROM salary_groups WHERE user_id = ? ORDER BY name", (session['user_id'],)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/salary_groups/<int:group_id>', methods=['PUT', 'DELETE'])
def salary_group_detail(group_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    g = conn.execute("SELECT id FROM salary_groups WHERE id = ? AND user_id = ?", (group_id, session['user_id'])).fetchone()
    if not g:
        conn.close()
        return jsonify({"errore": "Gruppo non trovato"}), 404
    if request.method == 'DELETE':
        conn.execute("DELETE FROM salary_events WHERE salary_group_id = ?", (group_id,))
        conn.execute("DELETE FROM salary_groups WHERE id = ?", (group_id,))
        conn.commit()
        conn.close()
        return jsonify({"ok": True})
    data = request.json
    conn.execute("UPDATE salary_groups SET name = ? WHERE id = ?", (data.get('name','').strip(), group_id))
    conn.commit()
    row = conn.execute("SELECT * FROM salary_groups WHERE id = ?", (group_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))

@app.route('/api/salary_groups/<int:group_id>/salaries', methods=['GET', 'POST'])
def salaries_route(group_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    g = conn.execute("SELECT id FROM salary_groups WHERE id = ? AND user_id = ?", (group_id, session['user_id'])).fetchone()
    if not g:
        conn.close()
        return jsonify({"errore": "Gruppo non trovato"}), 404
    if request.method == 'POST':
        data = request.json
        sid = f"sal-{int(time.time()*1000)}"
        conn.execute(
            """INSERT INTO salaries
               (id, salary_group_id, person_name, month, gross, net, notes,
                rimborso_spese, conguaglio_fiscale, premio_produzione_lordo,
                premio_produzione_netto, tfr_liquidato, tredicesima)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (sid, group_id,
             data.get('person_name',''), data.get('month',''),
             float(data.get('gross', 0)), float(data.get('net', 0)), data.get('notes',''),
             float(data.get('rimborso_spese', 0)), float(data.get('conguaglio_fiscale', 0)),
             float(data.get('premio_produzione_lordo', 0)), float(data.get('premio_produzione_netto', 0)),
             float(data.get('tfr_liquidato', 0)), int(bool(data.get('tredicesima', False)))
            )
        )
        conn.commit()
        row = conn.execute("SELECT * FROM salaries WHERE id = ?", (sid,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201
    rows = conn.execute("SELECT * FROM salaries WHERE salary_group_id = ? ORDER BY month DESC, person_name", (group_id,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/salaries/<salary_id>', methods=['PUT', 'DELETE'])
def salary_detail(salary_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    s = conn.execute("SELECT s.* FROM salaries s JOIN salary_groups g ON s.salary_group_id=g.id WHERE s.id=? AND g.user_id=?", (salary_id, session['user_id'])).fetchone()
    if not s:
        conn.close()
        return jsonify({"errore": "Busta paga non trovata"}), 404
    if request.method == 'DELETE':
        conn.execute("DELETE FROM salaries WHERE id = ?", (salary_id,))
        conn.commit()
        conn.close()
        return jsonify({"ok": True})
    data = request.json
    conn.execute(
        """UPDATE salaries SET person_name=?, month=?, gross=?, net=?, notes=?,
           rimborso_spese=?, conguaglio_fiscale=?, premio_produzione_lordo=?,
           premio_produzione_netto=?, tfr_liquidato=?, tredicesima=?
           WHERE id=?""",
        (data.get('person_name',''), data.get('month',''),
         float(data.get('gross', 0)), float(data.get('net', 0)), data.get('notes',''),
         float(data.get('rimborso_spese', 0)), float(data.get('conguaglio_fiscale', 0)),
         float(data.get('premio_produzione_lordo', 0)), float(data.get('premio_produzione_netto', 0)),
         float(data.get('tfr_liquidato', 0)), int(bool(data.get('tredicesima', False))),
         salary_id)
    )
    conn.commit()
    row = conn.execute("SELECT * FROM salaries WHERE id=?", (salary_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))

@app.route('/api/salaries/<salary_id>/items', methods=['GET', 'POST'])
def salary_items_route(salary_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    if request.method == 'POST':
        data = request.json
        iid = f"si-{int(time.time()*1000)}"
        conn.execute("INSERT INTO salary_items (id, salary_id, label, amount, item_type) VALUES (?,?,?,?,?)",
                     (iid, salary_id, data.get('label',''), float(data.get('amount',0)), data.get('item_type','deduction')))
        conn.commit()
        row = conn.execute("SELECT * FROM salary_items WHERE id=?", (iid,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201
    rows = conn.execute("SELECT * FROM salary_items WHERE salary_id=? ORDER BY item_type, label", (salary_id,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/salary_items/<item_id>', methods=['PUT', 'DELETE'])
def salary_item_detail(item_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    if request.method == 'DELETE':
        conn.execute("DELETE FROM salary_items WHERE id=?", (item_id,))
        conn.commit()
        conn.close()
        return jsonify({"ok": True})
    data = request.json
    conn.execute("UPDATE salary_items SET label=?, amount=?, item_type=? WHERE id=?",
                 (data.get('label',''), float(data.get('amount',0)), data.get('item_type','deduction'), item_id))
    conn.commit()
    row = conn.execute("SELECT * FROM salary_items WHERE id=?", (item_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))

@app.route('/api/salary_groups/<int:group_id>/events', methods=['GET', 'POST'])
def salary_group_events_route(group_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    g = conn.execute("SELECT id FROM salary_groups WHERE id = ? AND user_id = ?", (group_id, session['user_id'])).fetchone()
    if not g:
        conn.close()
        return jsonify({"errore": _("Group not found")}), 404
    if request.method == 'POST':
        data = request.json or {}
        title = (data.get('title') or '').strip()
        person_name = (data.get('person_name') or '').strip()
        event_date = (data.get('event_date') or '').strip()
        notes = (data.get('notes') or '').strip()
        if not title or not person_name or not event_date:
            conn.close()
            return jsonify({"errore": _("Missing required fields")}), 400
        eid = f"sevt-{int(time.time()*1000)}"
        conn.execute(
            "INSERT INTO salary_events (id, salary_group_id, person_name, event_date, title, notes) VALUES (?, ?, ?, ?, ?, ?)",
            (eid, group_id, person_name, event_date, title, notes)
        )
        conn.commit()
        row = conn.execute("SELECT * FROM salary_events WHERE id = ?", (eid,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201

    rows = conn.execute("SELECT * FROM salary_events WHERE salary_group_id = ? ORDER BY event_date DESC, id DESC", (group_id,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/salary_events/<event_id>', methods=['PUT', 'DELETE'])
def salary_event_detail(event_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    evt = conn.execute(
        "SELECT e.* FROM salary_events e JOIN salary_groups g ON e.salary_group_id = g.id WHERE e.id = ? AND g.user_id = ?",
        (event_id, session['user_id'])
    ).fetchone()
    if not evt:
        conn.close()
        return jsonify({"errore": _("Event not found")}), 404

    if request.method == 'DELETE':
        conn.execute("DELETE FROM salary_events WHERE id = ?", (event_id,))
        conn.commit()
        conn.close()
        return jsonify({"ok": True})

    data = request.json or {}
    title = (data.get('title') or '').strip()
    person_name = (data.get('person_name') or '').strip()
    event_date = (data.get('event_date') or '').strip()
    notes = (data.get('notes') or '').strip()
    if not title or not person_name or not event_date:
        conn.close()
        return jsonify({"errore": _("Missing required fields")}), 400

    conn.execute(
        "UPDATE salary_events SET person_name = ?, event_date = ?, title = ?, notes = ? WHERE id = ?",
        (person_name, event_date, title, notes, event_id)
    )
    conn.commit()
    row = conn.execute("SELECT * FROM salary_events WHERE id = ?", (event_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))

@app.route('/api/salaries/parse_pdf', methods=['POST'])
def parse_payroll_pdf():
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    if 'file' not in request.files:
        return jsonify({"errore": "Nessun file caricato"}), 400
    pdf_file = request.files['file']
    if not pdf_file.filename.lower().endswith('.pdf'):
        return jsonify({"errore": "Il file deve essere un PDF"}), 400
    try:
        import PyPDF2
        reader = PyPDF2.PdfReader(pdf_file)
        text = ""
        for page in reader.pages:
            t = page.extract_text()
            if t:
                text += t + "\n"
        if not text.strip():
            return jsonify({"errore": "Impossibile estrarre testo dal PDF"}), 400

        def clean_amount(s):
            if not s:
                return 0.0
            s = re.sub(r'[^\d\.,\-]', '', s)
            if not s:
                return 0.0
            is_negative = False
            if s.endswith('-'):
                is_negative = True
                s = s[:-1]
            elif s.startswith('-'):
                is_negative = True
                s = s[1:]
            
            if ',' in s and '.' in s:
                if s.rfind(',') > s.rfind('.'):
                    s = s.replace('.', '').replace(',', '.')
                else:
                    s = s.replace(',', '')
            elif ',' in s:
                s = s.replace(',', '.')
            
            try:
                val = float(s)
                return -val if is_negative else val
            except ValueError:
                return 0.0

        import datetime
        month_tags_raw = request.form.get('month_tags', 'competenza, periodo, mese, cedolino, mensilità, retribuzione')
        person_tags_raw = request.form.get('person_tags', 'dipendente, lavoratore, collaboratore, cognome e nome, nome e cognome, nominativo, anagrafica dipendente')
        gross_tags_raw = request.form.get('gross_tags', 'totale competenze, lordo mensile, totale lordo, retribuzione lorda, lordo, imponibile fiscale, imponibile inps, imponibile previdenziale, imponibile')
        net_tags_raw = request.form.get('net_tags', 'netto in busta, netto da pagare, netto a pagare, totale netto, netto cedolino, netto dovuto, netto spettante, totale a pagare, netto')

        month_tags = [t.strip().lower() for t in month_tags_raw.split(',') if t.strip()]
        person_tags = [t.strip().lower() for t in person_tags_raw.split(',') if t.strip()]
        gross_tags = [t.strip().lower() for t in gross_tags_raw.split(',') if t.strip()]
        net_tags = [t.strip().lower() for t in net_tags_raw.split(',') if t.strip()]

        month_escaped = '|'.join(re.escape(t) for t in month_tags) if month_tags else 'competenza|periodo|mese|cedolino|mensilità|retribuzione'
        person_escaped = '|'.join(re.escape(t) for t in person_tags) if person_tags else 'dipendente|lavoratore|collaboratore|cognome\\s*e\\s*nome|nome\\s*e\\s*cognome|nominativo|anagrafica\\s+dipendente'
        gross_escaped = '|'.join(re.escape(t) for t in gross_tags) if gross_tags else 'totale\\s+competenze|lordo\\s+mensile|totale\\s+lordo|retribuzione\\s+lorda|lordo|imponibile\\s+fiscale|imponibile\\s+inps|imponibile\\s+previdenziale|imponibile'
        net_escaped = '|'.join(re.escape(t) for t in net_tags) if net_tags else 'netto\\s+in\\s+busta|netto\\s+da\\s+pagare|netto\\s+a\\s+pagare|totale\\s+netto|netto\\s+cedolino|netto\\s+dovuto|netto\\s+spettante|totale\\s+a\\s+pagare|netto'

        def find_money_in_line(line_str):
            matches = re.findall(r'\b\d[\d\.,]*\b', line_str)
            vals = []
            for m in matches:
                if ',' in m or '.' in m:
                    val = clean_amount(m)
                    if val > 0:
                        vals.append(val)
            return vals

        month = None
        months_it = {
            'gennaio': '01', 'febbraio': '02', 'marzo': '03', 'aprile': '04',
            'maggio': '05', 'giugno': '06', 'luglio': '07', 'agosto': '08',
            'settembre': '09', 'ottobre': '10', 'novembre': '11', 'dicembre': '12',
            'gen': '01', 'feb': '02', 'mar': '03', 'apr': '04', 'mag': '05', 'giu': '06',
            'lug': '07', 'ago': '08', 'set': '09', 'ott': '10', 'nov': '11', 'dic': '12'
        }

        # 1. Month detection (robust line-by-line)
        lines = text.split('\n')
        for line in lines:
            for m_it, m_num in months_it.items():
                if re.search(r'\b' + m_it + r'\b', line, re.I):
                    m_year = re.search(r'\b(20\d{2})\b', line)
                    if m_year:
                        month = f"{m_year.group(1)}-{m_num}"
                        break
            if month:
                break

        # Fallback patterns for month
        if not month:
            m_date_numeric = re.search(r'\b(0[1-9]|1[0-2])[\/-](20\d{2})\b', text)
            if m_date_numeric:
                month = f"{m_date_numeric.group(2)}-{m_date_numeric.group(1)}"

        if not month:
            m_date_iso = re.search(r'\b(20\d{2})[\/-](0[1-9]|1[0-2])\b', text)
            if m_date_iso:
                month = f"{m_date_iso.group(1)}-{m_date_iso.group(2)}"

        if not month:
            month = datetime.date.today().strftime("%Y-%m")

        # 2. Employee/Person detection
        person_name = ""
        person_line_idx = -1
        for idx, line in enumerate(lines):
            line_lower = line.lower()
            if any(t in line_lower for t in person_tags):
                parts = re.split(r'[:\-]', line)
                if len(parts) > 1:
                    cand = parts[1].strip()
                    cand_cleaned = re.sub(r'[^A-Za-zÀ-ÿ\s]', '', cand).strip()
                    if len(cand_cleaned) > 3:
                        person_name = cand_cleaned
                        person_line_idx = idx
                        break

        # Fallback: scan for ID + Uppercase words (e.g. "65 CORRENTE MATTIA")
        if not person_name:
            for idx, line in enumerate(lines):
                line_clean = line.strip()
                m = re.match(r'^(\d+)\s+([A-Z\s\-]{3,35})$', line_clean)
                if m:
                    emp_id = m.group(1)
                    emp_name = m.group(2).strip()
                    if len(emp_id) != 5: # Skip zip codes
                        if not any(w in emp_name for w in ["MINIMO", "IMPORTO", "DIPENDENTE", "RETRIBUZIONE", "PAGINA", "LIVELLO"]):
                            person_name = emp_name
                            person_line_idx = idx
                            break

        # 3. Gross detection
        gross = 0.0
        for idx, line in enumerate(lines):
            line_lower = line.lower()
            if any(t in line_lower for t in gross_tags):
                # Check same line
                vals = find_money_in_line(line)
                if vals:
                    gross = vals[-1]
                    break
                # Check line above
                if idx > 0:
                    vals = find_money_in_line(lines[idx-1])
                    if vals:
                        gross = vals[-1]
                        break
                # Check line below
                if idx < len(lines) - 1:
                    vals = find_money_in_line(lines[idx+1])
                    if vals:
                        gross = vals[-1]
                        break

        # 4. Net detection
        net = 0.0
        for idx, line in enumerate(lines):
            line_lower = line.lower()
            if any(t in line_lower for t in net_tags):
                # Check same line
                vals = find_money_in_line(line)
                if vals:
                    net = vals[-1]
                    break
                # Check line above
                if idx > 0:
                    vals = find_money_in_line(lines[idx-1])
                    if vals:
                        net = vals[-1]
                        break
                # Check line below
                if idx < len(lines) - 1:
                    vals = find_money_in_line(lines[idx+1])
                    if vals:
                        net = vals[-1]
                        break

        # Fallback A for Net: Search near employee name (since Net is often near name in header boxes)
        if net == 0.0 and person_line_idx != -1:
            for check_idx in [person_line_idx+1, person_line_idx+2, person_line_idx, person_line_idx-1]:
                if 0 <= check_idx < len(lines):
                    vals = find_money_in_line(lines[check_idx])
                    vals = [v for v in vals if 500.0 <= v <= 10000.0 and v != gross]
                    if vals:
                        net = vals[-1]
                        break

        # Fallback B for Net: Search near IBAN/Bank line
        if net == 0.0:
            for idx, line in enumerate(lines):
                if re.search(r'\bIT\d{2}[A-Z\d\s\/-]{10,}\b', line, re.I):
                    net_candidates = []
                    for check_idx in range(max(0, idx-2), min(len(lines), idx+3)):
                        vals = find_money_in_line(lines[check_idx])
                        vals = [v for v in vals if v != gross]
                        if vals:
                            net_candidates.extend(vals)
                    if net_candidates:
                        net = net_candidates[-1]
                        break

        items = []
        item_keywords = [
            {"label": "Assegno Unico", "pattern": r'\b(?:assegno\s+unico|assegni\s+familiari)\b', "type": "bonus"},
            {"label": "Rimborso Spese", "pattern": r'\b(?:rimborso\s+spese|rimborsi|piè\s+di\s+lista)\b', "type": "allowance"},
            {"label": "Superminimo", "pattern": r'\b(?:superminimo)\b', "type": "bonus"},
            {"label": "Tredicesima", "pattern": r'\b(?:tredicesima|13ma|13ª)\b', "type": "bonus"},
            {"label": "Quattordicesima", "pattern": r'\b(?:quattordicesima|14ma|14ª)\b', "type": "bonus"},
            {"label": "Trattenuta Sindacale", "pattern": r'\b(?:sindacato|sindacale|trattenuta\s+sind)\b', "type": "deduction"},
            {"label": "Addizionale Regionale", "pattern": r'\b(?:addizionale\s+regionale|addiz\s+reg)\b', "type": "deduction"},
            {"label": "Addizionale Comunale", "pattern": r'\b(?:addizionale\s+comunale|addiz\s+com)\b', "type": "deduction"},
            {"label": "IRPEF", "pattern": r'\b(?:irpef|ritenuta\s+irpef|imposta\s+irpef)\b', "type": "deduction"},
            {"label": "INPS", "pattern": r'\b(?:contributi\s+inps|inps|ritenuta\s+previdenziale)\b', "type": "deduction"},
        ]

        for line in text.split('\n'):
            line_clean = line.strip()
            for kw in item_keywords:
                if re.search(kw["pattern"], line_clean, re.I):
                    m_amt = re.search(r'([-\d\.,]+)\s*$', line_clean)
                    if not m_amt:
                        amounts = re.findall(r'(\d+[\.,]\d{2}(?:-)?)\b', line_clean)
                        if amounts:
                            m_amt_val = amounts[-1]
                        else:
                            m_amt_val = None
                    else:
                        m_amt_val = m_amt.group(1)
                    
                    if m_amt_val:
                        amt = abs(clean_amount(m_amt_val))
                        if amt > 0:
                            if not any(i["label"] == kw["label"] and i["amount"] == amt for i in items):
                                items.append({
                                    "label": kw["label"],
                                    "amount": amt,
                                    "item_type": kw["type"]
                                })

        return jsonify({
            "type": "payslip",
            "salaries": [{
                "month": month,
                "person_name": person_name,
                "gross": gross,
                "net": net,
                "items": items,
                "notes": "Rilevato tramite estrazione testo"
            }],
            "method": "rules"
        })
    except Exception as e:
        return jsonify({"errore": str(e)}), 500

# ═══════════════════════════════════════════════════════════════════════════════
# FONDO PENSIONE API
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/pension_fund_groups', methods=['GET', 'POST'])
def pension_fund_groups_route():
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    if request.method == 'POST':
        data = request.json
        name = (data.get('name') or '').strip()
        if not name:
            conn.close()
            return jsonify({"errore": "Nome mancante"}), 400
        cur = conn.execute("INSERT INTO pension_fund_groups (name, user_id) VALUES (?,?)", (name, session['user_id']))
        conn.commit()
        row = conn.execute("SELECT * FROM pension_fund_groups WHERE id=?", (cur.lastrowid,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201
    rows = conn.execute("SELECT * FROM pension_fund_groups WHERE user_id=? ORDER BY name", (session['user_id'],)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/pension_fund_groups/<int:group_id>', methods=['PUT', 'DELETE'])
def pension_fund_group_detail(group_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    g = conn.execute("SELECT id FROM pension_fund_groups WHERE id=? AND user_id=?", (group_id, session['user_id'])).fetchone()
    if not g:
        conn.close()
        return jsonify({"errore": "Gruppo non trovato"}), 404
    if request.method == 'DELETE':
        conn.execute("DELETE FROM pension_fund_groups WHERE id=?", (group_id,))
        conn.commit()
        conn.close()
        return jsonify({"ok": True})
    data = request.json
    conn.execute("UPDATE pension_fund_groups SET name=? WHERE id=?", (data.get('name','').strip(), group_id))
    conn.commit()
    row = conn.execute("SELECT * FROM pension_fund_groups WHERE id=?", (group_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))

@app.route('/api/scraped_funds', methods=['GET'])
def get_scraped_funds():
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    json_path = os.path.join(app.root_path, 'scraping', 'fondi_pensione.json')
    if os.path.exists(json_path):
        try:
            with open(json_path, 'r', encoding='utf-8') as f:
                return jsonify(json.load(f))
        except Exception as e:
            return jsonify({"errore": str(e)}), 500
    return jsonify([])

@app.route('/api/pension_fund_groups/<int:group_id>/funds', methods=['GET', 'POST'])
def pension_funds_route(group_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    g = conn.execute("SELECT id FROM pension_fund_groups WHERE id=? AND user_id=?", (group_id, session['user_id'])).fetchone()
    if not g:
        conn.close()
        return jsonify({"errore": "Gruppo non trovato"}), 404
    if request.method == 'POST':
        data = request.json
        fid = f"pf-{int(time.time()*1000)}"
        conn.execute("INSERT INTO pension_funds (id, pension_fund_group_id, name, provider, fund_type, notes) VALUES (?,?,?,?,?,?)",
                     (fid, group_id, data.get('name',''), data.get('provider',''), data.get('fund_type','category'), data.get('notes','')))
        # Create compartments
        compartments_data = data.get('compartments', [])
        if compartments_data:
            for idx, c_info in enumerate(compartments_data):
                cid = f"pfc-{int(time.time()*1000) + idx}"
                c_name = c_info.get('name', 'Default')
                c_link = c_info.get('investing_link', '').strip()
                conn.execute("INSERT INTO pension_fund_compartments (id, fund_id, name, investing_link, start_date) VALUES (?, ?, ?, ?, NULL)",
                             (cid, fid, c_name, c_link or None))
                if c_link:
                    threading.Thread(target=scrape_and_save_prices, args=(cid, c_link)).start()
            conn.commit()
            
            row = conn.execute("SELECT * FROM pension_funds WHERE id=?", (fid,)).fetchone()
            fund_dict = dict(row)
            first_comp = conn.execute("SELECT * FROM pension_fund_compartments WHERE fund_id=?", (fid,)).fetchone()
            fund_dict['investing_link'] = first_comp['investing_link'] if first_comp else None
            fund_dict['compartments'] = [dict(c) for c in conn.execute("SELECT * FROM pension_fund_compartments WHERE fund_id=?", (fid,)).fetchall()]
            conn.close()
            return jsonify(fund_dict), 201
            
        cid = f"pfc-{int(time.time()*1000)}"
        investing_link = data.get('investing_link', '').strip()
        c_name = data.get('compartment_name') or data.get('name', 'Default')
        conn.execute("INSERT INTO pension_fund_compartments (id, fund_id, name, investing_link, start_date) VALUES (?, ?, ?, ?, NULL)",
                     (cid, fid, c_name, investing_link or None))
        conn.commit()
        
        # Trigger scraping in a background thread so the user request doesn't hang
        if investing_link:
            threading.Thread(target=scrape_and_save_prices, args=(cid, investing_link)).start()
            
        row = conn.execute("SELECT * FROM pension_funds WHERE id=?", (fid,)).fetchone()
        fund_dict = dict(row)
        fund_dict['investing_link'] = investing_link
        fund_dict['compartments'] = [dict(conn.execute("SELECT * FROM pension_fund_compartments WHERE id=?", (cid,)).fetchone())]
        conn.close()
        return jsonify(fund_dict), 201
        
    rows = conn.execute("SELECT * FROM pension_funds WHERE pension_fund_group_id=? ORDER BY name", (group_id,)).fetchall()
    res = []
    for r in rows:
        fund_dict = dict(r)
        comps = conn.execute("SELECT * FROM pension_fund_compartments WHERE fund_id=? ORDER BY start_date ASC", (r['id'],)).fetchall()
        default_comp = next((c for c in comps if c['start_date'] is None), None)
        fund_dict['investing_link'] = default_comp['investing_link'] if default_comp else None
        fund_dict['compartments'] = [dict(c) for c in comps]
        res.append(fund_dict)
    conn.close()
    return jsonify(res)

@app.route('/api/pension_funds/<fund_id>', methods=['PUT', 'DELETE'])
def pension_fund_detail(fund_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    f = conn.execute("SELECT pf.* FROM pension_funds pf JOIN pension_fund_groups pg ON pf.pension_fund_group_id=pg.id WHERE pf.id=? AND pg.user_id=?", (fund_id, session['user_id'])).fetchone()
    if not f:
        conn.close()
        return jsonify({"errore": "Fondo non trovato"}), 404
    if request.method == 'DELETE':
        conn.execute("DELETE FROM pension_funds WHERE id=?", (fund_id,))
        conn.commit()
        conn.close()
        return jsonify({"ok": True})
    data = request.json
    conn.execute("UPDATE pension_funds SET name=?, provider=?, fund_type=?, notes=? WHERE id=?",
                 (data.get('name',''), data.get('provider',''), data.get('fund_type','category'), data.get('notes',''), fund_id))
    
    # Update default compartment link
    investing_link = data.get('investing_link', '').strip()
    default_comp = conn.execute("SELECT * FROM pension_fund_compartments WHERE fund_id=? AND start_date IS NULL", (fund_id,)).fetchone()
    if default_comp:
        conn.execute("UPDATE pension_fund_compartments SET name=?, investing_link=? WHERE id=?", (data.get('name',''), investing_link or None, default_comp['id']))
        # Trigger scraping if link changed or was added
        if investing_link and investing_link != default_comp['investing_link']:
            threading.Thread(target=scrape_and_save_prices, args=(default_comp['id'], investing_link)).start()
    else:
        # Create if missing
        cid = f"pfc-{int(time.time()*1000)}"
        conn.execute("INSERT INTO pension_fund_compartments (id, fund_id, name, investing_link, start_date) VALUES (?, ?, ?, ?, NULL)",
                     (cid, fund_id, data.get('name', 'Default'), investing_link or None))
        if investing_link:
            threading.Thread(target=scrape_and_save_prices, args=(cid, investing_link)).start()
            
    conn.commit()
    row = conn.execute("SELECT * FROM pension_funds WHERE id=?", (fund_id,)).fetchone()
    fund_dict = dict(row)
    comps = conn.execute("SELECT * FROM pension_fund_compartments WHERE fund_id=? ORDER BY start_date ASC", (fund_id,)).fetchall()
    default_comp = next((c for c in comps if c['start_date'] is None), None)
    fund_dict['investing_link'] = default_comp['investing_link'] if default_comp else None
    fund_dict['compartments'] = [dict(c) for c in comps]
    conn.close()
    return jsonify(fund_dict)

@app.route('/api/pension_funds/<fund_id>/contributions', methods=['GET', 'POST'])
def pension_contributions_route(fund_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    if request.method == 'POST':
        data = request.json
        cid = f"pc-{int(time.time()*1000)}"
        tfr = float(data.get('tfr', 0))
        wc  = float(data.get('worker_contrib', 0))
        ec  = float(data.get('employer_contrib', 0))
        tv  = float(data.get('total_value', tfr + wc + ec))
        nq  = float(data.get('numero_quote', 0))
        vq  = float(data.get('valore_quota', 0))
        spese = float(data.get('spese', 0))
        conn.execute("""INSERT INTO pension_contributions 
                       (id, fund_id, month, tfr, worker_contrib, employer_contrib, total_value, notes, numero_quote, valore_quota, spese) 
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                     (cid, fund_id, data.get('month',''), tfr, wc, ec, tv, data.get('notes',''), nq, vq, spese))
        conn.commit()
        row = conn.execute("SELECT * FROM pension_contributions WHERE id=?", (cid,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201
    rows = conn.execute("SELECT * FROM pension_contributions WHERE fund_id=? ORDER BY month DESC", (fund_id,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/pension_contributions/<contrib_id>', methods=['PUT', 'DELETE'])
def pension_contribution_detail(contrib_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    if request.method == 'DELETE':
        conn.execute("DELETE FROM pension_contributions WHERE id=?", (contrib_id,))
        conn.commit()
        conn.close()
        return jsonify({"ok": True})
    data = request.json
    tfr = float(data.get('tfr', 0))
    wc  = float(data.get('worker_contrib', 0))
    ec  = float(data.get('employer_contrib', 0))
    tv  = float(data.get('total_value', tfr + wc + ec))
    nq  = float(data.get('numero_quote', 0))
    vq  = float(data.get('valore_quota', 0))
    spese = float(data.get('spese', 0))
    conn.execute("""UPDATE pension_contributions 
                   SET month=?, tfr=?, worker_contrib=?, employer_contrib=?, total_value=?, notes=?, numero_quote=?, valore_quota=?, spese=? 
                   WHERE id=?""",
                 (data.get('month',''), tfr, wc, ec, tv, data.get('notes',''), nq, vq, spese, contrib_id))
    conn.commit()
    row = conn.execute("SELECT * FROM pension_contributions WHERE id=?", (contrib_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))

@app.route('/api/pension_funds/<fund_id>/compartments', methods=['GET', 'POST'])
def pension_fund_compartments_route(fund_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    f = conn.execute("SELECT pf.* FROM pension_funds pf JOIN pension_fund_groups pg ON pf.pension_fund_group_id=pg.id WHERE pf.id=? AND pg.user_id=?", (fund_id, session['user_id'])).fetchone()
    if not f:
        conn.close()
        return jsonify({"errore": "Fondo non trovato"}), 404
    
    if request.method == 'POST':
        data = request.json
        cid = f"pfc-{int(time.time()*1000)}"
        name = data.get('name', '').strip()
        link = data.get('investing_link', '').strip()
        start_date = data.get('start_date', '').strip() or None
        
        conn.execute("INSERT INTO pension_fund_compartments (id, fund_id, name, investing_link, start_date) VALUES (?, ?, ?, ?, ?)",
                     (cid, fund_id, name, link, start_date))
        conn.commit()
        if link:
            threading.Thread(target=scrape_and_save_prices, args=(cid, link)).start()
        row = conn.execute("SELECT * FROM pension_fund_compartments WHERE id=?", (cid,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201

    rows = conn.execute("SELECT * FROM pension_fund_compartments WHERE fund_id=? ORDER BY start_date ASC", (fund_id,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route('/api/pension_compartments/<comp_id>', methods=['PUT', 'DELETE'])
def pension_compartment_detail(comp_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    # verify ownership
    comp = conn.execute("""
        SELECT pc.* FROM pension_fund_compartments pc
        JOIN pension_funds pf ON pc.fund_id=pf.id
        JOIN pension_fund_groups pg ON pf.pension_fund_group_id=pg.id
        WHERE pc.id=? AND pg.user_id=?
    """, (comp_id, session['user_id'])).fetchone()
    if not comp:
        conn.close()
        return jsonify({"errore": "Comparto non trovato"}), 404
    
    if request.method == 'DELETE':
        if comp['start_date'] is None:
            conn.close()
            return jsonify({"errore": "Non puoi eliminare il comparto principale"}), 400
        conn.execute("DELETE FROM pension_fund_compartments WHERE id=?", (comp_id,))
        conn.commit()
        conn.close()
        return jsonify({"ok": True})
        
    data = request.json
    name = data.get('name', '').strip()
    link = data.get('investing_link', '').strip()
    
    if comp['start_date'] is None:
        conn.execute("UPDATE pension_fund_compartments SET name=?, investing_link=? WHERE id=?",
                     (name, link, comp_id))
    else:
        start_date = data.get('start_date', '').strip() or None
        conn.execute("UPDATE pension_fund_compartments SET name=?, investing_link=?, start_date=? WHERE id=?",
                     (name, link, start_date, comp_id))
                     
    conn.commit()
    
    # Scrape if link changed
    if link and link != comp['investing_link']:
        threading.Thread(target=scrape_and_save_prices, args=(comp_id, link)).start()
        
    row = conn.execute("SELECT * FROM pension_fund_compartments WHERE id=?", (comp_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))


@app.route('/api/pension_funds/<fund_id>/valuation_data')
def pension_fund_valuation_data(fund_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    
    conn = get_db_connection()
    # verify ownership
    f = conn.execute("SELECT pf.* FROM pension_funds pf JOIN pension_fund_groups pg ON pf.pension_fund_group_id=pg.id WHERE pf.id=? AND pg.user_id=?", (fund_id, session['user_id'])).fetchone()
    if not f:
        conn.close()
        return jsonify({"errore": "Fondo non trovato"}), 404

    history = get_pension_fund_history(conn, fund_id)
    conn.close()
    return jsonify(history)

@app.route('/api/pension_funds/<fund_id>/update_historical_data', methods=['POST'])
def force_update_pension_fund_prices(fund_id):
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    conn = get_db_connection()
    f = conn.execute("SELECT pf.* FROM pension_funds pf JOIN pension_fund_groups pg ON pf.pension_fund_group_id=pg.id WHERE pf.id=? AND pg.user_id=?", (fund_id, session['user_id'])).fetchone()
    if not f:
        conn.close()
        return jsonify({"errore": "Fondo non trovato"}), 404
        
    comps = conn.execute("SELECT id, name, investing_link FROM pension_fund_compartments WHERE fund_id=?", (fund_id,)).fetchall()
    
    updated_comps = 0
    errors = []
    for comp in comps:
        if comp['investing_link']:
            try:
                success = scrape_and_save_prices(comp['id'], comp['investing_link'])
                if success:
                    updated_comps += 1
                else:
                    errors.append(f"Impossibile scaricare i dati per {comp['name']}. Verifica il link.")
            except Exception as e:
                errors.append(f"Errore durante l'aggiornamento di {comp['name']}: {str(e)}")
    
    conn.close()
    if errors and updated_comps == 0:
        return jsonify({"ok": False, "errore": "; ".join(errors)}), 400
        
    return jsonify({
        "ok": True, 
        "updated_compartments": updated_comps,
        "warnings": errors if errors else None
    })

@app.route('/api/pension_funds/parse_pdf', methods=['POST'])
def parse_pension_pdf():
    if 'user_id' not in session:
        return jsonify({"errore": "Non autenticato"}), 401
    if 'file' not in request.files:
        return jsonify({"errore": "Nessun file caricato"}), 400
    pdf_file = request.files['file']
    if not pdf_file.filename.lower().endswith('.pdf'):
        return jsonify({"errore": "Il file deve essere un PDF"}), 400
    try:
        import PyPDF2
        reader = PyPDF2.PdfReader(pdf_file)
        text = ""
        for page in reader.pages:
            t = page.extract_text()
            if t:
                text += t + "\n"
        if not text.strip():
            return jsonify({"errore": "Impossibile estrarre testo dal PDF (potrebbe essere una scansione o un file protetto)"}), 400

        def clean_float(val):
            if not val: return 0.0
            val = val.replace('.', '').replace(',', '.')
            try: return float(val)
            except: return 0.0

        def run_pension_pdf_regex_fallback(pdf_text):
            # Try statement pattern regex first (e.g. Cometa)
            pattern = r'\b(Contributo|Distribuzione|Switch\s+\w+)\b\s+([-\d\.,]+)\s+(\w+)\s+([-\d\.,]+)\s+([-\d\.,]+)\s+([-\d\.,]+)\s+([-\d\.,]+)\s+([-\d\.,]+)\s+([-\d\.,]+)\s+(\d{2}/\d{2}/\d{4})'
            matches = re.findall(pattern, pdf_text)
            
            if len(matches) > 0:
                contribs = []
                for m in matches:
                    op, tfr_str, comp, worker_str, employer_str, altro_str, nq, vq, spese, date_str = m
                    tfr = clean_float(tfr_str)
                    worker = clean_float(worker_str)
                    employer = clean_float(employer_str)
                    total = tfr + worker + employer
                    
                    day, month, year = date_str.split('/')
                    month_key = f"{year}-{month}"
                    
                    if tfr == 0.0 and worker == 0.0 and employer == 0.0:
                        continue
                        
                    contribs.append({
                        "month": month_key,
                        "tfr": tfr,
                        "worker_contrib": worker,
                        "employer_contrib": employer,
                        "total_value": total,
                        "notes": f"Rilevato da PDF: {op} ({comp})"
                    })
                
                contribs.sort(key=lambda x: x["month"], reverse=True)
                return jsonify({
                    "type": "statement",
                    "contributions": contribs,
                    "method": "regex"
                })
                
            # Single-payslip regex fallback
            import datetime
            t_tfr = 0.0
            wc = 0.0
            ec = 0.0
            month = datetime.date.today().strftime("%Y-%m")
            
            months_it = {
                'gennaio': '01', 'febbraio': '02', 'marzo': '03', 'aprile': '04',
                'maggio': '05', 'giugno': '06', 'luglio': '07', 'agosto': '08',
                'settembre': '09', 'ottobre': '10', 'novembre': '11', 'dicembre': '12'
            }
            for m_it, m_num in months_it.items():
                if re.search(r'\b' + m_it + r'\b', pdf_text, re.I):
                    m_year = re.search(r'\b(20\d{2})\b', pdf_text)
                    if m_year:
                        month = f"{m_year.group(1)}-{m_num}"
                        break
            
            for line in pdf_text.split('\n'):
                if re.search(r'\b(tfr|trattamento\s+fine\s+rapporto)\b', line, re.I):
                    m = re.search(MONEY_PATTERN, line)
                    if m:
                        t_tfr = parse_price(m.group(0))
                if re.search(r'\b(contrib\S*\s+dip\S*|lavoratore|aderente|c/dip\S*|quota\s+aderente)\b', line, re.I):
                    m = re.search(MONEY_PATTERN, line)
                    if m:
                        wc = parse_price(m.group(0))
                if re.search(r'\b(contrib\S*\s+az\S*|azienda|datore|c/az\S*|quota\s+datore)\b', line, re.I):
                    m = re.search(MONEY_PATTERN, line)
                    if m:
                        ec = parse_price(m.group(0))
                        
            return jsonify({
                "type": "payslip",
                "contributions": [{
                    "month": month,
                    "tfr": t_tfr,
                    "worker_contrib": wc,
                    "employer_contrib": ec,
                    "total_value": t_tfr + wc + ec,
                    "notes": "Rilevato tramite Regex (no API Key)"
                }],
                "method": "regex"
            })

        if not get_available_ai_providers():
            return run_pension_pdf_regex_fallback(text)

        prompt = (
            "Sei un esperto contabile italiano. Analizza il testo estratto da un documento che può essere una busta paga italiana o un estratto conto di un fondo pensione (es. Cometa, Fonchim, Fonte, Secondapensione, ecc.).\n"
            "Estrai tutti i contributi versati al fondo pensione (TFR, quota lavoratore/aderente, quota azienda/datore).\n"
            "Restituisci SOLO un oggetto JSON valido (senza markdown o altri blocchi di codice) con questa struttura:\n"
            "{\n"
            "  \"type\": \"payslip\" o \"statement\",\n"
            "  \"contributions\": [\n"
            "    {\n"
            "      \"month\": \"YYYY-MM\",\n"
            "      \"tfr\": float,\n"
            "      \"worker_contrib\": float,\n"
            "      \"employer_contrib\": float,\n"
            "      \"total_value\": float,\n"
            "      \"notes\": string\n"
            "    }\n"
            "  ]\n"
            "}\n"
            "Nota:\n"
            "- Il mese deve essere nel formato YYYY-MM.\n"
            "- Se un valore non è presente, impostalo a 0.0.\n"
            "- Se è una busta paga (payslip), di solito c'è un solo mese e un solo contributo.\n"
            "- Se è un estratto conto (statement), estrai la lista storica dei contributi mese per mese presenti nel documento.\n\n"
            f"Testo:\n{text}"
        )

        user_id = session.get('user_id')
        res = execute_ai_completion(prompt, user_id=user_id, json_mode=True)
        if not res['success']:
            print(f"AI completion error in parse_pension_pdf: {res.get('error')}. Falling back to regex.")
            return run_pension_pdf_regex_fallback(text)

        resp_text = strip_markdown_fences(res['text'])
        try:
            import json as json_mod
            result = json_mod.loads(resp_text)
            return jsonify({
                **result,
                "method": res.get('provider') or "ai",
                "model": res.get('model')
            })
        except Exception as json_err:
            print(f"JSON parsing error from AI in parse_pension_pdf: {json_err}. Falling back to regex.")
            return run_pension_pdf_regex_fallback(text)
    except Exception as e:
        print(f"Error in parse_pension_pdf: {e}")
        return jsonify({"errore": f"Errore durante l'elaborazione del PDF: {str(e)}"}), 500

@app.route('/api/extract_pdf_text', methods=['POST'])
def extract_pdf_text_route():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    if 'file' not in request.files:
        return jsonify({"errore": _("No file uploaded")}), 400
    pdf_file = request.files['file']
    if not pdf_file.filename.lower().endswith('.pdf'):
        return jsonify({"errore": _("The file must be a PDF")}), 400
    try:
        import PyPDF2
        reader = PyPDF2.PdfReader(pdf_file)
        text = ""
        for page in reader.pages:
            t = page.extract_text()
            if t:
                text += t + "\n"
        return jsonify({"text": text})
    except Exception as e:
        return jsonify({"errore": f"Errore nell'estrazione del testo: {str(e)}"}), 500

@app.route('/api/salaries/import_custom_csv', methods=['POST'])
def import_custom_salaries_csv():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    salary_group_id = request.args.get('salary_group_id')
    person_name_override = request.args.get('person_name')
    if not salary_group_id:
        return jsonify({"errore": "ID gruppo stipendi mancante"}), 400
        
    if 'file' not in request.files:
        return jsonify({"errore": _("No file uploaded")}), 400

    file = request.files['file']
    mapping_str = request.form.get('mapping')
    if not mapping_str:
        return jsonify({"errore": _("Missing column mapping")}), 400
        
    try:
        mapping = json.loads(mapping_str)
    except json.JSONDecodeError:
        return jsonify({"errore": _("Invalid mapping format")}), 400

    raw_content = file.stream.read()
    try: content = raw_content.decode("utf-8-sig")
    except UnicodeDecodeError: content = raw_content.decode("latin1")
    
    lines = [line for line in content.splitlines() if line.strip()]
    if not lines: return jsonify({"errore": _("The uploaded file is empty.")}), 400
        
    header_line = lines[0]
    delimiter = ';' if header_line.count(';') >= header_line.count(',') else ','
    
    conn = get_db_connection()
    try:
        stream = StringIO('\n'.join(lines), newline=None)
        csv_reader = csv.DictReader(stream, delimiter=delimiter)
        import random
        imported = 0
        skipped_duplicates = 0
        
        for row in csv_reader:
            month_val = (row.get(mapping.get('month')) or '').strip()
            if person_name_override:
                person_name = person_name_override.strip()
            else:
                person_name = (row.get(mapping.get('person_name')) or '').strip()
            if not month_val or not person_name:
                continue
                
            # Normalize to YYYY-MM
            month = ""
            date_str_clean = month_val.replace('T', ' ').split(' ')[0]
            for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%m/%d/%Y', '%Y-%m'):
                try:
                    month = datetime.strptime(date_str_clean, fmt).strftime('%Y-%m')
                    break
                except ValueError:
                    pass
                    
            if not month:
                continue
                
            def parse_float(val):
                return parse_price(str(val or ''))

            gross = parse_float(row.get(mapping.get('gross')))
            net = parse_float(row.get(mapping.get('net')))
            notes = (row.get(mapping.get('notes')) or '').strip()
            
            existing = conn.execute(
                "SELECT id FROM salaries WHERE salary_group_id=? AND person_name=? AND month=? AND gross=? AND net=?",
                (salary_group_id, person_name, month, gross, net)
            ).fetchone()
            if existing:
                skipped_duplicates += 1
            else:
                sid = f"sal-{int(time.time()*1000)}-{random.randint(1000, 9999)}"
                conn.execute("INSERT INTO salaries (id, salary_group_id, person_name, month, gross, net, notes) VALUES (?,?,?,?,?,?,?)",
                             (sid, salary_group_id, person_name, month, gross, net, notes))
                imported += 1
                
        conn.commit()
        return jsonify({"messaggio": f"Importazione completata: {imported} stipendi importati, {skipped_duplicates} duplicati ignorati."})
    except Exception as e:
        print(f"Error in import_custom_salaries_csv: {e}")
        return jsonify({"errore": f"Errore durante l'importazione: {str(e)}"}), 500
    finally: conn.close()

@app.route('/api/pension_funds/import_custom_csv', methods=['POST'])
def import_custom_pension_csv():
    if 'user_id' not in session: return jsonify({"errore": _("Not authenticated")}), 401
    fund_id = request.args.get('fund_id')
    if not fund_id:
        return jsonify({"errore": "ID fondo pensione mancante"}), 400
        
    if 'file' not in request.files:
        return jsonify({"errore": _("No file uploaded")}), 400

    file = request.files['file']
    mapping_str = request.form.get('mapping')
    if not mapping_str:
        return jsonify({"errore": _("Missing column mapping")}), 400
        
    try:
        mapping = json.loads(mapping_str)
    except json.JSONDecodeError:
        return jsonify({"errore": _("Invalid mapping format")}), 400

    raw_content = file.stream.read()
    try: content = raw_content.decode("utf-8-sig")
    except UnicodeDecodeError: content = raw_content.decode("latin1")
    
    lines = [line for line in content.splitlines() if line.strip()]
    if not lines: return jsonify({"errore": _("The uploaded file is empty.")}), 400
        
    header_line = lines[0]
    delimiter = ';' if header_line.count(';') >= header_line.count(',') else ','
    
    conn = get_db_connection()
    try:
        stream = StringIO('\n'.join(lines), newline=None)
        raw_reader = csv.reader(stream, delimiter=delimiter)
        try:
            headers = next(raw_reader)
            sample_row = next(raw_reader, [])
        except StopIteration:
            return jsonify({"errore": _("CSV format error.")}), 400
            
        if len(headers) == 16 and len(sample_row) == 17:
            if headers[3] == 'Trimestre Comp.' and headers[4] == 'Cod. Fisc. Azienda':
                headers.insert(3, 'Anno Comp.')
                
        rows_to_process = []
        if sample_row:
            rows_to_process.append(dict(zip(headers, sample_row)))
        for r in raw_reader:
            if r:
                rows_to_process.append(dict(zip(headers, r)))
                
        import random
        imported = 0
        updated = 0
        
        for row in rows_to_process:
            month_val = (row.get(mapping.get('month')) or '').strip()
            if not month_val:
                continue
                
            # Normalize to YYYY-MM
            month = ""
            date_str_clean = month_val.replace('T', ' ').split(' ')[0]
            for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%m/%d/%Y', '%Y-%m'):
                try:
                    month = datetime.strptime(date_str_clean, fmt).strftime('%Y-%m')
                    break
                except ValueError:
                    pass
                    
            if not month:
                continue
                
            def parse_float(val):
                return parse_price(str(val or ''))

            tfr = parse_float(row.get(mapping.get('tfr')))
            worker_contrib = parse_float(row.get(mapping.get('worker_contrib')))
            employer_contrib = parse_float(row.get(mapping.get('employer_contrib')))
            total_value = parse_float(row.get(mapping.get('total_value')))
            if total_value == 0:
                total_value = tfr + worker_contrib + employer_contrib
            notes = (row.get(mapping.get('notes')) or '').strip()
            
            numero_quote = parse_float(row.get(mapping.get('numero_quote')))
            valore_quota = parse_float(row.get(mapping.get('valore_quota')))
            spese = parse_float(row.get(mapping.get('spese')))
            
            existing_duplicate = conn.execute(
                """SELECT id FROM pension_contributions 
                   WHERE fund_id=? AND month=? AND abs(tfr - ?)<0.01 AND abs(worker_contrib - ?)<0.01 
                   AND abs(employer_contrib - ?)<0.01 AND abs(total_value - ?)<0.01""",
                (fund_id, month, tfr, worker_contrib, employer_contrib, total_value)
            ).fetchone()
            
            if existing_duplicate:
                updated += 1  # count as skipped/existing duplicate
            else:
                cid = f"pc-{int(time.time()*1000)}-{random.randint(1000, 9999)}"
                conn.execute(
                    """INSERT INTO pension_contributions 
                       (id, fund_id, month, tfr, worker_contrib, employer_contrib, total_value, notes, numero_quote, valore_quota, spese) 
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (cid, fund_id, month, tfr, worker_contrib, employer_contrib, total_value, notes, numero_quote, valore_quota, spese)
                )
                imported += 1
                
        conn.commit()
        return jsonify({"messaggio": f"Importazione completata: {imported} contributi importati, {updated} duplicati ignorati."})
    except Exception as e:
        print(f"Error in import_custom_pension_csv: {e}")
        return jsonify({"errore": f"Errore durante l'importazione: {str(e)}"}), 500
    finally: conn.close()

# --- CLEAR HISTORY ENDPOINTS ---
@app.route('/api/vehicles/<vehicle_id>/activities/clear', methods=['DELETE'])
def clear_vehicle_activities(vehicle_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    v = conn.execute("SELECT id FROM vehicles WHERE id = ? AND garage_id IN (SELECT id FROM garages WHERE user_id = ?)", (vehicle_id, session['user_id'])).fetchone()
    if not v:
        conn.close()
        return jsonify({"errore": _("Vehicle not found or unauthorized")}), 404
    conn.execute("DELETE FROM vehicle_activities WHERE vehicleId = ?", (vehicle_id,))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/loans/<loan_id>/payments/clear', methods=['DELETE'])
def clear_loan_payments(loan_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    loan = conn.execute("SELECT * FROM loans WHERE id = ? AND user_id = ?", (loan_id, session['user_id'])).fetchone()
    if not loan:
        conn.close()
        return jsonify({"errore": _("Loan not found or unauthorized")}), 404
    conn.execute("DELETE FROM loan_payments WHERE loan_id = ?", (loan_id,))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/pension_funds/<fund_id>/contributions/clear', methods=['DELETE'])
def clear_pension_contributions(fund_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    fund = conn.execute("SELECT f.* FROM pension_funds f JOIN pension_fund_groups g ON f.pension_fund_group_id=g.id WHERE f.id=? AND g.user_id=?", (fund_id, session['user_id'])).fetchone()
    if not fund:
        conn.close()
        return jsonify({"errore": "Fondo non trovato o non autorizzato"}), 404
    conn.execute("DELETE FROM pension_contributions WHERE fund_id = ?", (fund_id,))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/salary_groups/<int:group_id>/salaries/clear', methods=['DELETE'])
def clear_group_salaries(group_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    person_name = request.args.get('person_name')
    if not person_name:
        return jsonify({"errore": "Nome persona mancante"}), 400
    conn = get_db_connection()
    group = conn.execute("SELECT * FROM salary_groups WHERE id = ? AND user_id = ?", (group_id, session['user_id'])).fetchone()
    if not group:
        conn.close()
        return jsonify({"errore": "Gruppo non trovato o non autorizzato"}), 404
    conn.execute("DELETE FROM salaries WHERE salary_group_id = ? AND person_name = ?", (group_id, person_name))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

# ── PARTITA IVA ───────────────────────────────────────────────────────────────
# I nomi delle tabelle collegate vengono solo da questo dizionario interno, mai da
# input dell'utente; i valori restano parametrizzati con i segnaposto "?".
PIVA_TABLES = {
    'invoices': 'piva_invoices',
    'expenses': 'piva_expenses',
    'payments': 'piva_payments',
    'accruals': 'piva_accruals',
    'deadlines': 'piva_deadlines',
}

PIVA_FIELDS = {
    'invoices': ('numero', 'data_emissione', 'cliente', 'imponibile', 'rivalsa', 'bollo',
                 'iva', 'totale', 'data_incasso', 'stato', 'categoria', 'notes'),
    'expenses': ('data', 'importo', 'fornitore', 'categoria', 'deducibile_pct', 'ricorrente', 'notes'),
    'payments': ('data', 'importo', 'tipo', 'periodo', 'stato', 'notes'),
    'accruals': ('data', 'importo', 'destination', 'notes'),
    'deadlines': ('data', 'descrizione', 'importo', 'stato', 'reminder'),
}

PIVA_ORDER_BY = {
    'invoices': 'data_emissione', 'expenses': 'data', 'payments': 'data',
    'accruals': 'data', 'deadlines': 'data',
}

PIVA_NUMERIC_FIELDS = ('imponibile', 'rivalsa', 'bollo', 'iva', 'totale', 'importo', 'deducibile_pct')


def _piva_activity_for_user(conn, activity_id, user_id):
    return conn.execute(
        "SELECT a.* FROM piva_activities a JOIN piva_groups g ON a.piva_group_id = g.id "
        "WHERE a.id = ? AND g.user_id = ?",
        (activity_id, user_id)
    ).fetchone()


def _piva_year_of(value):
    text = str(value or '').strip()
    if len(text) < 4:
        return None
    try:
        return int(text[:4])
    except ValueError:
        return None


def _piva_params_by_year(conn, activity_id):
    by_year = {}
    rows = conn.execute("SELECT year, params_json FROM piva_params WHERE activity_id = ?", (activity_id,)).fetchall()
    for r in rows:
        try:
            parsed = json.loads(r['params_json'] or '{}')
        except (ValueError, TypeError):
            parsed = {}
        by_year[r['year']] = coerce_params(parsed)
    return by_year


def _piva_bundle(conn, activity_id):
    bundle = {}
    for key, table in PIVA_TABLES.items():
        bundle[key] = [dict(r) for r in conn.execute(
            f"SELECT * FROM {table} WHERE activity_id = ?", (activity_id,)
        ).fetchall()]
    return bundle


def _piva_has_data(bundle, year):
    """L'anno è considerato coperto se esiste almeno un documento o una spesa registrata."""
    for key, date_field in (('invoices', 'data_incasso'), ('invoices', 'data_emissione'),
                            ('expenses', 'data'), ('accruals', 'data')):
        if any(_piva_year_of(row.get(date_field)) == year for row in bundle[key]):
            return True
    return False


def _piva_summary_for_year(activity, params_by_year, bundle, year):
    """Riepilogo dell'anno; gli acconti usano il dovuto dell'anno precedente (metodo storico)."""
    prior = None
    if any(_piva_year_of(row.get('data_incasso')) == year - 1 for row in bundle['invoices']):
        prior_summary = compute_summary(
            dict(activity), params_for_year(params_by_year, year - 1), bundle['invoices'],
            bundle['expenses'], bundle['payments'], bundle['accruals'], year - 1
        )
        prior = {'tax_due': prior_summary['income']['tax_due'],
                 'contributions_due': prior_summary['contributions']['due']}
    return compute_summary(dict(activity), params_for_year(params_by_year, year), bundle['invoices'],
                           bundle['expenses'], bundle['payments'], bundle['accruals'], year,
                           prior_year_totals=prior)


def _piva_payload(data, kind):
    payload = {}
    for field in PIVA_FIELDS[kind]:
        if field not in data:
            continue
        value = data[field]
        if field in PIVA_NUMERIC_FIELDS:
            try:
                value = float(value or 0)
            except (TypeError, ValueError):
                value = 0.0
        elif value is not None:
            value = str(value).strip()
        payload[field] = value
    return payload


def _piva_invoice_total(values):
    return round(float(values.get('imponibile') or 0) + float(values.get('rivalsa') or 0)
                 + float(values.get('iva') or 0) + float(values.get('bollo') or 0), 2)


def _piva_family_summary(conn, user_id, year):
    """Totali familiari: stipendi netti + netto di ciascuna attività (sezione 3.8)."""
    salaries_net = conn.execute(
        "SELECT COALESCE(SUM(s.net), 0) AS net FROM salaries s "
        "JOIN salary_groups g ON s.salary_group_id = g.id "
        "WHERE g.user_id = ? AND SUBSTR(s.month, 1, 4) = ?",
        (user_id, str(year))
    ).fetchone()['net'] or 0.0

    activities = conn.execute(
        "SELECT a.* FROM piva_activities a JOIN piva_groups g ON a.piva_group_id = g.id "
        "WHERE g.user_id = ? AND a.active = 1", (user_id,)
    ).fetchall()

    activities_net = 0.0
    prudent_monthly = 0.0
    details = []
    for activity in activities:
        params_by_year = _piva_params_by_year(conn, activity['id'])
        bundle = _piva_bundle(conn, activity['id'])
        params = params_for_year(params_by_year, year)
        summary = _piva_summary_for_year(activity, params_by_year, bundle, year)
        net = summary['net']['net']
        activities_net += net

        # Stima prudenziale: il minimo fra la media degli ultimi N mesi dell'anno corrente
        # e il netto mensile medio degli anni precedenti che hanno dati.
        months = min(int(params.get('prudent_months') or 3) or 3, summary['thresholds']['months_elapsed'] or 12)
        monthly_values = [net / max(1, months)]
        for prior_year in (year - 1, year - 2):
            if _piva_has_data(bundle, prior_year):
                monthly_values.append(_piva_summary_for_year(activity, params_by_year, bundle, prior_year)['net']['net'] / 12)
        prudent_monthly += min(monthly_values)
        details.append({'activity': activity['name'], 'net': net})

    salaries_monthly = conn.execute(
        "SELECT COALESCE(SUM(s.net), 0) AS net, COUNT(DISTINCT s.month) AS months FROM salaries s "
        "JOIN salary_groups g ON s.salary_group_id = g.id WHERE g.user_id = ? AND SUBSTR(s.month, 1, 4) = ?",
        (user_id, str(year))
    ).fetchone()
    salary_monthly_avg = (salaries_monthly['net'] / salaries_monthly['months']) if salaries_monthly['months'] else 0.0

    total = salaries_net + activities_net
    return {
        'year': year,
        'salaries_net': round(salaries_net, 2),
        'activities_net': round(activities_net, 2),
        'total_net': round(total, 2),
        'variable_share_pct': round(activities_net / total * 100.0, 2) if total else 0.0,
        'prudential_monthly': round(salary_monthly_avg + prudent_monthly, 2),
        'activities': details,
    }


def _piva_dataset_rows(summary):
    """Righe piatte (sezione, voce, valore) per l'export CSV del riepilogo annuale."""
    return [
        (_('Revenue'), _('Collected'), summary['revenue']['collected']),
        (_('Revenue'), _('Invoiced'), summary['revenue']['issued']),
        (_('Revenue'), _('Relevant'), summary['revenue']['relevant']),
        (_('Revenue'), _('Open receivables'), summary['revenue']['open_receivables_total']),
        (_('Thresholds'), _('Threshold'), summary['thresholds']['threshold']),
        (_('Thresholds'), _('Progress %'), summary['thresholds']['progress_pct']),
        (_('Thresholds'), _('Projection'), summary['thresholds']['projection']),
        (_('Income'), _('Gross income'), summary['income']['gross_income']),
        (_('Income'), _('Tax base'), summary['income']['tax_base']),
        (_('Income'), _('Tax due'), summary['income']['tax_due']),
        (_('Contributions'), _('Due'), summary['contributions']['due']),
        (_('Contributions'), _('Paid'), summary['contributions']['paid']),
        (_('Contributions'), _('Remaining'), summary['contributions']['remaining']),
        (_('Advances'), _('Advances due'), summary['advances']['due']),
        (_('Advances'), _('Balance due'), summary['advances']['balance_due']),
        (_('Accrual'), _('Fiscal load'), summary['accrual']['fiscal_load']),
        (_('Accrual'), _('Effective rate %'), summary['accrual']['effective_rate_pct']),
        (_('Accrual'), _('Accrued'), summary['accrual']['accrued']),
        (_('Accrual'), _('Gap'), summary['accrual']['gap']),
        (_('Net'), _('Net'), summary['net']['net']),
        (_('Net'), _('Net monthly'), summary['net']['net_monthly']),
        (_('Net'), _('Margin %'), summary['net']['margin_pct']),
    ]


@app.route('/api/piva/groups', methods=['GET', 'POST'])
def piva_groups_route():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    if request.method == 'POST':
        name = ((request.json or {}).get('name') or '').strip()
        if not name:
            conn.close()
            return jsonify({"errore": _("Name is required")}), 400
        cur = conn.execute("INSERT INTO piva_groups (name, user_id) VALUES (?, ?)", (name, session['user_id']))
        conn.commit()
        row = conn.execute("SELECT * FROM piva_groups WHERE id = ?", (cur.lastrowid,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201
    rows = conn.execute("SELECT * FROM piva_groups WHERE user_id = ? ORDER BY name", (session['user_id'],)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route('/api/piva/groups/<int:group_id>', methods=['PUT', 'DELETE'])
def piva_group_detail(group_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    group = conn.execute("SELECT id FROM piva_groups WHERE id = ? AND user_id = ?", (group_id, session['user_id'])).fetchone()
    if not group:
        conn.close()
        return jsonify({"errore": _("Group not found")}), 404
    if request.method == 'DELETE':
        activity_ids = [r['id'] for r in conn.execute(
            "SELECT id FROM piva_activities WHERE piva_group_id = ?", (group_id,)
        ).fetchall()]
        for activity_id in activity_ids:
            for table in PIVA_TABLES.values():
                conn.execute(f"DELETE FROM {table} WHERE activity_id = ?", (activity_id,))
            conn.execute("DELETE FROM piva_params WHERE activity_id = ?", (activity_id,))
        conn.execute("DELETE FROM piva_activities WHERE piva_group_id = ?", (group_id,))
        conn.execute("DELETE FROM piva_groups WHERE id = ?", (group_id,))
        conn.commit()
        conn.close()
        return jsonify({"ok": True})
    name = ((request.json or {}).get('name') or '').strip()
    if not name:
        conn.close()
        return jsonify({"errore": _("Name is required")}), 400
    conn.execute("UPDATE piva_groups SET name = ? WHERE id = ?", (name, group_id))
    conn.commit()
    row = conn.execute("SELECT * FROM piva_groups WHERE id = ?", (group_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))


@app.route('/api/piva/groups/<int:group_id>/activities', methods=['GET', 'POST'])
def piva_activities_route(group_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    group = conn.execute("SELECT id FROM piva_groups WHERE id = ? AND user_id = ?", (group_id, session['user_id'])).fetchone()
    if not group:
        conn.close()
        return jsonify({"errore": _("Group not found")}), 404
    if request.method == 'POST':
        data = request.json or {}
        name = (data.get('name') or '').strip()
        if not name:
            conn.close()
            return jsonify({"errore": _("Name is required")}), 400
        regime = data.get('regime') if data.get('regime') in REGIMES else 'forfettario'
        aid = f"piva-{int(time.time() * 1000)}"
        conn.execute(
            """INSERT INTO piva_activities (id, piva_group_id, name, holder, regime, ateco_code, opened_on, active, notes)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (aid, group_id, name, (data.get('holder') or '').strip(), regime,
             (data.get('ateco_code') or '').strip(), (data.get('opened_on') or '').strip(),
             1 if data.get('active', True) else 0, (data.get('notes') or '').strip())
        )
        year = int(data.get('year') or datetime.now().year)
        conn.execute(
            "INSERT OR REPLACE INTO piva_params (id, activity_id, year, params_json) VALUES (?,?,?,?)",
            (f"pivap-{aid}-{year}", aid, year, json.dumps(default_params()))
        )
        conn.commit()
        row = conn.execute("SELECT * FROM piva_activities WHERE id = ?", (aid,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201
    rows = conn.execute("SELECT * FROM piva_activities WHERE piva_group_id = ? ORDER BY name", (group_id,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route('/api/piva/activities/<activity_id>', methods=['PUT', 'DELETE'])
def piva_activity_detail(activity_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    activity = _piva_activity_for_user(conn, activity_id, session['user_id'])
    if not activity:
        conn.close()
        return jsonify({"errore": _("Activity not found")}), 404
    if request.method == 'DELETE':
        for table in PIVA_TABLES.values():
            conn.execute(f"DELETE FROM {table} WHERE activity_id = ?", (activity_id,))
        conn.execute("DELETE FROM piva_params WHERE activity_id = ?", (activity_id,))
        conn.execute("DELETE FROM piva_activities WHERE id = ?", (activity_id,))
        conn.commit()
        conn.close()
        return jsonify({"ok": True})
    data = request.json or {}
    conn.execute(
        """UPDATE piva_activities SET name = ?, holder = ?, regime = ?, ateco_code = ?, opened_on = ?, active = ?, notes = ?
           WHERE id = ?""",
        ((data.get('name') or activity['name']).strip(),
         (data.get('holder') if data.get('holder') is not None else activity['holder'] or '').strip(),
         data.get('regime') if data.get('regime') in REGIMES else activity['regime'],
         (data.get('ateco_code') if data.get('ateco_code') is not None else activity['ateco_code'] or '').strip(),
         (data.get('opened_on') if data.get('opened_on') is not None else activity['opened_on'] or '').strip(),
         1 if data.get('active', bool(activity['active'])) else 0,
         (data.get('notes') if data.get('notes') is not None else activity['notes'] or '').strip(),
         activity_id)
    )
    conn.commit()
    row = conn.execute("SELECT * FROM piva_activities WHERE id = ?", (activity_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))


@app.route('/api/piva/activities/<activity_id>/data', methods=['GET'])
def piva_activity_data(activity_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    activity = _piva_activity_for_user(conn, activity_id, session['user_id'])
    if not activity:
        conn.close()
        return jsonify({"errore": _("Activity not found")}), 404
    result = _piva_bundle(conn, activity_id)
    result['activity'] = dict(activity)
    result['params'] = _piva_params_by_year(conn, activity_id)
    conn.close()
    return jsonify(result)


@app.route('/api/piva/activities/<activity_id>/params', methods=['GET', 'PUT'])
def piva_activity_params(activity_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    if not _piva_activity_for_user(conn, activity_id, session['user_id']):
        conn.close()
        return jsonify({"errore": _("Activity not found")}), 404
    if request.method == 'PUT':
        data = request.json or {}
        try:
            year = int(data.get('year') or datetime.now().year)
        except (TypeError, ValueError):
            conn.close()
            return jsonify({"errore": _("Invalid year")}), 400
        incoming = data.get('params')
        params = coerce_params(incoming if isinstance(incoming, dict) else {})
        conn.execute(
            "INSERT OR REPLACE INTO piva_params (id, activity_id, year, params_json) VALUES (?,?,?,?)",
            (f"pivap-{activity_id}-{year}", activity_id, year, json.dumps(params))
        )
        conn.commit()
        conn.close()
        return jsonify(params)
    year = request.args.get('year', type=int) or datetime.now().year
    params = params_for_year(_piva_params_by_year(conn, activity_id), year)
    conn.close()
    return jsonify(params)


def _piva_register_collection(kind):
    """Registra GET/POST per una collezione collegata a un'attività."""
    table = PIVA_TABLES[kind]
    order_by = PIVA_ORDER_BY[kind]

    def handler(activity_id):
        if 'user_id' not in session:
            return jsonify({"errore": _("Not authenticated")}), 401
        conn = get_db_connection()
        if not _piva_activity_for_user(conn, activity_id, session['user_id']):
            conn.close()
            return jsonify({"errore": _("Activity not found")}), 404
        if request.method == 'GET':
            rows = conn.execute(
                f"SELECT * FROM {table} WHERE activity_id = ? ORDER BY {order_by} DESC, id DESC",
                (activity_id,)
            ).fetchall()
            conn.close()
            return jsonify([dict(r) for r in rows])
        payload = _piva_payload(request.json or {}, kind)
        if kind == 'invoices' and not payload.get('totale'):
            payload['totale'] = _piva_invoice_total(payload)
        row_id = f"piva_{kind}-{int(time.time() * 1000)}"
        columns = ['id', 'activity_id'] + list(payload.keys())
        conn.execute(
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
            [row_id, activity_id] + list(payload.values())
        )
        conn.commit()
        row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
        conn.close()
        return jsonify(dict(row)), 201

    handler.__name__ = f'piva_{kind}_route'
    app.add_url_rule(f'/api/piva/activities/<activity_id>/{kind}', view_func=handler, methods=['GET', 'POST'])


for _piva_kind in PIVA_TABLES:
    _piva_register_collection(_piva_kind)


@app.route('/api/piva/records/<kind>/<record_id>', methods=['PUT', 'DELETE'])
def piva_record_detail(kind, record_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    table = PIVA_TABLES.get(kind)
    if not table:
        return jsonify({"errore": _("Unknown dataset")}), 404
    conn = get_db_connection()
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
    if not row or not _piva_activity_for_user(conn, row['activity_id'], session['user_id']):
        conn.close()
        return jsonify({"errore": _("Record not found")}), 404
    if request.method == 'DELETE':
        conn.execute(f"DELETE FROM {table} WHERE id = ?", (record_id,))
        conn.commit()
        conn.close()
        return jsonify({"ok": True})
    payload = _piva_payload(request.json or {}, kind)
    if kind == 'invoices' and not payload.get('totale'):
        payload['totale'] = _piva_invoice_total({**dict(row), **payload})
    if payload:
        assignments = ', '.join(f"{col} = ?" for col in payload)
        conn.execute(f"UPDATE {table} SET {assignments} WHERE id = ?", list(payload.values()) + [record_id])
        conn.commit()
    updated = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
    conn.close()
    return jsonify(dict(updated))


@app.route('/api/piva/activities/<activity_id>/summary', methods=['GET'])
def piva_activity_summary(activity_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    activity = _piva_activity_for_user(conn, activity_id, session['user_id'])
    if not activity:
        conn.close()
        return jsonify({"errore": _("Activity not found")}), 404
    year = request.args.get('year', type=int) or datetime.now().year
    bundle = _piva_bundle(conn, activity_id)
    params_by_year = _piva_params_by_year(conn, activity_id)
    summary = _piva_summary_for_year(activity, params_by_year, bundle, year)
    years = {datetime.now().year} | set(params_by_year.keys())
    for row in bundle['invoices']:
        years.add(_piva_year_of(row.get('data_emissione')))
        years.add(_piva_year_of(row.get('data_incasso')))
    for key in ('expenses', 'payments', 'accruals'):
        for row in bundle[key]:
            years.add(_piva_year_of(row.get('data')))
    conn.close()
    return jsonify({
        'summary': summary,
        'params': params_for_year(params_by_year, year),
        'years': sorted(y for y in years if y),
    })


@app.route('/api/piva/activities/<activity_id>/generate_deadlines', methods=['POST'])
def piva_generate_deadlines(activity_id):
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    activity = _piva_activity_for_user(conn, activity_id, session['user_id'])
    if not activity:
        conn.close()
        return jsonify({"errore": _("Activity not found")}), 404
    year = int((request.json or {}).get('year') or datetime.now().year)
    bundle = _piva_bundle(conn, activity_id)
    params_by_year = _piva_params_by_year(conn, activity_id)
    summary = _piva_summary_for_year(activity, params_by_year, bundle, year)

    conn.execute("DELETE FROM piva_deadlines WHERE activity_id = ? AND generated = 1", (activity_id,))
    created = 0
    for index, item in enumerate(generate_deadlines(
            params_for_year(params_by_year, year), year,
            summary['advances']['due'], summary['advances']['balance_due'])):
        description = _("Advance installment %(n)s", n=item['installment']) if item['tipo'] == 'acconto' else _("Balance")
        conn.execute(
            """INSERT INTO piva_deadlines (id, activity_id, data, descrizione, importo, stato, reminder, generated)
               VALUES (?,?,?,?,?,?,?,1)""",
            (f"piva_dl-{int(time.time() * 1000)}-{index}", activity_id, item['data'],
             description, item['importo'], 'da_pagare', '')
        )
        created += 1
    conn.commit()
    rows = conn.execute("SELECT * FROM piva_deadlines WHERE activity_id = ? ORDER BY data", (activity_id,)).fetchall()
    conn.close()
    return jsonify({'created': created, 'deadlines': [dict(r) for r in rows]})


@app.route('/api/piva/activities/<activity_id>/simulate', methods=['POST'])
def piva_activity_simulate(activity_id):
    """Scenario 'cosa succede se': aggiunge un ricavo ipotetico e restituisce il riepilogo risultante."""
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    activity = _piva_activity_for_user(conn, activity_id, session['user_id'])
    if not activity:
        conn.close()
        return jsonify({"errore": _("Activity not found")}), 404
    data = request.json or {}
    year = int(data.get('year') or datetime.now().year)
    try:
        amount = float(data.get('amount') or 0)
    except (TypeError, ValueError):
        conn.close()
        return jsonify({"errore": _("Invalid amount")}), 400
    bundle = _piva_bundle(conn, activity_id)
    params_by_year = _piva_params_by_year(conn, activity_id)
    today = datetime.now().strftime('%Y-%m-%d')
    bundle['invoices'] = bundle['invoices'] + [{
        'id': 'simulation', 'numero': '', 'data_emissione': data.get('data_emissione') or today,
        'data_incasso': data.get('data_incasso') or today,
        'cliente': (data.get('cliente') or '').strip(), 'categoria': '',
        'imponibile': amount, 'rivalsa': 0, 'bollo': 0, 'iva': 0, 'totale': amount,
        'stato': 'incassata',
    }]
    summary = _piva_summary_for_year(activity, params_by_year, bundle, year)
    conn.close()
    return jsonify(summary)


@app.route('/api/piva/activities/<activity_id>/export', methods=['GET'])
def piva_activity_export(activity_id):
    """Export CSV per il commercialista: riepilogo annuale, fatture, spese o pagamenti."""
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    activity = _piva_activity_for_user(conn, activity_id, session['user_id'])
    if not activity:
        conn.close()
        return jsonify({"errore": _("Activity not found")}), 404
    dataset = request.args.get('dataset', 'summary')
    year = request.args.get('year', type=int) or datetime.now().year
    bundle = _piva_bundle(conn, activity_id)
    params_by_year = _piva_params_by_year(conn, activity_id)
    summary = _piva_summary_for_year(activity, params_by_year, bundle, year)
    conn.close()

    si = StringIO()
    writer = csv.writer(si, delimiter=';')
    if dataset in ('invoices', 'expenses', 'payments'):
        fields = PIVA_FIELDS[dataset]
        writer.writerow(list(fields))
        date_field = 'data_emissione' if dataset == 'invoices' else 'data'
        for row in bundle[dataset]:
            if _piva_year_of(row.get(date_field)) == year:
                writer.writerow([row.get(f) if row.get(f) is not None else '' for f in fields])
    else:
        writer.writerow([_('Section'), _('Item'), _('Value')])
        for section, item, value in _piva_dataset_rows(summary):
            writer.writerow([section, item, value])

    output = make_response(si.getvalue())
    output.headers['Content-Type'] = 'text/csv; charset=utf-8'
    output.headers['Content-Disposition'] = f'attachment; filename=piva_{dataset}_{year}.csv'
    return output


@app.route('/api/piva/family_summary', methods=['GET'])
def piva_family_summary_route():
    if 'user_id' not in session:
        return jsonify({"errore": _("Not authenticated")}), 401
    conn = get_db_connection()
    year = request.args.get('year', type=int) or datetime.now().year
    result = _piva_family_summary(conn, session['user_id'], year)
    conn.close()
    return jsonify(result)


if __name__ == '__main__':
    app.run(host='0.0.0.0', debug=True, port=5001)