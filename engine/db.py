import sqlite3
from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS questions(
  id INTEGER PRIMARY KEY, text TEXT UNIQUE, intent TEXT, category TEXT, purchase_intent TEXT);
CREATE TABLE IF NOT EXISTS answers(
  id INTEGER PRIMARY KEY, question_id INT, engine TEXT, model TEXT, run_no INT,
  created_at TEXT, answer_text TEXT, raw_json TEXT, n_searches INT, cost_usd REAL,
  UNIQUE(question_id, engine, model, run_no));
CREATE TABLE IF NOT EXISTS citations(            -- länkar som AI:n citerar i svaret
  id INTEGER PRIMARY KEY, answer_id INT, url TEXT, domain TEXT, title TEXT, position INT);
CREATE TABLE IF NOT EXISTS sources(              -- alla sidor sökningen läste (även ociterade)
  id INTEGER PRIMARY KEY, answer_id INT, url TEXT, domain TEXT);
CREATE TABLE IF NOT EXISTS mentions(             -- extraherat av arbetarmodellen
  id INTEGER PRIMARY KEY, answer_id INT, kind TEXT, name TEXT, position INT,
  recommended INT, product TEXT, brand TEXT, merchant TEXT, price_sek REAL, size TEXT);
CREATE TABLE IF NOT EXISTS extracted(answer_id INT PRIMARY KEY, model TEXT, cost_usd REAL);
CREATE TABLE IF NOT EXISTS store_hits(           -- en rad per (svar, butik) om butiken syns
  answer_id INT, store TEXT, in_text INT, as_merchant INT, as_brand INT, cited INT,
  first_rank INT, PRIMARY KEY(answer_id, store));
CREATE TABLE IF NOT EXISTS domain_types(domain TEXT PRIMARY KEY, type TEXT);
CREATE TABLE IF NOT EXISTS cost_ledger(
  id INTEGER PRIMARY KEY, ts TEXT, step TEXT, model TEXT, input_tokens INT, cached_tokens INT,
  output_tokens INT, web_searches INT, cost_usd REAL);
CREATE TABLE IF NOT EXISTS loop_log(
  id INTEGER PRIMARY KEY, ts TEXT, step TEXT, iteration INT, ok INT, message TEXT);
"""

def connect():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con
