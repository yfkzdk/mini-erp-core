# mini-erp-core — 形式化规格

## 目标

实现一个采购到付款(Purchase-to-Pay)的最小子集 ERP 核心引擎。输入采购订单和收货信息，自动生成库存流水和会计凭证。零外部依赖(Python 标准库 + SQLite)。

成功标准: 创建一个采购订单 → 收货 → 自动生成正确的库存流水和会计凭证。

## 边界

### 范围内
- 会计科目表 (Chart of Accounts) — 层级树，5 种类型
- 记账凭证 (Journal Entry) — 多行分录，借贷平衡强制
- 总账分录 (GL Entry) — 不可变，凭证提交后自动生成
- 商品主数据 (Item) — 编码/名称/单位/标准成本
- 供应商主数据 (Supplier) — 名称/联系人
- 采购订单 (Purchase Order) — 状态机: 草稿→已提交→已收货→已关单
- 采购收货 (Purchase Receipt) — 收货时自动生成库存流水和 GL 分录
- 库存流水 (Stock Ledger) — 不可变，每次出入库追加记录
- CLI 入口: `python -m mini_erp_core <command>`

### 范围外
- 销售/CRM/制造/HR/项目管理
- 多币种/多公司
- 审批工作流
- Web UI
- 发票/付款核销
- 批次/序列号追踪
- 税计算

### 非功能性约束
- Python 3.10+，SQLite(WAL 模式)
- 单次操作 < 100ms
- 源码 800 行以内
- 分支覆盖率 ≥90%

## 数据模型

### Account (会计科目)
```
code: str           # 科目编码 "1001"
name: str           # 科目名称 "库存现金"
type: enum          # Asset/Liability/Equity/Income/Expense
parent_code: str?   # 父科目编码(null=根科目)
is_group: bool      # 是否为组(非叶子节点)
```

### JournalEntry (记账凭证)
```
id: int
date: date
memo: str
status: enum        # Draft/Posted
lines: [JournalLine]

不变量:
  sum(lines.debit) == sum(lines.credit) if status == Posted
  Posted 状态不可回退到 Draft
```

### JournalLine (凭证行)
```
account_code: str
debit: Decimal      # 借方金额 ≥0
credit: Decimal     # 贷方金额 ≥0
description: str
```

### GLEntry (总账分录, 不可变)
```
id: int
journal_entry_id: int
account_code: str
debit: Decimal
credit: Decimal
posting_date: date
```

### Item (商品)
```
code: str
name: str
uom: str            # 单位 (pcs/kg/m)
standard_cost: Decimal
```

### Supplier (供应商)
```
code: str
name: str
contact: str
```

### PurchaseOrder (采购订单)
```
id: int
supplier_code: str
date: date
status: enum        # Draft→Submitted→Received→Closed
items: [POLine]
total_amount: Decimal
```

### POLine (采购订单行)
```
item_code: str
qty: Decimal
unit_price: Decimal
amount: Decimal         # = qty × unit_price
received_qty: Decimal   # 累计收货量
```

### PurchaseReceipt (采购收货)
```
id: int
purchase_order_id: int
date: date
items: [PRLine]
status: enum        # Draft→Posted
```

### PRLine (收货行)
```
po_line_index: int
received_qty: Decimal
```

### StockLedger (库存流水, 不可变)
```
id: int
item_code: str
qty_change: Decimal     # 正=入库, 负=出库
balance_qty: Decimal    # 变动后余额
reference_type: str     # "PurchaseReceipt"
reference_id: int
posting_date: date
```

## 核心不变量

1. **借贷平衡**: JournalEntry 提交时 sum(debit) == sum(credit) —— 否则拒绝提交
2. **GL 不可变**: GLEntry 只追加不修改不删除
3. **库存连续性**: balance_qty_after = balance_qty_before + qty_change
4. **采购收货联动**: PurchaseReceipt 提交时 → 自动生成 StockLedger(IN) + GL(Dr 库存, Cr 应付暂估)
5. **订单状态一致性**: PO.received_qty ≤ PO.qty。全部收货后 status → Received
6. **层级一致性**: 科目树的父节点 is_group=True，叶子节点 is_group=False
7. **确定性**: 相同输入始终产生相同的 GL 分录和库存流水

## 函数规格

### create_account(code, name, type, parent_code, is_group)
```
前置: code 唯一, type ∈ {Asset/Liability/Equity/Income/Expense}
      parent_code 存在于 COA 中 且 parent.is_group=True
      is_group=True → 无子节点时才可以转 group
后置: 持久化 Account 记录
异常: ValueError — 前置条件不满足
```

### post_journal_entry(lines: [JournalLine])
```
前置: lines 非空
      所有 account_code 存在于 COA 且 is_group=False
      sum(debit) == sum(credit)
后置: 创建 JournalEntry(status=Posted)
      为每行创建 GLEntry(不可变)
      返回 journal_entry_id
异常: ValueError — 借贷不平行 或 科目不存在
```

### create_purchase_order(supplier, items)
```
前置: supplier 存在, items 非空, 每个 item 存在
后置: 创建 PO(status=Draft)
      返回 po_id
```

### submit_purchase_order(po_id)
```
前置: PO exists and status == Draft
后置: status → Submitted。可以开始收货。
异常: ValueError — 前置条件不满足
```

### create_purchase_receipt(po_id, lines)
```
前置: PO exists and status ∈ {Submitted, Received}
      每个 line 的 qty > 0
      PO 行已收货量 + 本次收货量 ≤ 订单量
后置: 创建 PR(status=Draft), PR 提交后:
      - 更新 PO.received_qty
      - 创建 StockLedger(qty_change=+received_qty)
      - 创建 JournalEntry(Dr 库存, Cr 应付暂估)
      - 如果所有行收完 → PO.status=Received
返回 pr_id
异常: ValueError — 前置条件不满足
```

### close_purchase_order(po_id)
```
前置: PO exists and status == Received
后置: status → Closed
```

### get_stock_balance(item_code)
```
前置: item 存在
后置: 返回当前库存余额 (最新的 StockLedger.balance_qty)
```

## 测试场景

| ID | 场景 | 输入 | 期望 |
|----|------|------|------|
| T1 | 创建科目树 | 根科目+3个子科目 | 持久化, 层级正确 |
| T2 | 借贷不平衡拒单 | debit≠credit | ValueError |
| T3 | 正常记账 | 正确借贷分录 | 返回 je_id, GL 生成 |
| T4 | GL 不可变 | 尝试修改已过账 GL | 拒绝(无修改接口) |
| T5 | 创建采购订单 | 有效 supplier+items | PO status=Draft |
| T6 | 提交采购订单 | T5的PO | status→Submitted |
| T7 | 部分收货 | 收50%的量 | PO.received_qty更新, StockLedger正确 |
| T8 | 全部收货 | 收剩余50% | PO.status→Received, 库存正确 |
| T9 | 超额收货拒绝 | 收货量>订单量 | ValueError |
| T10 | 收货生成GL | T7的PR提交 | Dr库存 Cr应付暂估, 借贷平衡 |
| T11 | CLOSED后拒收 | PO已Closed | ValueError |
| T12 | 收未提交PO | PO status=Draft | ValueError |
| T13 | get_stock_balance | T7后查询 | 返回值=收货量 |
| T14 | 多层BOM收货 | 2行PO各不同商品 | 各自库存余额正确 |
| T15 | 库存连续追加 | 2次收货 | 第2次余额 = 第1次余额 + 第2次收货量 |
| T16 | 科目层级约束 | is_group=False作父科目 | ValueError |

## 项目结构

```
mini-erp-core/
├── src/mini_erp_core/
│   ├── __init__.py
│   ├── __main__.py          # CLI entry
│   ├── models.py            # 所有数据模型(Account/PO/PR/StockLedger/GLEntry)
│   ├── accounting.py        # COA+JournalEntry+GL+balance
│   ├── purchasing.py        # PO+PR+stock
│   └── db.py                # SQLite connection + schema
├── tests/
│   ├── test_accounting.py
│   └── test_purchasing.py
├── config/quality-gates.yml
└── openspec/changes/proposal.md
```
