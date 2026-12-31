# DataControl

DataControl is a self-contained data-asset service portal and DataAgent product. The repository owns the Vue product UI, FastAPI Portal, unified search, relationship analysis and the embedded DataAgent subsystem under `agent/`.

## 2026-12-31 · 门户 V4 验收

关闭旧服务后运行 `Start-Windows.cmd` 或 `Start-Mac.command`，沿用现有样本和审批进度。以下检查使用有相应权限的演练身份。

1. 首页搜索 `绿色贷款`，回车打开跨类型检索，关闭后仍在首页。打开数据集目录，检查分层、字段详情、血缘和常用 SQL。我的收藏与个人中心在右上角用户菜单，报送查询可从首页的全部表项进入。
2. 指标库默认直接检索。在统计日 `2026-09-30` 搜索 `GREEN_BALANCE`，打开后复制口径并返回。从横幅进入指标驾驶舱，切换近 7 天与 30 天，按业务或类型下钻。统计日决定可见版本，活动窗口以当前 UTC 日为准。访问按每人每指标每天去重，使用按成功复制口径、参与对比和点击定位结果分别计数。使用记录从更新后积累，不回填历史。
3. 数据概览切换数据集与字段，点击矩阵单元格核对业务目录和数仓层级。期间变化、历史快照与影响仍在下方。
4. 在新建演练样本中，打开码表的正式版本库，以 `2026-11-30` 查看 `DC-AREA`，搜索 `A01-01-001` 并定位到三级节点。已有样本不会被改写。需要独立样本时可在启动前将 `DC_DEMO_HOME` 指向新的空目录。管理端支持按制表符粘贴码值、含义和可选的父级码值，根节点的父级留空。

## 2026-12-30 · 版本、复用案例、历史快照与字段用途

[本轮操作与验收](docs/v2/business-governance.md) · 新建演练样本请运行 Refresh，保留原审批进度请运行 Start。正式版本库支持按适用日核对标准、码表和制度。指标案例会复查当期表样和候选版本。历史快照按业务还原资产进出与修订。可从 `DWS_LOAN_MONTHLY` 验收字段分类、日期和分区自动带入 MaxCompute 草案。

## 按业务使用组织门户

[七条业务路径、统计口径与验收样例](docs/v2/business-workflows-20261230.md)

首页按回车检索六类对象，按业务找表请进资产目录。指标库可用同一需求比较期末、日均和季末存款余额。标准查引用差异，码表可在本页比对 Excel 两版编码，制度按当期表项追到报送专题。管理人员可选期间查看各业务新增、变更和涉及的表，从任务与成果导出个人已复核的核对单。

## 2026-12-29 · 组织门户与 Data Agent 验收

[本轮改动、桌面操作与验收边界](docs/v2/review-remediation-20261229.md) · [Agent 任务并发与恢复](docs/v2/agent-admission.md) · [真实模型评测](docs/v2/P1-P2-live-acceptance.md)

启动后先搜 `绿色贷款 余额`，在 `DWS_GREEN_MONTHLY` 查看两级字段血缘。三表草案请先完成季度关联复核，再用 `2026-09-30` 生成两份字段映射。旧样本用 Start 保留审批进度。

## Native deployment track · 2026-12-25

[字段血缘、业务指标检索与排名、ADS 复用验收](docs/v2/metric-library.md) · [本轮表详情与 F01–F16、R01–R04 复验清单](docs/v2/native-recovery.md) · [Mac 与 Windows 双击启动及样本验收](docs/v2/native-desktop.md) · [原生版全阶段验收清单与操作指引](docs/v2/native-phases-acceptance.md) · [统一开发计划](docs/v2/native-implementation.md) · [Linux 预发布](deploy/linux/portal-staging.md) · [现场签收](docs/v2/native-signoff.md)

指标库可按业务体系和主题检索。用 `绿色 机构 ADS_GREEN_REPORT` 核对固定报表位置，打开详情后查看访问排名。表详情复验请先搜 `DWS_GREEN_MONTHLY`。点表名看整页，点命中的字段可直达字段详情，单独的“速览”保留在列表。验收可展开字段区和关系工作区。复用旧样本时请先停掉旧服务，使用新版 Start。

原生修复分支 `feature/native-detail-recovery-20261224` 已接入报送版本、三人审批、按期比较、组织范围内的指引及独立任务。个人验收请在更新后的仓库根目录双击 `Start-Mac.command` 或 `Start-Windows.cmd`。第一次联网自动准备环境，直接进入数据资产门户首页。右上角头像可切换身份或进入管理中心。日后沿用独立样本。停止后双击对应的 `Refresh` 文件可保留旧目录并重新演练。源码版首次运行还需从 npm 构建前端。正式启动仍关闭，不接业务数据库，不执行生产 SQL。下列历史启动说明不适用于新组织预发布。

## Historical phase
P2 is frozen on `main`. PR #4 on `feature/p3-intelligence-relations` remains a draft while the project completes the first post-P3 hardening increment, **Next-P0: trusted core**.

The branch already contains the P3 code path for unified search, relationship analysis and intelligent Q&A. `Hunter-ZK/DataAgent-dsh@f04e266c6fe93e6e89d7e4b5c6e31128082a8c96` is the pinned migration/provenance baseline only; DataControl does not clone or import that repository at runtime.

Next-P0 tightens the contract before merge: untrusted questions cross into dsh through stdin instead of process arguments; displayed SQL is bound to the exact `validate_sql` evidence call; static validation separates SQL correctness from operation risk and execution permission; the intelligent-Q&A UI renders explicit validation states; CI includes a deterministic stub-model full-chain gate in addition to cross-platform unit/build jobs. Real-model and user product acceptance remain separate gates.

## Repository architecture
```text
DataControl/
├── web/                 Vue 3 + TypeScript product UI
├── backend/             FastAPI Portal: assets/search/relations/auth/agent gateway client
├── agent/               embedded DataAgent: dsh + Gateway + MCP + Agent3 Core + Skills/Guard
├── samples/             synthetic data generators
├── scripts/             setup, verification, deterministic/real-model acceptance and startup helpers
├── docs/                product and architecture decisions
└── .github/             Portal/Web/Agent cross-platform CI
```

## Runtime boundary
```text
Vue
 -> Portal FastAPI                    :8000
 -> Embedded Agent Gateway            :8910
 -> dsh headless session
 -> Agent3 MCP                        :8900
 -> Agent3 Core
 -> Portal read-only HTTP facts
```

Portal and Agent run as separate processes and stay isolated by HTTP/MCP contracts, but they share the repository-local `.venv`. The supported Python range is `>=3.13,<3.15`; Python 3.14 is not required. Agent3 never imports Portal database models and never opens the Portal database directly. dsh owns the model loop; MCP remains a thin protocol adapter.

## Current capabilities
- unified search across datasets, fields, metrics, code tables, standards, word roots and statistical systems;
- search suggestions, highlighting and facets;
- multi-hop relationship expansion, directed path lookup and downstream impact analysis;
- DataAgent source embedded in `DataControl/agent`;
- dsh browser and `dataagent-headless` profiles;
- Portal -> Agent Gateway -> dsh -> MCP -> Agent3 Core session path;
- resumable dsh sessions via `sessionId`;
- Agent tool activity, evidence, generated SQL and validation shown without exposing hidden reasoning;
- query/DML/DDL/access-control SQL classified independently from risk, while execution permission remains false;
- deterministic stub-model full-chain acceptance plus a separate local real-model acceptance script.

## Trusted SQL boundary
DataControl treats **validity**, **risk** and **execution** as different concepts.

- Generated SQL may be query, DML, DDL or access-control SQL when the static validator understands the statement class.
- Static validation checks parseability, visible metadata, governed metric semantics and current MaxCompute-specific rules.
- Mutating or destructive statements carry explicit risk/advisory metadata; they are not made invalid merely because they mutate data.
- `execution_allowed` remains `false` for every statement class. DataControl does not execute production SQL.
- DuckDB or other synthetic/desensitized execution is evaluation-only and is not exposed as a production MCP execution tool.
- A SQL card may claim validation only when the displayed SQL and validation result are bound to the same `validate_sql` call.

The current validator improves CTE/alias handling but is not yet a complete MaxCompute semantic compiler. Partition metadata, `MAX_PT` policy and broader statement-specific rules remain later semantic-model work.

## Safety boundary
- the user-facing asset portal is read-only;
- MCP is a thin adapter, not business Core;
- dsh owns the open-ended agent loop;
- untrusted user questions are sent to headless dsh via stdin rather than embedded in its process command arguments;
- SQL generation/validation are allowed, production SQL execution is not;
- hidden model reasoning is discarded at the Gateway and never returned to Portal/UI;
- dsh telemetry, session upload and web tools remain disabled in the current DataAgent profile;
- the Guard plugin is defense in depth, not the sole security boundary.

## Windows one-command launcher and npm repair

Use `start.bat` from the DataControl repository root. It checks installed
Portal, frontend, and Agent dependencies and only runs missing setup; daily
starts skip reinstallation. It also recognizes:

```bat
start.bat           REM automatically set up if needed, then start
start.bat setup     REM setup only (do not start services)
start.bat repair    REM repair Agent npm dependencies and start
start.bat stop      REM stop stale DataControl services
```

Store `DEEPSEEK_API_KEY=your_key_here` in the git-ignored local `.env`
file (or provide the key via environment variables) for real-model queries.
Never commit your key. Keep `.env` private.

Windows `TAR_ENTRY_ERROR`, `ENOENT`, and `.DELETE.*` during dsh npm
installation indicate a failed/locked dependency tree. Stop overlapping npm
processes and run `start.bat repair`. Repair only removes
`agent/dsh/node_modules`, not your Python environment, sample database,
old dsh sessions, or tracked source code. Installation logs are kept at
`.local/npm-dsh.stderr.log` and `.local/npm-dsh.stdout.log`.
Dependency install scripts are permitted by pinned `allowScripts` entries for the five
reviewed transitive packages required by dsh 0.2.1-rc.3; unreviewed scripts
remain blocked on npm versions that enforce approval. Never run broad
`approve --all` or disable lifecycle script protection. The installer now
captures a reliable Windows child-process exit code and includes both stdout
and stderr when installation fails.
The setup lock prevents parallel installer runs, and npm has an explicit
timeout rather than silently blocking forever.

## Development quick start
The normal setup uses one Python environment for Portal and Agent. Use Python 3.13 or 3.14.

### Windows
```powershell
.\scripts\setup-dev.ps1
$env:DEEPSEEK_API_KEY = "sk-..."   # required only for real Agent queries
.\scripts\start-dev.ps1
```

To stop stale DataControl listeners safely:

```powershell
.\scripts\stop-dev.ps1
```

### macOS / Linux

Recommended one-command launcher (first start installs missing dependencies, later
starts reuse them):

```bash
bash start.sh          # setup if needed, then start Portal + Agent + Vue
bash start.sh setup    # setup only; no services started
bash start.sh repair   # repair Agent, then start
bash start.sh stop     # stop stale DataControl backend services
```

Requires Node.js 24+ and Python 3.13/3.14. On macOS, Homebrew users can install
`python@3.14` and `node@24`. The start script can read
`DEEPSEEK_API_KEY=...` from the private, git-ignored `.env`, without sourcing
the file as shell commands. It also refreshes outdated Harness standard/multi
profiles and applies Alembic schema upgrades without reseeding local data.

For a full manual Mac checklist, see
[docs/mac-manual-acceptance.md](docs/mac-manual-acceptance.md).


To stop stale DataControl listeners safely:

```bash
bash scripts/stop-dev.sh
```

If Portal/Web are already installed and only Agent dependencies are missing, run `scripts/setup-agent.sh` or `scripts/setup-agent.ps1`; these scripts reuse `.venv` instead of creating a second Python runtime.

Services:
- Portal API: `http://127.0.0.1:8000`
- Vue UI: `http://127.0.0.1:5173`
- Agent3 MCP: `http://127.0.0.1:8900/mcp`
- Embedded Agent Gateway: `http://127.0.0.1:8910`

`start-dev` validates the shared Python runtime and automatically bootstraps missing Agent dependencies/profile before starting the services.

## Verification
Repository-only checks do not require a real model API key:

```powershell
.\scripts\verify.ps1
```

or:

```bash
bash scripts/verify.sh
```

CI also runs `scripts/p0_stub_e2e.py` against `scripts/stub_llm.py` to exercise Portal -> Gateway -> dsh -> MCP -> Agent3 without external model credentials.

For the local real-model gate, start DataControl with `DEEPSEEK_API_KEY` set and then run in another terminal:

```powershell
.\.venv\Scripts\python.exe scripts\p3_agent_acceptance.py
```

or:

```bash
.venv/bin/python scripts/p3_agent_acceptance.py
```

A passing run writes local real-model evidence to `.local/p3-agent-acceptance.json`. The evidence is machine-local and is not a substitute for CI or user visual/functional acceptance.

### 隔离运行后端回归

在仓库根目录，使用已安装开发依赖的 Python 3.13 或 3.14 环境运行
`python scripts/test_portal.py`。脚本新建临时 SQLite 库和检索索引，依次运行 Alembic 迁移、
合成语料初始化和后端测试，结束后回收临时目录。直接运行 pytest 仅适用于已准备好语料的独立测试库。
PostgreSQL 专项测试另走 `scripts/check_postgres.py`。
