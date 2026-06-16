# Retrospect — mini-erp-core 项目审视

## Step 1: 可追溯性审计

### 正向 SPEC→CODE: 13/13 = 100% ✓
### 反向 CODE→SPEC: 14/16 = 87.5%
- `__init__.py`: 样板代码，可接受
- `__main__.py`: 未在 spec 中独立定义 CLI 函数规格（缺失），可接受——CLI 是 §1-§9 的参数化封装
- `.coverage`: 工具生成文件，不是代码

### 测试覆盖: 11/13 spec 条款有直接测试 = 84.6%

| 指标 | 值 | 目标 | 状态 |
|------|-----|------|:--:|
| 正向覆盖率 | 100% | 100% | ✅ |
| 反向覆盖率 | 87.5% | ≥95% | ❌ |
| 测试覆盖率（代码行） | 75% | ≥90% | ❌ |

## Step 2: 失误记录

### 失误1: `lastrowind` 拼写错误
- **根因**: 手工输入，Python 没有编译时检查 SQLite 方法名
- **影响**: 7/27 测试全挂（100% affected PR tests），但 bug 类型极度简单（运行时 AttributeError），3 秒修复
- **预防**: mypy 无法检查内部方法名；CI 中跑一遍测试即可拦截。**这不是 skill 设计问题，是没在 commit 前跑测试。**

### 失误2: __pycache__ + .coverage 误提交
- **根因**: 项目初始化时未包含完整 .gitignore
- **修复**: 2 次补充提交
- **预防**: `project-inspector.py` Phase 1 检查 .gitignore——但这个项目没跑 inspector。**工具存在但没被调用。**

### 失误3: __main__.py 0% 覆盖率
- **根因**: CLI 入口未纳入测试。和 md2blog 相同的问题。
- **不是失误，是已知设计权衡**: CLI 是 argparse 胶水，测试价值低。但覆盖率指标因此不达标。

## Step 3: 与 md2blog 项目的对比

| 维度 | md2blog (v0.1.0) | mini-erp-core (v0.2.1) | 变化 |
|------|:--:|:--:|:--:|
| 总耗时 | ~2h | ~30min | **4× faster** |
| 代码行 | 449 | 376 (src) | -16% |
| 测试数 | 32 | 27 | - |
| 覆盖率 | 88% | 75% | ↓ (CLI 未测) |
| ruff 问题 | 1 | 20 | ↑ (__main__.py 未清理) |
| __pycache__ 误提交 | 1次 | 2次 | **未改善** |
| Feynman 门禁 | 5/5 跳过 | 5/5 跳过 | **未改善** |
| session-log | 事后补 | 未开始 | **更差** |
| 项目规模 | 1 个 CLI 工具 | ERP 核心引擎（6 模块） | ↑ 复杂度 |
| commit 结构 | docs→docs→feat→chore→docs | docs→docs→feat→chore→docs | 一致 |
| 复式记账 | 无 | ✅ 借贷平衡 + GL 不可变 | ERP 核心能力的证据 |

## Step 4: Start / Stop / Continue

### Start
1. **commit 前跑测试**——`lastrowind` bug 如果在 commit 前跑了测试，永远不会被提交
2. **新项目初始化时跑 `project-inspector.py` Phase 1**——.gitignore/.coverage 问题可以零成本预防
3. **用 `--cov-fail-under=90` 拒绝 commit**——在 pre-commit-check 中已经配置了，但没安装到 `.git/hooks/`

### Stop
1. **不再事后补充 .gitignore**——放入项目骨架模板
2. **不再接受"CLI 不测"作为 75% 覆盖率的理由**——要么测试 CLI，要么从 coverage 统计中排除

### Continue
1. 5 阶段原子化 commit——4 次 commit 对应 4 个阶段，格式统一
2. spec→code 100% 正向覆盖率——两个项目都实现了
3. ADR 记录设计决策——5 ADR 全部在实现中落实，没有"设计写了但没用"

## Step 5: 新陷阱候选

### Trap-C03: 数据库方法名拼写错误无法静态检测
- **发现**: `lastrowind` vs `lastrowid`——Python 解释器在 import 时不检查方法名
- **症状**: 运行时 AttributeError，但只影响特定代码路径（创建 PR 时）
- **预防**: 提交前跑测试。静态分析工具无法拦截此类错误。

### Trap-C04: 项目初始化时的 .gitignore 不完整
- **发现**: 两个项目都出现了 __pycache__ 提交问题。mini-erp 还多了一个 .coverage
- **根因**: 项目骨架不包含"项目类型对应的完整 .gitignore"
- **预防**: `project-inspector.py` Phase 1 检查 + 项目模板包含完整 .gitignore
