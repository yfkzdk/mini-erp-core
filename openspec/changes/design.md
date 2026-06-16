# Design — mini-erp-core 架构设计

## 1. 模块分解

```
src/mini_erp_core/
├── __init__.py       # 版本
├── __main__.py       # CLI (argparse, 6 commands)
├── db.py             # SQLite schema + connection (singleton)
├── models.py         # 纯数据模型(dataclass)，无行为
├── accounting.py     # COA CRUD + JournalEntry + GLEntry + balance
└── purchasing.py     # PO + PR + StockLedger
```

### 依赖方向

```
__main__ → accounting → models → db
        → purchasing  → models → db
```

单向，无循环。models 只依赖 Python 标准库。db 是最底层模块。

## 2. 数据模型 (dataclass)

```
Account:
  code: str
  name: str
  type: AccountType(Enum: Asset/Liability/Equity/Income/Expense)
  parent_code: Optional[str]
  is_group: bool

JournalLine:
  account_code: str
  debit: Decimal
  credit: Decimal
  description: str

JournalEntry:
  id: Optional[int]
  date: date
  memo: str
  status: str  # "Draft" | "Posted"
  lines: list[JournalLine]

GLEntry:
  id: Optional[int]
  journal_entry_id: int
  account_code: str
  debit: Decimal
  credit: Decimal
  posting_date: date

Item:
  code: str
  name: str
  uom: str
  standard_cost: Decimal

Supplier:
  code: str
  name: str
  contact: str = ""

POLine:
  item_code: str
  qty: Decimal
  unit_price: Decimal
  amount: Decimal
  received_qty: Decimal = Decimal("0")

PurchaseOrder:
  id: Optional[int]
  supplier_code: str
  date: date
  status: str  # Draft/Submitted/Received/Closed
  items: list[POLine]
  total_amount: Decimal

PRLine:
  po_line_index: int
  received_qty: Decimal

PurchaseReceipt:
  id: Optional[int]
  purchase_order_id: int
  date: date
  status: str  # Draft/Posted
  items: list[PRLine]

StockLedger:
  id: Optional[int]
  item_code: str
  qty_change: Decimal
  balance_qty: Decimal
  reference_type: str
  reference_id: int
  posting_date: date
```

## 3. ADR — 架构决策

### ADR-1: SQLite + WAL

**决策**: SQLite WAL 模式。零外部依赖。WAL 提供读写并发。单文件数据库。

**备选方案**:
- PostgreSQL: 太重，需要外部进程
- 纯 JSON 文件: 不保证事务完整性和不变量约束
- 内存 dict: 不可持久化

### ADR-2: db 层直写 SQL，不用 ORM

**决策**: 直接写 SQL，通过 db.py 提供统一的 execute/query 接口。

**备选方案**:
- SQLAlchemy: 对于 800 行项目太重
- Peewee: 增加依赖，为简单查询增加抽象层

### ADR-3: dataclass 作为纯数据载体

**决策**: models.py 中的类只承载数据，不包含业务逻辑。所有业务逻辑在 accounting.py 和 purchasing.py 中。

**理由**:
- 分离数据和行为——方便测试
- 数据库行 → dataclass 转换放在 db.py
- 不变量约束放在 accounting.py/purchasing.py 的 service 函数中

### ADR-4: 事件溯源 — GL 和 StockLedger 只追加

**决策**: GLEntry 和 StockLedger 表只 INSERT，不 UPDATE，不 DELETE。

**理由**:
- ERP 核心要求——所有财务和库存变动的完整审计追踪
- 余额通过查询最新记录计算，不存储余额快照(但 StockLedger 存储 balance_qty for performance)

### ADR-5: CLI 6 命令

```
account-create <code> <name> <type> [--parent <code>] [--group]
journal-post <date> <memo> <lines_json>
po-create <supplier> <items_json>
po-submit <po_id>
po-receive <po_id> <pr_lines_json>
po-close <po_id>
stock-balance <item_code>
```

## 4. 数据库 Schema

```sql
CREATE TABLE account (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    type TEXT NOT NULL,  -- CHECK IN ('Asset','Liability','Equity','Income','Expense')
    parent_code TEXT,
    is_group INTEGER DEFAULT 0,
    FOREIGN KEY (parent_code) REFERENCES account(code)
);

CREATE TABLE journal_entry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    memo TEXT,
    status TEXT DEFAULT 'Draft'  -- CHECK IN ('Draft','Posted')
);

CREATE TABLE journal_line (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    journal_entry_id INTEGER NOT NULL,
    account_code TEXT NOT NULL,
    debit DECIMAL DEFAULT 0,
    credit DECIMAL DEFAULT 0,
    description TEXT,
    FOREIGN KEY (journal_entry_id) REFERENCES journal_entry(id),
    FOREIGN KEY (account_code) REFERENCES account(code)
);

CREATE TABLE gl_entry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    journal_entry_id INTEGER NOT NULL,
    account_code TEXT NOT NULL,
    debit DECIMAL DEFAULT 0,
    credit DECIMAL DEFAULT 0,
    posting_date TEXT NOT NULL
);

CREATE TABLE item (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    uom TEXT DEFAULT 'pcs',
    standard_cost DECIMAL DEFAULT 0
);

CREATE TABLE supplier (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    contact TEXT DEFAULT ''
);

CREATE TABLE purchase_order (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    supplier_code TEXT NOT NULL,
    date TEXT NOT NULL,
    status TEXT DEFAULT 'Draft',
    total_amount DECIMAL DEFAULT 0,
    FOREIGN KEY (supplier_code) REFERENCES supplier(code)
);

CREATE TABLE po_line (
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

CREATE TABLE purchase_receipt (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    purchase_order_id INTEGER NOT NULL,
    date TEXT NOT NULL,
    status TEXT DEFAULT 'Draft',
    FOREIGN KEY (purchase_order_id) REFERENCES purchase_order(id)
);

CREATE TABLE pr_line (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pr_id INTEGER NOT NULL,
    po_line_index INTEGER NOT NULL,
    received_qty DECIMAL NOT NULL,
    FOREIGN KEY (pr_id) REFERENCES purchase_receipt(id)
);

CREATE TABLE stock_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_code TEXT NOT NULL,
    qty_change DECIMAL NOT NULL,
    balance_qty DECIMAL NOT NULL,
    reference_type TEXT NOT NULL,
    reference_id INTEGER NOT NULL,
    posting_date TEXT NOT NULL
);
```

## 5. 预计代码量

| 模块 | 预计行数 |
|------|:--:|
| models.py | 80 |
| db.py | 80 |
| accounting.py | 150 |
| purchasing.py | 180 |
| __main__.py | 80 |
| __init__.py | 5 |
| **合计** | **~575** |
