"""Database layer — SQLite with WAL mode. Singleton connection."""

from __future__ import annotations

import sqlite3
import os
from pathlib import Path

_conn: sqlite3.Connection | None = None

DB_PATH = Path(os.environ.get("MINI_ERP_DB", "mini_erp.db"))


def get_conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(str(DB_PATH))
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("PRAGMA foreign_keys=ON")
        _conn.row_factory = sqlite3.Row
        _init_schema(_conn)
    return _conn


def reset_db(db_path: str = ":memory:") -> sqlite3.Connection:
    """Reset connection for testing (in-memory DB)."""
    global _conn, DB_PATH
    if _conn:
        _conn.close()
    DB_PATH = Path(db_path)
    _conn = sqlite3.connect(db_path)
    _conn.execute("PRAGMA foreign_keys=ON")
    _conn.row_factory = sqlite3.Row
    _init_schema(_conn)
    return _conn


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS account (
        code TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        type TEXT NOT NULL CHECK(type IN ('Asset','Liability','Equity','Income','Expense')),
        parent_code TEXT,
        is_group INTEGER DEFAULT 0,
        FOREIGN KEY (parent_code) REFERENCES account(code)
    );

    CREATE TABLE IF NOT EXISTS journal_entry (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,
        memo TEXT DEFAULT '',
        status TEXT DEFAULT 'Draft' CHECK(status IN ('Draft','Posted'))
    );

    CREATE TABLE IF NOT EXISTS journal_line (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        journal_entry_id INTEGER NOT NULL,
        account_code TEXT NOT NULL,
        debit DECIMAL DEFAULT 0,
        credit DECIMAL DEFAULT 0,
        description TEXT DEFAULT '',
        FOREIGN KEY (journal_entry_id) REFERENCES journal_entry(id),
        FOREIGN KEY (account_code) REFERENCES account(code)
    );

    CREATE TABLE IF NOT EXISTS gl_entry (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        journal_entry_id INTEGER NOT NULL,
        account_code TEXT NOT NULL,
        debit DECIMAL DEFAULT 0,
        credit DECIMAL DEFAULT 0,
        posting_date TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS item (
        code TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        uom TEXT DEFAULT 'pcs',
        standard_cost DECIMAL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS supplier (
        code TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        contact TEXT DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS purchase_order (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        supplier_code TEXT NOT NULL,
        date TEXT NOT NULL,
        status TEXT DEFAULT 'Draft' CHECK(status IN ('Draft','Submitted','Received','Closed')),
        total_amount DECIMAL DEFAULT 0,
        FOREIGN KEY (supplier_code) REFERENCES supplier(code)
    );

    CREATE TABLE IF NOT EXISTS po_line (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        po_id INTEGER NOT NULL,
        item_code TEXT NOT NULL,
        qty DECIMAL NOT NULL,
        unit_price DECIMAL NOT NULL,
        amount DECIMAL NOT NULL,
        received_qty DECIMAL DEFAULT 0,
        FOREIGN KEY (po_id) REFERENCES purchase_order(id),
        FOREIGN KEY (item_code) REFERENCES item(code)
    );

    CREATE TABLE IF NOT EXISTS purchase_receipt (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        purchase_order_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        status TEXT DEFAULT 'Draft' CHECK(status IN ('Draft','Posted')),
        FOREIGN KEY (purchase_order_id) REFERENCES purchase_order(id)
    );

    CREATE TABLE IF NOT EXISTS pr_line (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        pr_id INTEGER NOT NULL,
        po_line_index INTEGER NOT NULL,
        received_qty DECIMAL NOT NULL,
        FOREIGN KEY (pr_id) REFERENCES purchase_receipt(id)
    );

    CREATE TABLE IF NOT EXISTS stock_ledger (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        item_code TEXT NOT NULL,
        qty_change DECIMAL NOT NULL,
        balance_qty DECIMAL NOT NULL,
        reference_type TEXT NOT NULL,
        reference_id INTEGER NOT NULL,
        posting_date TEXT NOT NULL
    );
    """)
    conn.commit()
