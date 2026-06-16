"""CLI entry point for mini-erp-core."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from decimal import Decimal

from .db import get_conn
from .models import AccountType, JournalLine, POLine, PRLine, Item, Supplier
from .accounting import (
    create_account, post_journal_entry, get_account_balance, get_gl_entries,
)
from .purchasing import (
    create_item, create_supplier, create_purchase_order, submit_purchase_order,
    create_purchase_receipt, post_purchase_receipt, close_purchase_order,
    get_stock_balance,
)


def cmd_account_create(args):
    atype = getattr(AccountType, args.type.upper())
    acc = create_account(args.code, args.name, atype, args.parent, args.group)
    print(f"Account created: {acc.code} {acc.name} ({acc.type.value})")


def cmd_journal_post(args):
    data = json.loads(args.lines)
    lines = [
        JournalLine(
            l["account"], Decimal(str(l.get("debit", 0))),
            Decimal(str(l.get("credit", 0))), l.get("desc", "")
        )
        for l in data
    ]
    je_id = post_journal_entry(date.today(), args.memo, lines)
    print(f"JournalEntry #{je_id} posted")


def cmd_po_create(args):
    data = json.loads(args.items)
    items = [
        POLine(i["item"], Decimal(str(i["qty"])), Decimal(str(i["price"])))
        for i in data
    ]
    po_id = create_purchase_order(args.supplier, date.today(), items)
    print(f"PO #{po_id} created (Draft)")


def cmd_po_submit(args):
    submit_purchase_order(args.po_id)
    print(f"PO #{args.po_id} submitted")


def cmd_po_receive(args):
    data = json.loads(args.lines)
    lines = [PRLine(d["line"], Decimal(str(d["qty"]))) for d in data]
    pr_id = create_purchase_receipt(args.po_id, date.today(), lines)
    post_purchase_receipt(pr_id)
    print(f"PR #{pr_id} created and posted")


def cmd_po_close(args):
    close_purchase_order(args.po_id)
    print(f"PO #{args.po_id} closed")


def cmd_stock_balance(args):
    bal = get_stock_balance(args.item)
    print(f"{args.item}: {bal}")


def cmd_setup(args):
    """Initialize demo data."""
    create_item("MAT-001", "原材料A", standard_cost=Decimal("15"))
    create_item("MAT-002", "原材料B", standard_cost=Decimal("25"))
    create_supplier("SUP-001", "优质供应商", "李四")
    print("Demo data ready: 2 items, 1 supplier")


def main():
    parser = argparse.ArgumentParser(prog="mini-erp-core",
                                     description="Minimal ERP core — purchase-to-pay")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("account-create")
    p.add_argument("code")
    p.add_argument("name")
    p.add_argument("type", choices=["asset","liability","equity","income","expense"])
    p.add_argument("--parent")
    p.add_argument("--group", action="store_true")

    p = sub.add_parser("journal-post")
    p.add_argument("memo")
    p.add_argument("lines", help='JSON: [{"account":"1001","debit":100,"desc":"..."}]')

    p = sub.add_parser("po-create")
    p.add_argument("supplier")
    p.add_argument("items", help='JSON: [{"item":"MAT-001","qty":100,"price":10}]')

    p = sub.add_parser("po-submit"); p.add_argument("po_id", type=int)
    p = sub.add_parser("po-receive"); p.add_argument("po_id", type=int)
    p.add_argument("lines", help='JSON: [{"line":0,"qty":50}]')
    p = sub.add_parser("po-close"); p.add_argument("po_id", type=int)
    p = sub.add_parser("stock-balance"); p.add_argument("item")
    p = sub.add_parser("setup")

    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        return

    handlers = {
        "account-create": cmd_account_create,
        "journal-post": cmd_journal_post,
        "po-create": cmd_po_create,
        "po-submit": cmd_po_submit,
        "po-receive": cmd_po_receive,
        "po-close": cmd_po_close,
        "stock-balance": cmd_stock_balance,
        "setup": cmd_setup,
    }
    handlers[args.command](args)


if __name__ == "__main__":
    main()
