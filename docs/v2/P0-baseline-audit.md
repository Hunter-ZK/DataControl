# P0 工程基线审查与首轮修复记录

> 日期：2026-12-07 | 版本：P0.1/P0.2/P0.3 执行记录 | 状态：首轮 CI 的测试契约及 Playwright Runner 问题已修复；第二轮 CI 全部通过；用户本地验收待执行
>
> 本报告以远程仓库源码和 GitHub Actions 为依据。第二轮 CI 已完成，但未在用户本机运行 setup/verify；本地环境恢复、数据隔离和实际模型验收仍需用户本机完成。

**范围修订：**此文件保留历史审查事实。负责人后来确认永久排除真实业务数据库及生产行级数据权限；SEC-03 中生产行级授权不属于产品任务，SEC-01/02/04/05 的多人身份与元数据权限按实际部署要求逐步建设，不阻塞单用户合成数据业务研发。以新版架构与开发计划为准。

## 1. 审查基线与分支事实

| 对象 | Commit / 状态 | 说明 |
|---|---|---|
| `main` | `7f993b2` | 2026-09-20 的 P2 冻结基线 |
| `feature/p3-intelligence-relations` | `3bc295f` | P3 Draft PR #4 的早期基线 |
| `feature/local-deepseek-llamacpp-20261030` | `0b34b7d` | 本轮代码审查基线；相对 P3 分支包含后续 307 个提交 |
| PR #4 | Open / Draft | P3 未合并至 main |
| PR #12 | Open / Draft | P2 UI polish 独立分支，未合并 |
| 本轮文档分支 | `docs/datacontrol-v2-roadmap-20261207` | 上一轮架构及开发规划 |
| 本轮工作分支 | `work/p0-baseline-hardening-20261207` | 由上述文档分支建立，隔离本轮修复 |

重要结论：main 不是当前完整 Agent 代码基线。P3 代码仍在独立分支及 Draft PR 中；本轮选择包含本地 DeepSeek/llama.cpp 改进的 `feature/local-deepseek-llamacpp-20261030`，没有把 P3 或 UI 分支合入 main。

## 2. 当前代码结构与边界核查

| 模块 | 源码位置 | 审查结论 |
|---|---|---|
| Portal | `backend/app` | FastAPI + SQLAlchemy，资产/检索/关系/认证/Agent Gateway |
| Frontend | `web` | Vue 3 + TypeScript；原有 UI 不在本轮修改范围 |
| Gateway | `agent/src/dataagent_gateway` | dsh Headless 进程桥接、会话、流式事件和取消 |
| Harness | `agent/dsh` | 固定版本 DeepSeek Harness，拥有模型循环 |
| Agent3 Core | `agent/src/agent3` | metadata、semantic、SQL、knowledge、policy、evaluation |
| MCP | `agent/src/agent3/adapters/mcp` | 工具适配层，20 项工具目录 |
| Skills | `agent/.dsh/skills` | 资产检索、指标纪律、查询流程、SQL 修订、DDL/ETL、任务规划 |
| Guard | `agent/guard-plugin` | 审批/审计/生产数据库防御纵深 |
| CI | `.github/workflows/ci.yml` | Portal、Agent 跨平台 Python job + Browser E2E |
| 本地验证 | `scripts/verify.py` | 统一本地验证入口，原来与 CI 的样例准备步骤有漂移 |

当前 Gateway、MCP、Core 保持进程/协议边界；dsh 拥有开放式 Agent Loop。没有理由在 P0 重写 Harness。

## 3. 已修复问题

### P0-F01：详细调试采集默认开启且包含原始业务数据

**原状：**
- `DATACONTROL_AGENT_DEBUG_CAPTURE` 默认值为 `1`。
- Gateway 将 dsh 大部分 JSONL 事件原样放入 debug payload；其中包括工具调用输入、工具返回和最终文本。
- 极速模式把完整用户问题写入 `questionSentToModel`。
- 标准模式把完整用户问题写入 `questionSentToHarness`，并把配置文件内容带入运行 Trace。
- Portal 的 `history.append_debug_event` 将 debug payload 持久化到 `sys_agent_debug_event`；管理员工作台可读取。

这不是理论风险：原测试 `test_debug_trace_captures_tool_payloads_but_not_private_reasoning` 明确断言调试事件会捕获工具输入值。

**修改：**
- Debug capture 默认关闭，只有显式设置 `DATACONTROL_AGENT_DEBUG_CAPTURE=1` 才启用。
- Gateway 对 dsh 事件改为白名单元数据投影：事件类型、受限角色/频道、工具名、调用 ID、状态/阶段；不再保存输入、结果、最终回答和文本。
- 非 JSON stdout、stderr 只保留长度/行数等元数据。
- Run-start 不再包含用户问题及配置文件正文，只保留必要的文件标识/哈希。
- 极速模式不再把用户问题放进 Trace。
- Portal 持久化前增加第二道递归字段过滤，移除 question/prompt/SQL/query/input/result/answer/text 等内容字段。

**验证：**
- 替换旧的“捕获工具 payload”测试为“不捕获原始业务内容”测试。
- 新增 unparsed stdout 脱敏测试、极速模式问题不入 Trace 测试、Portal 持久化过滤测试、默认关闭测试。

### P0-F02：生产环境可能使用源码中的固定 Token 密钥

**原状：** `backend/app/core/security.py` 在缺少 `DATACONTROL_AUTH_SECRET` 时直接使用固定字符串。

**修改：**
- 新增 `DATACONTROL_ENV`，允许值为 development/test/staging/production。
- development/test 可以继续使用本地开发 fallback，避免破坏日常开发。
- staging/production 必须显式提供 `DATACONTROL_AUTH_SECRET`，至少 32 UTF-8 bytes，且不得使用已知开发默认值。
- 缺少密钥、密钥过短、使用已知默认值或环境名称错误时，模块导入失败，应用无法启动。

**验证：**
- 新增子进程测试覆盖开发默认值、生产缺少密钥、生产弱密钥、生产正确密钥、未知环境。

**部署注意：**生产密钥必须由服务管理器/Secret Manager 注入，不能提交到 Git。更换密钥会使旧 Token 失效。

### P0-F03：本地验证步骤与 CI 漂移

**原状：** CI 已运行现实语料、血缘、语义 fixture、P2 题库和语料质量检查；`scripts/verify.py` 漏掉其中多项，导致本地“全量验证”并不等价于 CI 的样例准备。

**修改：**本地验证脚本补齐与 CI 一致的样例生成、增强、索引、题库和质量检查步骤。

**验证：**脚本步骤已与 `.github/workflows/ci.yml` 的 Portal Python job 对齐；第二轮 CI 的 Python 3.13/3.14 × Windows/macOS/Ubuntu 全部通过。用户本地完整脚本尚未执行。

### P0-F04：Python 兼容范围声明和 CI 覆盖不一致

**原状：**项目文档、Agent 包和启动脚本宣称 Python 3.13/3.14 可用，但根目录 `pyproject.toml` 只声明 `>=3.13`，CI 只测试 3.13。

**修改：**根包改为 `>=3.13,<3.15`；Portal 与 Agent 跨平台 CI 矩阵增加 3.14。

**验证：**第二轮 CI 的 3.13/3.14 × Windows/macOS/Ubuntu 六组 Portal Python job 全部通过；Agent Python 兼容性矩阵也全部通过。

## 4. 尚未修复、不可忽略的上线阻断项

这些问题涉及身份和权限体系，不能用静态补丁假装解决；在 P1/P4 完成前不得将当前版本当作多用户生产系统。

| ID | 发现 | 依据 | 处理要求 |
|---|---|---|---|
| SEC-01 | MCP 使用静态身份 | `server.py` 使用 `static_authz_provider`；启动脚本显式设 `AGENT3_MCP_POC_MODE=1` | P1 设计 Portal → Gateway → MCP 的可信身份/授权传递 |
| SEC-02 | Agent 用户身份未贯通到 Core | Portal 会话需登录，但 dsh/MCP 采用单一静态 AuthzContext | 设计服务端签名上下文、每次工具调用重新鉴权 |
| SEC-03 | 行级策略未接入实时工具链 | `RowFilterPolicy` 有独立测试，但 Core/MCP live path 未调用 | 将策略接入所有读取工具；无法安全改写时 fail closed |
| SEC-04 | Portal 资产/语义部分读取接口未鉴权 | `assets.py`、`semantic.py` 部分 GET 路由无用户依赖 | P1/P4 增加身份、资产 ACL 和审计 |
| SEC-05 | Gateway/MCP 本身不做终端用户认证 | Gateway 的查询/取消路由为内部接口 | 保持 8910/8900 loopback；跨主机部署前加服务间认证 |
| SEC-06 | Verified SQL 是内存存储且搜索忽略 Authz | `InMemoryVerifiedSQLStore.search` 未按主体/范围过滤 | P1 改持久化、版本、审核、权限隔离 |
| SEC-07 | DuckDB 不是安全沙箱 | 评估 Backend 只检查 SELECT/行数，未提供 OS 级隔离 | P2 使用隔离进程/容器、资源限额、无网络/生产凭据 |
| SEC-08 | 管理员 Trace 可以查看用户问题及业务成果 | Admin API 有 ADMIN/DEVELOPER 角色限制，但读取 run 时包含 promptSentToHarness | 单位试点前确认日志访问授权、告知、保留和删除策略 |

## 5. 自动化与本地验证

本轮新增测试：
- `agent/tests/test_gateway_stream.py`：Trace 不含工具输入/结果、最终文本及非 JSON stdout。
- `agent/tests/test_local_quick_mode.py`：用户问题不写入极速模式调试事件。
- `agent/tests/test_admin_debug_config.py`：Debug capture 默认关闭。
- `backend/tests/test_debug_event_sanitization.py`：Portal 持久化前二次过滤。
- `backend/tests/test_security_config.py`：生产密钥 fail-closed。

本地执行建议使用独立 Git worktree，避免覆盖当前工作目录及原有 `.local` 数据库：

Windows PowerShell：

```powershell
git fetch origin
git worktree add ..\DataControl-p0-validation work/p0-baseline-hardening-20261207
Set-Location ..\DataControl-p0-validation
.\scripts\setup-dev.ps1
.\scripts\verify.ps1
```

macOS/Linux：

```bash
git fetch origin
git worktree add ../DataControl-p0-validation work/p0-baseline-hardening-20261207
cd ../DataControl-p0-validation
bash scripts/setup-dev.sh
bash scripts/verify.sh
```

独立 worktree 会使用独立的 `.local`、`.venv`，完整验证中的数据库迁移和样例数据生成不会直接触碰你原工作目录的数据。

单独检查安全相关测试：

```bash
python -m pytest -q backend/tests/test_security_config.py backend/tests/test_debug_event_sanitization.py
python -m pytest -q agent/tests/test_gateway_stream.py agent/tests/test_local_quick_mode.py agent/tests/test_admin_debug_config.py
```

完整验证会执行 Alembic 和样例数据生成。独立 worktree 已隔离原目录数据；仍建议确认新 worktree 的 `.local` 不包含需要保留的数据。单项测试可以先运行：

```powershell
.\.venv\Scripts\python.exe -m pytest -q backend/tests/test_security_config.py backend/tests/test_debug_event_sanitization.py
.\.venv\Scripts\python.exe -m pytest -q agent/tests/test_gateway_stream.py agent/tests/test_local_quick_mode.py agent/tests/test_admin_debug_config.py
```

GitHub Actions 已验证相应测试通过，但用户本机的 Python、Node、PowerShell、llama.cpp 和模型凭据环境尚未验证。

## 6. 本轮状态与下一步

- P0.1 代码级基线审查：完成。
- P0.2 本地验证流程与 CI 对齐、Python 3.13/3.14 六平台矩阵：CI 已通过；用户本地启动与完整验证待执行。
- P0.3 Debug Trace 数据最小化、生产密钥 fail-closed：新增回归测试已通过 CI；静态 MCP 身份、用户身份贯通、行级授权等完整安全工作仍未解决。
- P0.4–P0.7：未开始。
- P0 Gate：未通过。

第二轮 GitHub Actions：[全部 17 个 CI jobs 通过](https://github.com/Hunter-ZK/DataControl/actions/runs/47750116116)。其中包含 Python/Agent 3.13 与 3.14 跨平台测试、Frontend、Browser E2E、Agent Stub E2E。第一轮 CI 暴露的调试测试断言与新脱敏契约不一致、Playwright 不支持 ubuntu-latest 当前镜像的问题，已修复。

下一步：先在独立 worktree 执行本地 setup/verify，确认本机服务启动与环境；随后单独设计 SEC-01–SEC-05 的可信身份与资产授权方案。真实模型 E2E 和单位内网部署仍未验收，不应直接跳到 RAG 功能开发。


## 2026-12-10 后续增量状态指引

本报告第 4 节的 SEC-01 至 SEC-08 是 2026-12-07 的历史发现快照，不应直接作为 2026-12-10 的当前状态。后续已新增会话与 run-grant 身份、Argon2id、Origin 防护、Gateway/MCP 授权、组织范围试点、SQL 合成测试隔离和任务并发准入等实现；同时仍存在组织范围工具授权、OS 隔离、正式网络部署、多进程并发和发布制品等未关闭事项。请以[04-current-progress.md](04-current-progress.md)、[S0 架构与安全专项](S0-system-architecture.md)、[L1 组织试点](L1-organization-pilot.md)为当前状态依据。本历史报告不重写当时的审查事实，也不代表后续问题全部关闭。
