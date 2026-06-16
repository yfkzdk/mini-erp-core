"""Purchasing module — Purchase Order, Purchase Receipt, Stock Ledger."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from .db import get_conn
from .models import (
    Item, Supplier, POLine, PurchaseOrder, POStatus,
    PRLine, PurchaseReceipt, StockLedger,
)


def create_item(code: str, name: str, uom: str = "pcs",
                standard_cost: Decimal = Decimal("0")) -> Item:
    conn = get_conn()
    conn.execute(
        "INSERT INTO item(code, name, uom, standard_cost) VALUES(?,?,?,?)",
        (code, name, uom, str(standard_cost))
    )
    conn.commit()
    return Item(code=code, name=name, uom=uom, standard_cost=standard_cost)


def create_supplier(code: str, name: str, contact: str = "") -> Supplier:
    conn = get_conn()
    conn.execute(
        "INSERT INTO supplier(code, name, contact) VALUES(?,?,?)",
        (code, name, contact)
    )
    conn.commit()
    return Supplier(code=code, name=name, contact=contact)


def create_purchase_order(supplier_code: str, date_obj: date,
                          items: list[POLine]) -> int:
    conn = get_conn()
    supplier = conn.execute(
        "SELECT code FROM supplier WHERE code=?", (supplier_code,)
    ).fetchone()
    if not supplier:
        raise ValueError(f"Supplier '{supplier_code}' not found")

    for item in items:
        it = conn.execute(
            "SELECT code FROM item WHERE code=?", (item.item_code,)
        ).fetchone()
        if not it:
            raise ValueError(f"Item '{item.item_code}' not found")

    total = sum(item.amount for item in items)

    cur = conn.execute(
        "INSERT INTO purchase_order(supplier_code, date, status, total_amount) "
        "VALUES(?,?,'Draft',?)",
        (supplier_code, date_obj.isoformat(), str(total))
    )
    po_id = cur.lastrowid

    for item in items:
        conn.execute(
            "INSERT INTO po_line(po_id, item_code, qty, unit_price, amount, received_qty) "
            "VALUES(?,?,?,?,?,?)",
            (po_id, item.item_code, str(item.qty), str(item.unit_price),
             str(item.amount), str(item.received_qty))
        )

    conn.commit()
    return po_id


def submit_purchase_order(po_id: int) -> None:
    conn = get_conn()
    po = conn.execute(
        "SELECT * FROM purchase_order WHERE id=?", (po_id,)
    ).fetchone()
    if not po:
        raise ValueError(f"PurchaseOrder {po_id} not found")
    if po["status"] != "Draft":
        raise ValueError(f"Cannot submit PO in '{po['status']}' status")
    conn.execute(
        "UPDATE purchase_order SET status='Submitted' WHERE id=?", (po_id,)
    )
    conn.commit()


def create_purchase_receipt(po_id: int, date_obj: date,
                            lines: list[PRLine]) -> int:
    conn = get_conn()
    po = conn.execute(
        "SELECT * FROM purchase_order WHERE id=?", (po_id,)
    ).fetchone()
    if not po:
        raise ValueError(f"PurchaseOrder {po_id} not found")
    if po["status"] not in ("Submitted", "Received"):
        raise ValueError(f"Cannot receive against PO in '{po['status']}' status")

    po_lines = conn.execute(
        "SELECT * FROM po_line WHERE po_id=? ORDER BY id", (po_id,)
    ).fetchall()

    # Validate lines
    for prl in lines:
        if prl.po_line_index < 0 or prl.po_line_index >= len(po_lines):
            raise ValueError(f"Invalid po_line_index: {prl.po_line_index}")
        po_line = po_lines[prl.po_line_index]
        already_received = Decimal(str(po_line["received_qty"]))
        if already_received + prl.received_qty > Decimal(str(po_line["qty"])):
            raise ValueError(
                f"Over-receipt on line {prl.po_line_index}: "
                f"{already_received} + {prl.received_qty} > {po_line['qty']}"
            )

    # Create PR
    cur = conn.execute(
        "INSERT INTO purchase_receipt(purchase_order_id, date, status) "
        "VALUES(?,?,'Draft')",
        (po_id, date_obj.isoformat())
    )
    pr_id = cur.lastrowid

    # PR lines
    for prl in lines:
        conn.execute(
            "INSERT INTO pr_line(pr_id, po_line_index, received_qty) VALUES(?,?,?)",
            (pr_id, prl.po_line_index, str(prl.received_qty))
        )

    # Update PO received_qty
    for prl in lines:
        po_line = po_lines[prl.po_line_index]
        old_received = Decimal(str(po_line["received_qty"]))
        new_received = old_received + prl.received_qty
        conn.execute(
            "UPDATE po_line SET received_qty=? WHERE id=?",
            (str(new_received), po_line["id"])
        )

    # Check if fully received
    updated_lines = conn.execute(
        "SELECT * FROM po_line WHERE po_id=? ORDER BY id", (po_id,)
    ).fetchall()
    all_received = all(
        Decimal(str(pl["received_qty"])) >= Decimal(str(pl["qty"]))
        for pl in updated_lines
    )
    if all_received:
        conn.execute(
            "UPDATE purchase_order SET status='Received' WHERE id=?", (po_id,)
        )

    conn.commit()
    return pr_id


def post_purchase_receipt(pr_id: int) -> int:
    """Post a purchase receipt: generate stock ledger + GL entries."""
    conn = get_conn()
    pr = conn.execute(
        "SELECT * FROM purchase_receipt WHERE id=?", (pr_id,)
    ).fetchone()
    if not pr:
        raise ValueError(f"PurchaseReceipt {pr_id} not found")
    if pr["status"] != "Draft":
        raise ValueError(f"PR {pr_id} already posted")

    po_id = pr["purchase_order_id"]
    pr_lines = conn.execute(
        "SELECT * FROM pr_line WHERE pr_id=?", (pr_id,)
    ).fetchall()
    po_lines = conn.execute(
        "SELECT * FROM po_line WHERE po_id=? ORDER BY id", (po_id,)
    ).fetchall()
    posting_date = date.fromisoformat(pr["date"])

    # Ensure inventory and GR/IR accounts exist
    _ensure_default_accounts(conn)

    # Generate stock ledger (IN) + GL lines for each PR line
    total_amount = Decimal("0")
    from .accounting import post_journal_entry
    from .models import JournalLine

    gl_lines: list[JournalLine] = []

    for pr_line in pr_lines:
        po_line = po_lines[pr_line["po_line_index"]]
        item_code = po_line["item_code"]
        qty = Decimal(str(pr_line["received_qty"]))
        unit_price = Decimal(str(po_line["unit_price"]))
        amount = qty * unit_price
        total_amount += amount

        # Stock Ledger entry
        prev = conn.execute(
            "SELECT COALESCE(SUM(qty_change),0) as bal FROM stock_ledger WHERE item_code=?",
            (item_code,)
        ).fetchone()
        prev_bal = Decimal(str(prev["bal"])) if prev else Decimal("0")
        new_bal = prev_bal + qty

        conn.execute(
            "INSERT INTO stock_ledger(item_code, qty_change, balance_qty, "
            "reference_type, reference_id, posting_date) VALUES(?,?,?,?,?,?)",
            (item_code, str(qty), str(new_bal), "PurchaseReceipt", pr_id, pr["date"])
        )

        # GL: Dr Inventory, Cr GR/IR (Goods Received / Invoice Received)
        gl_lines.append(JournalLine(
            account_code="1403",  # Inventory
            debit=amount,
            description=f"PR#{pr_id} {item_code}"
        ))
        gl_lines.append(JournalLine(
            account_code="2202",  # GR/IR (应付暂估)
            credit=amount,
            description=f"PR#{pr_id} {item_code}"
        ))

    # Post the auto-generated journal entry
    if gl_lines:
        post_journal_entry(posting_date, f"Auto-generated from PR#{pr_id}", gl_lines)

    # Mark PR as posted
    conn.execute("UPDATE purchase_receipt SET status='Posted' WHERE id=?", (pr_id,))
    conn.commit()
    return pr_id


def close_purchase_order(po_id: int) -> None:
    conn = get_conn()
    po = conn.execute("SELECT * FROM purchase_order WHERE id=?", (po_id,)).fetchone()
    if not po:
        raise ValueError(f"PurchaseOrder {po_id} not found")
    if po["status"] != "Received":
        raise ValueError(f"Cannot close PO in '{po['status']}' status")
    conn.execute("UPDATE purchase_order SET status='Closed' WHERE id=?", (po_id,))
    conn.commit()


def get_stock_balance(item_code: str) -> Decimal:
    conn = get_conn()
    row = conn.execute(
        "SELECT balance_qty FROM stock_ledger WHERE item_code=? "
        "ORDER BY id DESC LIMIT 1", (item_code,)
    ).fetchone()
    if row is None:
        return Decimal("0")
    return Decimal(str(row["balance_qty"]))


def _ensure_default_accounts(conn) -> None:
    """Ensure required default accounts exist."""
    defaults = [
        ("1001", "库存现金", "Asset", None, 0),
        ("1403", "库存商品", "Asset", None, 0),
        ("2202", "应付暂估", "Liability", None, 0),
        ("5001", "主营业务收入", "Income", None, 0),
        ("5401", "主营业务成本", "Expense", None, 0),
    ]
    for code, name, atype, parent, is_group in defaults:
        conn.execute(
            "INSERT OR IGNORE INTO account(code, name, type, parent_code, is_group) "
            "VALUES(?,?,?,?,?)",
            (code, name, atype, parent, is_group)
        )
