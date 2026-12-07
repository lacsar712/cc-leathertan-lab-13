# -*- coding: utf-8 -*-
from __future__ import annotations
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(os.environ.get("LEATHERTAN_DATA") or "/data")
DB_PATH = DATA / "leathertan.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS raw_hide(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hide_lot TEXT NOT NULL,
  species TEXT NOT NULL,
  wet_kg REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  track TEXT NOT NULL DEFAULT 'official'
);
CREATE TABLE IF NOT EXISTS lime_unhair(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  lime_no TEXT NOT NULL,
  hide_lot TEXT NOT NULL,
  lime_pct REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  track TEXT NOT NULL DEFAULT 'official'
);
CREATE TABLE IF NOT EXISTS pickle_bath(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  pickle_no TEXT NOT NULL,
  hide_lot TEXT NOT NULL,
  ph REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  track TEXT NOT NULL DEFAULT 'official'
);
CREATE TABLE IF NOT EXISTS tan_drum(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  drum_no TEXT NOT NULL,
  hide_lot TEXT NOT NULL,
  chrome_pct REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  track TEXT NOT NULL DEFAULT 'official'
);
CREATE TABLE IF NOT EXISTS neutral_retan(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  neut_no TEXT NOT NULL,
  drum_no TEXT NOT NULL,
  retan_pct REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  track TEXT NOT NULL DEFAULT 'official'
);
CREATE TABLE IF NOT EXISTS dye_fatliquor(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dye_no TEXT NOT NULL,
  drum_no TEXT NOT NULL,
  fat_pct REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  track TEXT NOT NULL DEFAULT 'official'
);
CREATE TABLE IF NOT EXISTS dry_set(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dry_no TEXT NOT NULL,
  drum_no TEXT NOT NULL,
  moisture_pct REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  track TEXT NOT NULL DEFAULT 'official'
);
CREATE TABLE IF NOT EXISTS tan_cert(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cert_no TEXT NOT NULL,
  drum_no TEXT NOT NULL,
  grade REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  track TEXT NOT NULL DEFAULT 'official'
);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL,
  role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT, row_id INTEGER, action TEXT, detail TEXT, actor TEXT, created_at TEXT
);
-- leathertan-13 · 离厂封存册（出库条/离厂戳/封存由头的唯一权威）
CREATE TABLE IF NOT EXISTS ship_book(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ship_no TEXT UNIQUE NOT NULL,
  cert_no TEXT NOT NULL,
  drum_no TEXT,
  hide_lot TEXT,
  pallet_no TEXT,
  stamp TEXT NOT NULL DEFAULT '离厂戳',
  status TEXT NOT NULL DEFAULT '离厂封存',
  seal_reason TEXT NOT NULL DEFAULT '',
  sealed_at TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
-- leathertan-13 · 教练双轨意图包（旁路轨；主浸灰档仍绑离厂定格）
CREATE TABLE IF NOT EXISTS coach_intent(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  intent_no TEXT UNIQUE NOT NULL,
  pallet_no TEXT NOT NULL,
  shipped_ref TEXT NOT NULL,
  coach_badge TEXT NOT NULL,
  process TEXT NOT NULL DEFAULT 'limes',
  wish TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL DEFAULT '意向',
  version INTEGER NOT NULL DEFAULT 1,
  claimed_by TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
-- leathertan-13 · 教练练习旁路账册（只追加的心愿/抢改流水）
CREATE TABLE IF NOT EXISTS coach_ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_no TEXT UNIQUE NOT NULL,
  intent_id INTEGER,
  pallet_no TEXT,
  batch_ref TEXT,
  coach_badge TEXT,
  process TEXT,
  wish TEXT,
  track TEXT NOT NULL DEFAULT 'coach',
  package_json TEXT,
  state TEXT NOT NULL DEFAULT '入册',
  version INTEGER NOT NULL DEFAULT 1,
  claimed_by TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
-- leathertan-13 · 教练包只读归档层（沉归档后禁止再改）
CREATE TABLE IF NOT EXISTS coach_archive(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  archive_no TEXT UNIQUE NOT NULL,
  intent_id INTEGER,
  intent_no TEXT,
  package_json TEXT,
  reason TEXT,
  actor TEXT,
  created_at TEXT
);
"""

CHAIN_TABLES = (
    "raw_hide", "lime_unhair", "pickle_bath", "tan_drum",
    "neutral_retan", "dye_fatliquor", "dry_set", "tan_cert",
)


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    # 并发抢改时给写锁等待窗口，争用裁决由服务层 CAS/条件抢占负责
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """旧库补轨列（CREATE TABLE IF NOT EXISTS 不会改已存在的表）。"""
    for table in CHAIN_TABLES:
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        if cols and "track" not in cols:
            conn.execute(
                f"ALTER TABLE {table} ADD COLUMN track TEXT NOT NULL DEFAULT 'official'")


def ensure_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.commit()


def audit(table: str, row_id: int, action: str, detail: str, actor: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
            (table, row_id, action, detail, actor, now_iso()),
        )
        conn.commit()
