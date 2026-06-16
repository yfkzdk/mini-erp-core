"""Accounting module — Chart of Accounts, Journal Entry, GL, balances."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from .db import get_conn
from .models import Account, AccountType, GLEntry, JournalEntry, JournalLine


def create_account(
    code: str, name: str, atype: AccountType,
    parent_code: Optional[str] = None, is_group: bool = False
) -> Account:
    conn = get_conn()

    if parent_code:
        parent = conn.execute(
            "SELECT is_group FROM account WHERE code=?", (parent_code,)
        ).fetchone()
        if parent is None:
            raise ValueError(f"Parent account '{parent_code}' not found")
        if not parent["is_group"]:
            raise ValueError(f"Parent '{parent_code}' is not a group account")

    if not is_group:
        children = conn.execute(
            "SELECT COUNT(*) as cnt FROM account WHERE parent_code=?", (code,)
        ).fetchone()
        if children and children["cnt"] > 0:
            raise ValueError(f"Cannot set is_group=False: account '{code}' has children")

    conn.execute(
        "INSERT INTO account(code, name, type, parent_code, is_group) VALUES(?,?,?,?,?)",
        (code, name, atype.value, parent_code, int(is_group))
    )
    conn.commit()
    return Account(code=code, name=name, type=atype, parent_code=parent_code, is_group=is_group)


def post_journal_entry(
    entry_date: date, memo: str, lines: list[JournalLine]
) -> int:
    if not lines:
        raise ValueError("Journal entry must have at least one line")

    total_debit = sum(l.debit for l in lines)
    total_credit = sum(l.credit for l in lines)

    if total_debit != total_credit:
        raise ValueError(
            f"Debits ({total_debit}) must equal credits ({total_credit})"
        )

    conn = get_conn()

    # Validate all accounts exist and are leaf nodes
    for i, line in enumerate(lines):
        row = conn.execute(
            "SELECT is_group FROM account WHERE code=?", (line.account_code,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Account '{line.account_code}' not found in line {i}")
        if row["is_group"]:
            raise ValueError(f"Cannot post to group account '{line.account_code}' in line {i}")

    # Create journal entry
    cur = conn.execute(
        "INSERT INTO journal_entry(date, memo, status) VALUES(?,?,'Posted')",
        (entry_date.isoformat(), memo)
    )
    je_id = cur.lastrowid

    # Create journal lines
    for line in lines:
        conn.execute(
            "INSERT INTO journal_line(journal_entry_id, account_code, debit, credit, description) "
            "VALUES(?,?,?,?,?)",
            (je_id, line.account_code, str(line.debit), str(line.credit), line.description)
        )

    # Create GL entries (immutable)
    for line in lines:
        if line.debit > 0 or line.credit > 0:
            conn.execute(
                "INSERT INTO gl_entry(journal_entry_id, account_code, debit, credit, posting_date) "
                "VALUES(?,?,?,?,?)",
                (je_id, line.account_code, str(line.debit), str(line.credit), entry_date.isoformat())
            )

    conn.commit()
    return je_id


def get_account_balance(account_code: str) -> Decimal:
    conn = get_conn()
    row = conn.execute(
        "SELECT COALESCE(SUM(debit),0) as total_debit, COALESCE(SUM(credit),0) as total_credit "
        "FROM gl_entry WHERE account_code=?",
        (account_code,)
    ).fetchone()
    if row is None:
        return Decimal("0")
    return Decimal(str(row["total_debit"])) - Decimal(str(row["total_credit"]))


def get_gl_entries(account_code: Optional[str] = None) -> list[dict]:
    conn = get_conn()
    if account_code:
        rows = conn.execute(
            "SELECT * FROM gl_entry WHERE account_code=? ORDER BY posting_date, id",
            (account_code,)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM gl_entry ORDER BY posting_date, id"
        ).fetchall()
    return [dict(r) for r in rows]
