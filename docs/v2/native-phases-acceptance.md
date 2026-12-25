# DataControl 原生版全阶段验收清单与操作指引

**验收分支**　`feature/native-detail-recovery-20261224`，包含第一阶段 `2edea1a`。数据库目标 `20261225_0030`。仅用于隔离验证。请先按下文核对产品，再由技术人员核对部署，最后才进行现场放行评审。

**建议先验一个完整业务问题**　两张报表都叫“地区贷款余额”，11 月还能直接沿用 9 月的归属地口径吗？预期是 9 月两份都按机构，11 月月报按客户、季报仍按机构。系统必须给出两份依据和差异，不能给出实际余额。修订后，还要看旧答案和已经复核过的取数草案是否失效。

[统一开发计划](native-implementation.md) · [本轮复验清单](native-recovery.md) · [早期基线记录](native-verification.md) · [Linux 部署与回退](../../deploy/linux/portal-staging.md) · [按部门签收](native-signoff.md)

## 1　如何拿到这版

只用开发验收机和合成样例。需要 Git、Python 3.13 或 3.14、Node 24.9 以上的 24 系列、npm 与可运行 Chromium 的桌面环境。先停止本机占用 5173、5174、8000 的旧开发服务。不要带入旧开发脚本、已有数据库、代理凭据、模型密钥或真实材料。安装依赖需可用的受审软件源，内网目标机只部署验签后的离线制品。

已有项目先进入原仓库，执行以下命令。若 git status 有未提交内容，请先停止切换，改用新目录方式。首次切换时 `git switch` 会跟踪远端分支。如有未提交修改、分支分叉或重名，请保留原目录，改用下面的新目录方式。不要使用强制重置。

```bash
git status --short
git fetch origin feature/native-detail-recovery-20261224:refs/remotes/origin/feature/native-detail-recovery-20261224
git switch feature/native-detail-recovery-20261224
git merge --ff-only origin/feature/native-detail-recovery-20261224
git log -1 --oneline
```

没有现成仓库时，可以直接取验收分支。以下两行替代上面的切换命令。

```bash
git clone --single-branch --branch feature/native-detail-recovery-20261224 https://github.com/Hunter-ZK/DataControl.git DataControl-native-review
cd DataControl-native-review
```

### Windows PowerShell 快速复验

在项目根目录运行。安装的 Python 为 3.14 时将 `-3.13` 换成 `-3.14`。新建虚拟环境后无需调整整机的执行策略。

```powershell
node --version
py -3.13 -m venv .venv-review
$py = ".\.venv-review\Scripts\python.exe"
& $py -m pip install -e ".[dev]"
& $py scripts/verify_native_phase1.py --portal --install-js
```

### macOS 或 Linux 快速复验

```bash
node --version
python3.13 -m venv .venv-review
source .venv-review/bin/activate
python -m pip install -e ".[dev]"
python scripts/verify_native_phase1.py --portal --install-js
```

脚本名沿用第一阶段，现已覆盖全流程。`--portal` 使用一次性 SQLite 应用库、随机密码、两个前端、FastAPI 和真实后台进程。成功时看到 `2 passed` 及 `PORTAL BROWSER CHECK PASSED`。第一条覆盖登录、检索和退出。第二条用四个独立身份完成提交纠错、起草取数、复核、三人修订发布、关闭工单和旧结果失效。整个过程无需手动配置模型。下次复跑可省略 `--install-js`。

## 2　如何亲手验收

Windows 在刚才的 PowerShell 执行 `& $py scripts/verify_native_phase1.py --review`。macOS 或 Linux 在激活的虚拟环境执行 `python scripts/verify_native_phase1.py --review`。有界面时 Chromium 自动登录并停在目录。保留终端和检查器窗口，先不要点 Resume。

| 用途 | 入口与身份 | 能做什么 |
|---|---|---|
| 使用者 | 自动打开的 `http://127.0.0.1:5173/scoped`，`reader` | 查询、比较、纠错、指引与复核自己的草案 |
| 编制 | `http://127.0.0.1:5174/login`，`author` | 编制新版本、送审 |
| 审核 | 同一管理端，`reviewer` | 核对差异、通过或退回 |
| 发布 | 同一管理端，`publisher` | 发布、解决工单、撤回 |

每次运行口令随机生成，仅交互验收时显示在终端 `Temporary reader / author / reviewer / publisher password` 一行。它只适用于当次临时库。管理端用不同的浏览器用户配置或每次完全退出再换号，避免标签页共用管理端 Cookie。不要把口令、真实数据或内部地址放入问题截图。无桌面环境直接使用 `--portal`，人工观察留到有桌面的验证机。

### A　先以报送人员身份使用

| 勾选 | 操作 | 必须看到的结果 |
|---|---|---|
| [ ] 01 | 资产目录检索“地区代码”，翻页，打开“地区贷款 001”再返回 | 100 张授权表，可见 org_region 与 client_region，第二页含 051。检索 hidden-only 为 0，不能看到另外 20 张受限表 |
| [ ] 02 | 报送专题输入“地区贷款余额”，选择 2026-09-30，查询表项 | M01 月报和 Q01 季报的 LOAN 均为机构所在地，均有第一条依据，源字段 org_region，单期核对可比 |
| [ ] 03 | 改到 2026-11-30，再查询。查看 M01 · LOAN，设为比较基准，再看 Q01 · LOAN，点比较口径 | 月报 v2 的 C13 采用客户所在地，字段 client_region。季报 v1 仍为机构所在地。只看差异时能定位地区与实现字段，禁止直接比较 |
| [ ] 04 | 再看 11 月 M01，点核验并复制引用、查看来源表、查看影响 | 引用中有统计日、报表、表项、条款、版本、表和字段。来源表为 source0。同源列表只显示授权引用，不应声称已核完所有下游 |
| [ ] 05 | 回到 11 月 M01，提交纠错，说明“请核对合成十一月地区归属”，点提交工单，在首页查看 | 能看到本人的反馈及状态。同人、同版本、同统计日重复提交不能再开一张未结工单 |
| [ ] 06 | 在 M01 点交给 Data Agent，再点起草字段定位草案、提交任务，等待后台领取，点确认字段定位已复核 | 表项、日期和 client_region 传入正确。有字段映射、依据、步骤与事件。可离开后从任务与成果找回。复核不会发布规则或执行查询 |
| [ ] 07 | 回口径问答，清空当前页面。选 11 月 30 日，问“地区贷款余额的口径是什么？” | 先给两份候选，选 M01 后说明客户所在地。点继续核对这一项，选比较统计口径，对照日期选 9 月 30 日，看到不可替代及逐项对照。保留这条历史记录 |
| [ ] 08 | 询问“实际余额是多少”，再用核对内容分别检查制度、字段、关联、勾稽、影响、缺口 | 实际数值请求被拒。每项限定于已发布元数据，无结果要提示，不能给客户明细或伪造校验通过。清空页面仍保留最近核对，删除服务端记录后列表消失，审计保留 |

### B　按顺序完成纠错，并回到使用者页面

务必先完成 05–07，尤其要保留 v2 的比较记录及任务。下述改动只针对脚本的临时合成样本。同日起修订会生成新版本。

| 勾选 | 身份与操作 | 通过条件 |
|---|---|---|
| [ ] 09 | author 登录管理端，点报送口径，找到 M01 · LOAN · v2，查看版本，编制新版本。生效日期保持 2026-11-01，定义填“按客户登记所在地汇总各地区期末贷款余额。”，地区归属改“客户登记所在地”，条款改“第2条（修订）以客户登记所在地作为地区归属。”，保留 client_region，保存口径草稿，送审 | 新建 v3，进入待审核，未通过前 reader 仍读 v2，编制人不能代审 |
| [ ] 10 | reviewer 打开 v3，先检查变更和来源。审核意见填“已核对十一月的修订条款及实现字段”，审核通过并确认 | 出现待发布，无自发自审。无意见不能通过，资料错误时能退回 |
| [ ] 11 | publisher 查看 v3，发布并确认。进入纠错工单，查看工单，检查候选版本，填写“已发布十一月修订版，并更新地区归属说明”，确认解决 | v3 生效，v2 已替代。工单标明解决说明与新版本。没有覆盖该期间的修订版不能直接结单 |
| [ ] 12 | reader 在 24 小时内的核对中打开旧比较，再到任务与成果，重开已复核的旧字段定位草案 | 原答案提示版本变化，接口返回 409。旧任务显示需重新核对，原字段映射和草案隐藏。回首页复核当期口径再交给 Data Agent，读到 v3 和新条款 |
| [ ] 13 | 最后由 publisher 对最新版本填写原因并紧急撤回。reader 重新搜索 11 月 M01，尝试打开旧链接及历史依据 | 已撤回的依据不能再引用，禁止自动回退到原来的 11 月或 9 月口径。9 月本来适用的版本仍可按 9 月重新查询。跨权限、过期或错误版本如仍允许引用，一律判失败 |

若想重新操作，回原始用户端的资产目录，再在检查器点 Resume，让脚本完成退出和清理。重新运行 `--review` 即重置为全新的测试库。不要在此处保存需要长期留存的成果。

### C　任务与 SQL 专项

- [ ] 14　独立新建取数任务，选授权表，填写任务名称但不选字段。应进入待补充。补选字段提交修订，查看时间线，复核后得到个人草案。另建一条待补充任务取消，刷新后不能继续执行。自动测试另覆盖双 Worker 领取、失联、重新领取、过期代次拒写、撤权和重复请求。
- [ ] 15　在任务与成果中独立选表 source0，做 SQL 对比。原查询填 `SELECT org_region FROM source0`，新查询填 `SELECT client_region FROM source0`。应标出投影字段差异。用 `SELECT * FROM source0` 应被拒绝。只接受有限的单表 Hive SELECT，不能据此判断真实数值差异。不要提交客户值、生产库地址或真实查询日志。
- [ ] 16　按[独立隔离试验说明](../../deploy/sql-test/README.md)复核合成样本。单客户两机构 6 和 8，门槛 10。先按机构筛再合并得 0，先按客户合并再筛得 1。复核重复行、空值、边界、小数及错误方言。错误用例必须按预期失败。历史 422 缺当时请求，只能判断新样本中的触发原因。

## 3　技术复验清单

**以下 `python` 均指上述验收虚拟环境的解释器。** PowerShell 可将每行开头的 `python` 改为 `& $py`。所有命令在仓库根目录逐条执行。若项目路径含空格，不要拼接字符串命令。不要在运行交互验收的同时再启动另一份检查。

- [ ] 17　完整构建与回归。首次完整安装需增加 Agent 依赖和另两个 JS 项目。此前只跑了 `--portal` 的机器仍需执行下面两行。安装后复跑可省略 `--install-js`。不需要模型密钥。

```bash
python -m pip install -e ".[dev,postgres]" -e "./agent[all,dev]"
python scripts/verify_native_phase1.py --browser --install-js
```

成功标志为 `NATIVE SYNTHETIC CHECKS PASSED` 及 `Chromium: passed`。检查两个前端构建、两端 E2E、旧 14 项技能在两档配置下实际加载、8 个新技能逐个输出 Verified 和 Guard 拒绝未知工具。模型回复为受控合成流。要复跑全体单测，在独立终端将 DATACONTROL_ENV 设为 test，DATACONTROL_STATE_DIR 指向一次性目录，移除已有 DATACONTROL_DATABASE_URL，在独立仓库副本按 `.github/workflows/ci.yml` 的 `python-cross-platform` 顺序先迁移并生成测试样本、索引及题库。旧版资产测试要求已生成 DS000001 等样本，直接对空库执行会失败。再运行 `python -m pytest -q`、`python -m pytest -q agent/tests` 和 `python -m ruff check .`。未配置 PostgreSQL 时可见专项跳过，不能把跳过计作通过。

- [ ] 18　PostgreSQL 专项。只在本机独立测试集群，准备可销毁的 `dc_test_native` 空库和专用测试角色。设置 `DATACONTROL_ENV=test` 和 `DATACONTROL_TEST_POSTGRES_URL=postgresql+psycopg://测试角色@127.0.0.1:5432/dc_test_native`，密码从独立安全渠道注入。角色需有建模式和迁移权限。不得指向门户运行库。运行 `python scripts/check_postgres.py`。它会创建唯一临时模式，执行至 0023 再升 0030，并跑组织、指标、规范、口径、任务、巡检、导入、登录及权限回归。通过条件为退出码 0 且无失败或报错。
- [ ] 19　负载与独立恢复。沿用上一步隔离集群，恢复另需匹配版本的 pg_dump、pg_restore 和测试集群 CREATEDB 权限。脚本只在本机开临时服务，不接受任意业务目标。每轮结束删除自身创建的模式和恢复库。非零退出保存错误和统计数据，不得剔除失败轮次。每个命令独立执行。

```bash
python scripts/native_drill.py --api-processes 2 --users 200 --rate 20 --seconds 15 --jobs 0
python scripts/native_drill.py --api-processes 2 --users 200 --rate 20 --seconds 15 --jobs 1
python scripts/native_drill.py --api-processes 2 --users 200 --rate 40 --seconds 15 --jobs 3 --restore
python scripts/native_drill.py --api-processes 2 --users 200 --rate 40 --seconds 300 --jobs 3 --restore
```

200 指预建的服务端会话，轮流请求，不能换算成 200 人同时登录。动作由 30% 字段搜索、20% 报表搜索、20% 表详情、20% 口径详情和 10% 身份读取组成。每个动作只发一个请求。端到端耗时从计划发出时刻计算，含排队。`errors` 应为空，`drafts` 等于任务数，`inspection` 为 ok，`withinShortRunBudget` 为 true。每类 P95 ≤1 秒、P99 ≤2 秒，任务回执 P95 ≤1 秒、首次领取 P95 ≤30 秒。用带任务 P95 除以同条件不带任务 P95 再减 1，逐项目标增幅 ≤10%。脚本单轮不会判断跨轮增幅。恢复必须验证新库逐表内容和治理对账。一次性样本恢复耗时不能替代生产 RPO/RTO。

- [ ] 20　预发布与处置。按[Linux 手册](../../deploy/linux/portal-staging.md)在隔离机器部署。双入口分别验证权限、管理入口只允许指定网段。应用库不可用时 `/health` 保持存活，`/ready` 拒绝接流量。按[字典手册](native-dictionary.md)先预检再按批准摘要新建，改一字节或跨部门重放必须拒绝。运行 `python scripts/native_operations.py`，核对零异常。启用两个 Worker 和巡检计时器。停一个 Worker 后检查租约接管和旧进程迟到写入。用户等待复核不能占执行槽。
- [ ] 21　按[现场签收说明](native-signoff.md)生成空白模板、填入真实证据并复验。不要用仓库截图代替独立盲测。签收按提交、部门、用途、制品、配置和数据快照绑定。P、A、W、S 组不可相互代替。脚本核验记录完整性，不能代替签名、实名审批、实际部署或上线决策。

## 4　验收结论与失败处理

请分别记录产品功能验收、隔离技术回归、预发布现场评审三个结论。每个结论填通过、失败或未测。未测项目不得算通过。任何越权、已撤回条款复活、生产 SQL 执行、虚构数值或未复核发布都应立即停止相应试验，停用对应部门权限，保留审计、工单、提交号和脱敏请求编号。不要把服务切到开发模式绕过限制。

| 现象 | 优先核验 |
|---|---|
| 页面为旧首页或没有报送专题 | 核对当前提交、端口占用和 `/scoped` 路由，重新运行独立验收。旧启动脚本不会加载这个样例 |
| 启动失败、没有浏览器或看不到临时口令 | 检查 Python、Node、npm、Chromium、虚拟环境和首个失败子命令。只有 `--review` 需要桌面并显示临时口令。无桌面先跑 `--portal` |
| 口径或任务未开放 | 同一部门同时需要读取和 Agent 权限。预发布还需对应能力开关和单位部门名单。指引与任务各自检查，外部模型默认关闭 |
| 任务停在排队中或页面显示 503 | 核实 Worker 状态、配置和数据库版本、排队上限和连接预算。按响应提示间隔重试，禁止反复提交。按 X-Request-ID 查脱敏日志 |
| 重放显示 409 或任务需重新核对 | 先比对生效日、版本、授权和引用。若刚发布 v3，这是预期结果。重新查询经批准的版本，不能复用旧结果 |

**留档建议**　每次记录日期、候选提交 SHA、环境、部门、试验账号角色、清单编号、预期、实测、请求编号、脱敏截图或日志、结果和复核人。开发验收不等于现场签收。后者还需双机断网安装、安全和许可证复核、真实语料检索题与问答盲测、主备与节点故障、报送高峰三轮及 8 小时耐久演练、值班告警和回退签批。至少观察一个真实报送高峰再决定扩大范围。
