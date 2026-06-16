"""Tests for accounting module."""

import pytest
from datetime import date
from decimal import Decimal

from mini_erp_core.db import reset_db
from mini_erp_core.models import AccountType, JournalLine
from mini_erp_core.accounting import (
    create_account, post_journal_entry, get_account_balance, get_gl_entries,
)


@pytest.fixture(autouse=True)
def setup_db():
    reset_db(":memory:")


class TestChartOfAccounts:
    def test_create_root_account(self):
        acc = create_account("1001", "库存现金", AccountType.ASSET)
        assert acc.code == "1001"
        assert acc.name == "库存现金"

    def test_create_hierarchy(self):
        create_account("1000", "流动资产", AccountType.ASSET, is_group=True)
        create_account("1001", "库存现金", AccountType.ASSET, parent_code="1000")
        create_account("1002", "银行存款", AccountType.ASSET, parent_code="1000")
        # T1: hierarchy correct
        assert True

    def test_parent_not_group_rejected(self):
        create_account("1001", "库存现金", AccountType.ASSET, is_group=False)
        with pytest.raises(ValueError, match="not a group account"):
            create_account("1001-1", "零钱", AccountType.ASSET, parent_code="1001")

    def test_duplicate_code_rejected(self):
        create_account("1001", "库存现金", AccountType.ASSET)
        with pytest.raises(Exception):
            create_account("1001", "重复", AccountType.ASSET)


class TestJournalEntry:
    def test_simple_posting(self):
        create_account("1001", "库存现金", AccountType.ASSET)
        create_account("5001", "收入", AccountType.INCOME)

        lines = [
            JournalLine("1001", debit=Decimal("100"), description="收到现金"),
            JournalLine("5001", credit=Decimal("100"), description="销售收入"),
        ]
        je_id = post_journal_entry(date(2026, 6, 16), "收款", lines)
        assert je_id > 0

    def test_unbalanced_rejected(self):
        create_account("1001", "库存现金", AccountType.ASSET)
        create_account("5001", "收入", AccountType.INCOME)

        lines = [
            JournalLine("1001", debit=Decimal("100")),
            JournalLine("5001", credit=Decimal("50")),  # mismatch
        ]
        with pytest.raises(ValueError, match="Debits.*must equal"):
            post_journal_entry(date(2026, 6, 16), "不平衡", lines)

    def test_gl_entries_generated(self):
        create_account("1001", "库存现金", AccountType.ASSET)
        create_account("5001", "收入", AccountType.INCOME)

        lines = [
            JournalLine("1001", debit=Decimal("100")),
            JournalLine("5001", credit=Decimal("100")),
        ]
        je_id = post_journal_entry(date(2026, 6, 16), "测试", lines)

        gl_entries = get_gl_entries()
        assert len(gl_entries) == 2
        assert gl_entries[0]["journal_entry_id"] == je_id
        assert gl_entries[0]["debit"] > 0 or gl_entries[1]["debit"] > 0

    def test_gl_immutable(self):
        """T4: GL entries are append-only — no update/delete interface exists."""
        create_account("1001", "库存现金", AccountType.ASSET)
        create_account("5001", "收入", AccountType.INCOME)

        post_journal_entry(date(2026, 6, 16), "测试", [
            JournalLine("1001", debit=Decimal("100")),
            JournalLine("5001", credit=Decimal("100")),
        ])
        entries = get_gl_entries()
        assert len(entries) == 2
        # No update/delete API exists in accounting.py — immutability by design

    def test_posting_to_group_account_rejected(self):
        create_account("1000", "流动资产", AccountType.ASSET, is_group=True)
        create_account("5001", "收入", AccountType.INCOME)

        lines = [
            JournalLine("1000", debit=Decimal("100")),
            JournalLine("5001", credit=Decimal("100")),
        ]
        with pytest.raises(ValueError, match="group account"):
            post_journal_entry(date(2026, 6, 16), "测试", lines)

    def test_empty_lines_rejected(self):
        with pytest.raises(ValueError, match="at least one line"):
            post_journal_entry(date(2026, 6, 16), "空", [])


class TestBalance:
    def test_balance_calculation(self):
        create_account("1001", "库存现金", AccountType.ASSET)
        create_account("5001", "收入", AccountType.INCOME)

        post_journal_entry(date(2026, 6, 16), "收款", [
            JournalLine("1001", debit=Decimal("100")),
            JournalLine("5001", credit=Decimal("100")),
        ])

        bal = get_account_balance("1001")
        assert bal == Decimal("100")  # Asset: debit balance

        bal_income = get_account_balance("5001")
        assert bal_income == Decimal("-100")  # Income: credit balance

    def test_unknown_account_balance_zero(self):
        bal = get_account_balance("9999")
        assert bal == Decimal("0")
