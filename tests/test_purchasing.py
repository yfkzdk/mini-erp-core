"""Tests for purchasing module — PO, PR, Stock Ledger."""

import pytest
from datetime import date
from decimal import Decimal

from mini_erp_core.db import reset_db
from mini_erp_core.models import POLine, PRLine
from mini_erp_core.purchasing import (
    create_item, create_supplier,
    create_purchase_order, submit_purchase_order,
    create_purchase_receipt, post_purchase_receipt,
    close_purchase_order, get_stock_balance,
)
from mini_erp_core.accounting import get_gl_entries, get_account_balance


@pytest.fixture(autouse=True)
def setup_db():
    reset_db(":memory:")
    # Set up master data
    create_item("ITEM-001", "测试物料A", standard_cost=Decimal("10"))
    create_item("ITEM-002", "测试物料B", standard_cost=Decimal("20"))
    create_supplier("SUP-001", "测试供应商", "张三")


class TestPurchaseOrder:
    def test_create_po(self):
        items = [POLine("ITEM-001", qty=Decimal("100"), unit_price=Decimal("10"))]
        po_id = create_purchase_order("SUP-001", date(2026, 6, 16), items)
        assert po_id > 0

    def test_create_po_unknown_supplier(self):
        with pytest.raises(ValueError, match="Supplier.*not found"):
            create_purchase_order("UNKNOWN", date(2026, 6, 16),
                                  [POLine("ITEM-001", Decimal("1"), Decimal("10"))])

    def test_create_po_unknown_item(self):
        with pytest.raises(ValueError, match="Item.*not found"):
            create_purchase_order("SUP-001", date(2026, 6, 16),
                                  [POLine("UNKNOWN", Decimal("1"), Decimal("10"))])

    def test_submit_po(self):
        po_id = create_purchase_order("SUP-001", date(2026, 6, 16),
                                       [POLine("ITEM-001", Decimal("100"), Decimal("10"))])
        submit_purchase_order(po_id)

    def test_submit_already_submitted(self):
        po_id = create_purchase_order("SUP-001", date(2026, 6, 16),
                                       [POLine("ITEM-001", Decimal("100"), Decimal("10"))])
        submit_purchase_order(po_id)
        with pytest.raises(ValueError, match="Cannot submit"):
            submit_purchase_order(po_id)

    def test_receive_against_draft_rejected(self):
        po_id = create_purchase_order("SUP-001", date(2026, 6, 16),
                                       [POLine("ITEM-001", Decimal("100"), Decimal("10"))])
        with pytest.raises(ValueError, match="Cannot receive"):
            create_purchase_receipt(po_id, date(2026, 6, 16),
                                    [PRLine(0, Decimal("50"))])


class TestPurchaseReceipt:
    def test_partial_receipt(self):
        po_id = create_purchase_order("SUP-001", date(2026, 6, 16),
                                       [POLine("ITEM-001", Decimal("100"), Decimal("10"))])
        submit_purchase_order(po_id)
        pr_id = create_purchase_receipt(po_id, date(2026, 6, 16),
                                         [PRLine(0, Decimal("50"))])
        post_purchase_receipt(pr_id)

        bal = get_stock_balance("ITEM-001")
        assert bal == Decimal("50")

    def test_full_receipt_status_change(self):
        po_id = create_purchase_order("SUP-001", date(2026, 6, 16),
                                       [POLine("ITEM-001", Decimal("100"), Decimal("10"))])
        submit_purchase_order(po_id)
        pr_id = create_purchase_receipt(po_id, date(2026, 6, 16),
                                         [PRLine(0, Decimal("100"))])
        post_purchase_receipt(pr_id)
        bal = get_stock_balance("ITEM-001")
        assert bal == Decimal("100")

    def test_over_receipt_rejected(self):
        po_id = create_purchase_order("SUP-001", date(2026, 6, 16),
                                       [POLine("ITEM-001", Decimal("100"), Decimal("10"))])
        submit_purchase_order(po_id)
        with pytest.raises(ValueError, match="Over-receipt"):
            create_purchase_receipt(po_id, date(2026, 6, 16),
                                     [PRLine(0, Decimal("150"))])

    def test_receipt_generates_gl(self):
        po_id = create_purchase_order("SUP-001", date(2026, 6, 16),
                                       [POLine("ITEM-001", Decimal("100"), Decimal("10"))])
        submit_purchase_order(po_id)
        pr_id = create_purchase_receipt(po_id, date(2026, 6, 16),
                                         [PRLine(0, Decimal("100"))])
        post_purchase_receipt(pr_id)

        gl_entries = get_gl_entries()
        assert len(gl_entries) == 2  # Dr Inventory, Cr GR/IR

        # Check GL amounts
        inventory_entry = [g for g in gl_entries if g["account_code"] == "1403"][0]
        assert Decimal(str(inventory_entry["debit"])) == Decimal("1000")  # 100 * 10

    def test_multi_line_po(self):
        po_id = create_purchase_order("SUP-001", date(2026, 6, 16), [
            POLine("ITEM-001", qty=Decimal("100"), unit_price=Decimal("10")),
            POLine("ITEM-002", qty=Decimal("50"), unit_price=Decimal("20")),
        ])
        submit_purchase_order(po_id)
        pr_id = create_purchase_receipt(po_id, date(2026, 6, 16), [
            PRLine(0, Decimal("100")),
            PRLine(1, Decimal("50")),
        ])
        post_purchase_receipt(pr_id)

        assert get_stock_balance("ITEM-001") == Decimal("100")
        assert get_stock_balance("ITEM-002") == Decimal("50")


class TestStockLedger:
    def test_stock_continuity(self):
        po_id = create_purchase_order("SUP-001", date(2026, 6, 16),
                                       [POLine("ITEM-001", Decimal("100"), Decimal("10"))])
        submit_purchase_order(po_id)

        # First receipt
        pr1 = create_purchase_receipt(po_id, date(2026, 6, 16),
                                       [PRLine(0, Decimal("60"))])
        post_purchase_receipt(pr1)
        assert get_stock_balance("ITEM-001") == Decimal("60")

        # Second receipt
        pr2 = create_purchase_receipt(po_id, date(2026, 6, 16),
                                       [PRLine(0, Decimal("40"))])
        post_purchase_receipt(pr2)
        assert get_stock_balance("ITEM-001") == Decimal("100")

    def test_stock_balance_unknown_item(self):
        assert get_stock_balance("NOEXIST") == Decimal("0")


class TestClosePO:
    def test_close_fully_received(self):
        po_id = create_purchase_order("SUP-001", date(2026, 6, 16),
                                       [POLine("ITEM-001", Decimal("100"), Decimal("10"))])
        submit_purchase_order(po_id)
        pr_id = create_purchase_receipt(po_id, date(2026, 6, 16),
                                         [PRLine(0, Decimal("100"))])
        post_purchase_receipt(pr_id)
        close_purchase_order(po_id)

    def test_receive_against_closed_rejected(self):
        po_id = create_purchase_order("SUP-001", date(2026, 6, 16),
                                       [POLine("ITEM-001", Decimal("100"), Decimal("10"))])
        submit_purchase_order(po_id)
        pr_id = create_purchase_receipt(po_id, date(2026, 6, 16),
                                         [PRLine(0, Decimal("100"))])
        post_purchase_receipt(pr_id)
        close_purchase_order(po_id)

        with pytest.raises(ValueError, match="Cannot receive"):
            create_purchase_receipt(po_id, date(2026, 6, 17), [PRLine(0, Decimal("1"))])
