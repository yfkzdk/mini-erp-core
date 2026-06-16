"""Pure data models — dataclass carriers, no business logic."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Optional


class AccountType(str, Enum):
    ASSET = "Asset"
    LIABILITY = "Liability"
    EQUITY = "Equity"
    INCOME = "Income"
    EXPENSE = "Expense"


class POStatus(str, Enum):
    DRAFT = "Draft"
    SUBMITTED = "Submitted"
    RECEIVED = "Received"
    CLOSED = "Closed"


@dataclass
class Account:
    code: str
    name: str
    type: AccountType
    parent_code: Optional[str] = None
    is_group: bool = False


@dataclass
class JournalLine:
    account_code: str
    debit: Decimal = Decimal("0")
    credit: Decimal = Decimal("0")
    description: str = ""


@dataclass
class JournalEntry:
    date: date
    memo: str = ""
    status: str = "Draft"
    lines: list[JournalLine] = field(default_factory=list)
    id: Optional[int] = None


@dataclass
class GLEntry:
    journal_entry_id: int
    account_code: str
    debit: Decimal
    credit: Decimal
    posting_date: date
    id: Optional[int] = None


@dataclass
class Item:
    code: str
    name: str
    uom: str = "pcs"
    standard_cost: Decimal = Decimal("0")


@dataclass
class Supplier:
    code: str
    name: str
    contact: str = ""


@dataclass
class POLine:
    item_code: str
    qty: Decimal
    unit_price: Decimal
    amount: Decimal = Decimal("0")
    received_qty: Decimal = Decimal("0")
    id: Optional[int] = None

    def __post_init__(self):
        if self.amount == Decimal("0") and self.qty > 0:
            self.amount = self.qty * self.unit_price


@dataclass
class PurchaseOrder:
    supplier_code: str
    date: date
    status: POStatus = POStatus.DRAFT
    items: list[POLine] = field(default_factory=list)
    total_amount: Decimal = Decimal("0")
    id: Optional[int] = None

    def __post_init__(self):
        if self.total_amount == Decimal("0") and self.items:
            self.total_amount = sum(item.amount for item in self.items)


@dataclass
class PRLine:
    po_line_index: int
    received_qty: Decimal


@dataclass
class PurchaseReceipt:
    purchase_order_id: int
    date: date
    status: str = "Draft"
    items: list[PRLine] = field(default_factory=list)
    id: Optional[int] = None


@dataclass
class StockLedger:
    item_code: str
    qty_change: Decimal
    balance_qty: Decimal
    reference_type: str
    reference_id: int
    posting_date: date
    id: Optional[int] = None
