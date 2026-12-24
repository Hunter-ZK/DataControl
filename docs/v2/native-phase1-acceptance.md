# 原生版第一阶段验收手册

2026-12-24 · [统一计划和签收条件](native-implementation.md) · [Linux 预发布操作](../../deploy/linux/portal-staging.md)

本次验收覆盖 1A 应用库与运行环境、1B 部门授权检索、1C Agent 基础纠偏。建议先做第 2 节看真实页面，再做第 3 节查自动结果。已具备合成数据复验条件。所有生产开关保持关闭。

## 1　准备独立验证目录

首次用下列方式取分支。已有同名目录时不要覆盖。已有仓库也可在无未保存改动的前提下使用 `git fetch origin`、`git switch feature/native-production-phase1-20261224`、`git pull --ff-only`。先核对分支名和提交号。

```bash
git clone --single-branch --branch feature/native-production-phase1-20261224 https://github.com/Hunter-ZK/DataControl.git DataControl-native-check
cd DataControl-native-check
git log -1 --oneline
node --version
```

使用 Python 3.13 或 3.14、Node 24.9 以上的 24 系列与 npm。保留本机原项目和数据库。关闭占用 5173、5174、8000 的开发服务。先在开发机安装，离线部署按独立手册准备依赖。不要传入真实用户凭据、业务库地址或模型密钥。

**Windows PowerShell**

```powershell
py -3.13 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -e ".[dev,postgres]" -e "./agent[all,dev]"
& $python scripts/verify_native_phase1.py --install-js --browser
```

**Linux / macOS**

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install -e ".[dev,postgres]" -e "./agent[all,dev]"
.venv/bin/python scripts/verify_native_phase1.py --install-js --browser
```

只装了 3.14 时将上面创建虚拟环境的 3.13 替换成 3.14。首次安装需要访问获准的 Python、npm 和 Chromium 软件源，Linux 构建机还需具备 Chromium 系统依赖。后续同一套依赖可省去 `--install-js`。该参数会在本检出目录安装依赖，不在已部署服务中执行。

## 2　用浏览器直接验收

- 快速联调只需要 Python 的 `.[dev]`、两个前端项目和 Chromium。想先看效果，可以跳过上面的完整安装与复验，先在虚拟环境安装 `python -m pip install -e ".[dev]"`，然后用下面的 `--review` 加 `--install-js`。只安装双端依赖后，首次跑完整复验还须按第 1 节补齐 Agent 依赖。
- 已按第 1 节完成安装，Windows 运行 `& $python scripts/verify_native_phase1.py --review`，Linux / macOS 运行 `.venv/bin/python scripts/verify_native_phase1.py --review`。需要图形桌面。它会创建临时 SQLite 应用库和随机口令，启动本机双端及 FastAPI，自动登录、检索、翻页、查看详情、返回原结果后暂停。无显示器时把 `--review` 换成 `--portal`，自动执行到注销。
- 以下为人工合成资产。完成操作后保持登录状态，在 Playwright 检查器点击 Resume，脚本会执行退出和 401 核验。临时库随正常结束清理。不要在演练中导入资料。

| 操作 | 必须看到的结果 | 阻断情形 |
|---|---|---|
| 在部门授权资产页检索“地区代码” | 两页共 100 张授权表，每页 50。展示 org_region 等命中字段，每张最多预览 3 个 | 出现 120、重复表、受限字段或第二页丢失 |
| 检索 `region`，再搜 `hidden-only` | 前者优先返回表名 REGION，后者没有匹配。另一个单位存在同名表 | 通过总数、预览或受限详情读到另一单位内容 |
| 检索 `%`，打开“地区贷款 001” | 只命中一张。详情可见 rate%growth，返回检索结果仍保留检索词 | 把 % 当通配符或跳到无关表 |
| 完成后点 Resume | 自动退出，后续受保护查询返回 401。自动用例也检查两条未授权详情均为 404 | 退出后仍可查到数据 |

## 3　核对自动验收

| 范围 | 检查的证据 | 通过条件 |
|---|---|---|
| 1A 迁移与角色 | `backend/tests/test_scoped_upgrade.py`，空库、旧库和缺表分支 | 版本 20261224_0024，稳定 ID 不变，无主资产隔离。同单位同工作空间不能重名。AGENT 不再自带 sql:test，SQL_TESTER 无自动绑定。缺表不得升级 |
| 1A 服务边界 | `test_portal_runtime.py`、`test_postgres_foundation.py` | 错域、错配置或旧会话被拒。存活和就绪分离。50 个独立 Cookie 客户端经同一出口并发登录、按字段查询、注销、重放旧会话，全部符合预期 |
| 1B 权限与知识 | `test_scoped_field_lookup.py`、`test_scoped_knowledge.py`、`test_organization_api.py` | 总数、分页、详情、血缘、规则与权限一致。部门不匹配、跨单位、撤权、归属缺失不泄漏。三个人分别编审发 |
| 1B 界面 | `web/tests/e2e/scoped-portal.spec.ts` 与 `web/tests/live-native/directory.spec.ts` | 真实 HTTP 登录通过。模拟关联服务 503 时主详情及规则保留，可以单独重试。403 后原详情和列表清空 |
| 1C 技能 | `agent/dsh/check-skills.mjs` 与 `agent/scripts/smoke_skill_invocation.py` | 两种 Profile 各发现并加载 14 项，各 14 次真实 skill 工具调用能把对应正文送回本机模拟模型。损坏、重复或缺失不会报就绪 |
| 1C 对话 | `web/tests/e2e/agent-deliverables.spec.ts` 与 `web/src/__tests__/agent-progress.spec.ts` | 选择客户所在地后故意失败，原选择仍可重发。收到结果才关闭。失败、未知分别显示“调用失败”“结果未确认”，不会强填 metric_id |
| 构建与回归 | 双端构建、Guard、前端单元测试、两套 Chromium 用例 | 无失败或跳过必验项。浏览器界面用例采用模拟响应，独立联调用例使用真实本机服务 |

**PostgreSQL 专项**需要预先准备一座可丢弃的本机空测试库，库名以 `dc_test_` 开头。只授予测试角色连接、创建临时模式及其中对象所需权限。认证交给测试机的受控配置。禁止用业务库、现有应用库或生产凭据。示例中的用户名和端口按实际测试环境替换，不在 URL 中给出口令或查询参数。

```powershell
$env:DATACONTROL_TEST_POSTGRES_URL = "postgresql+psycopg://dc_test@127.0.0.1:5432/dc_test_native"
& $python scripts/verify_native_phase1.py --browser --postgres
```

```bash
export DATACONTROL_TEST_POSTGRES_URL=postgresql+psycopg://dc_test@127.0.0.1:5432/dc_test_native
.venv/bin/python scripts/verify_native_phase1.py --browser --postgres
```

脚本新建随机 `dc_case_` 模式，运行升级及跨数据库回归，最后仅清除此模式。单独复验可在测试环境设置 `DATACONTROL_ENV=test` 后执行 `python scripts/check_postgres.py`。不在普通 pytest 会话里设置测试库地址。没有本机 PostgreSQL 时可检查同一提交的 CI 作业 `postgres-foundation`，本机记录仍填“未执行”。

**结果判读**　命令返回 0，并在完整复验末行看到 `PHASE 1 SYNTHETIC CHECKS PASSED`。`Chromium: passed` 与 `PostgreSQL: passed` 分开记录。`not run` 表示未执行。`Live model, site acceptance and production: NOT APPROVED` 为预期保护状态。`--portal` 只输出 `PORTAL BROWSER CHECK PASSED`，不能替代其他测试。单看页面打开、日志有技能名或 CI 某个作业成功都不足以签收。

## 4　签收与止损

- 每项记录提交、系统、依赖、执行命令、预期、实测、失败样例及责任人。自动验收按同一 SHA 核对 [GitHub Actions](https://github.com/Hunter-ZK/DataControl/actions?query=branch%3Afeature%2Fnative-production-phase1-20261224) 的 ci、dual-frontend、security-evidence、sql-test-isolation。排队和取消都不算通过。日志只附脱敏摘要。
- 异常先看最后失败的子命令。开发端模拟测试可能打印对已停止的 8000 端口的代理告警，必须同时核对独立 live-native 的结果。预发布遇到同类连接错误要排查代理及进程。首次安装失败时核对 Node、受审软件源和 Chromium 依赖。启动检查失败时修正配置，不得切回 development 绕过。
- 0024 不支持直接降级。已有应用库先备份、试恢复、核对归属及角色冲突。保全新产生的审批、授权、撤权和审计后才允许恢复。旧 SQLite 数据到 PostgreSQL 的搬迁和对账须单独验证。禁止把旧库复制到应用目录后直接切换。
- 现场复验仍需真实双域、TLS、管理网、主备、两台主机离线部署、备份恢复和报送高峰混合压测。50 个合成会话不能证明峰值容量。正式技能业务准确率、组织 MCP 委托、持久化澄清、长任务和合成执行器分别按阶段 4、5 签收。当前组织账号看不到 Agent 是预期行为。

## 5　分支开发复验记录（2026-12-24）

在隔离 Linux 工作区用 Python 3.13、Node 24、PostgreSQL 16 和人工字典复验。完整后端常规组通过 160 项，6 项需独立 PostgreSQL 的测试另跑，跨数据库专项共通过 14 项，含与常规组重叠的用例。Agent Python 186 项、Guard 3 项、前端单元 31 项、用户端和管理端浏览器各 22 项和 6 项通过。另跑一条真实登录到检索退出的 Chromium 无界面联调。图形桌面检查器的暂停和继续需在允许启动窗口的设备复核。

实际准备 36 个 Python wheel，在全新虚拟环境以 --no-index 安装并通过 pip check。从不含 backend 源码树和 agent 目录的交付目录启动，使用本机临时双域证书、Nginx、两个 Uvicorn 进程和独立 PostgreSQL。代理按模板替换路径、域名及本机测试端口。管理端登录、注销、跨入口拒绝和 50 个同时到达的合成用户经 HTTPS 登录、查字段、退出、拒绝旧会话均通过。人为破坏临时库版本标记后，/health 仍为 200，/ready 为 503。此记录只覆盖一次隔离环境联调，不能据此承诺高峰延时、可用性或主备切换。现场必须使用新的受控证书和签名包重新验证。
