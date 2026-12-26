# 组织门户预发布手册

仅供获准的隔离 Linux 环境和人工元数据。页面使用 `web/dist` 和 `admin-web/dist` 两个独立构建产物，API 使用同仓 Python 环境，应用库使用独立 PostgreSQL。默认不启动 Gateway、MCP、模型、Worker 或合成执行器。报送门户可独立运行。指引与后台任务另按第 4 节分批演练。禁止把正式模式改成 development 或在业务数据库上运行 Alembic。

## 1　准备候选制品

1. 构建机使用 Python 3.13 或 3.14、Node 24。运行仓库验收，保存依赖清单、构建日志和提交号。制备含 `.[postgres]` 全部传递依赖及产品 wheel 的离线目录。可在同架构的联网构建环境运行 `python -m pip wheel ".[postgres]" -w /受控构建目录/wheelhouse`。仓库尚未冻结生产依赖，正式签名和风险核准独立完成。
2. 分别在 web 和 admin-web 安装受审依赖并运行 `npm run build`。交付目录 /opt/datacontrol 下保留 web/dist、admin-web/dist、scripts/staging_portal.py、scripts/native_operations.py、scripts/native_dictionary.py、scripts/scoped_worker.py、alembic.ini 和 migrations。后端通过 wheel 安装，不复制 backend 源码树、agent 目录或开发测试文件。禁止带 .local、开发库、密钥和默认口令。若交付文件包含内部资料，按单位权限控制读者。
3. 目标机用专用非登录用户 datacontrol-portal，程序只读，状态目录 /var/lib/datacontrol-portal 权限 0700。将制品装入 /opt/datacontrol，建立 .venv。用已验签的离线 wheelhouse 和审核后的依赖锁安装，核对 `python -m pip check`。可用 `.venv/bin/python -m pip install --no-index --find-links /受控目录/wheelhouse "datacontrol[postgres]"` 在全新环境验证本机依赖。生产候选包另需版本和哈希锁定。禁止服务进程自动联网补包。
4. 检查同目录的 portal-staging.env.example。实际文件放 /etc/datacontrol/portal-staging.env，root 所有，权限 0600。通过受控方式配置至少 32 字节的随机独立密钥和 postgresql+psycopg 应用库 URL。不得把凭据写入脚本或命令历史。示例服务仅允许本机 PostgreSQL 和本机反向代理，远端主备需要专门审核网络白名单、CA 和 verify-full，禁止取消出站限制。
5. 应用数据库专用。迁移账户负责建表和触发器，运行账户只获所需表、序列和函数权限，不得使用超级用户。每实例示例 2 个进程，每进程最多 10 个连接，至少预留运维、迁移及故障接管连接。单进程最多同时处理 4 个登录请求。共享出口限额仅用于预发布压测，按实测调整。

## 2　升级与第一次启动

冻结写入，备份并在隔离库试恢复。由运维分别向迁移命令和运行命令注入受控配置，切换到 /opt/datacontrol。以下命令仅用于独立应用库。已有数据库只做升级和核对，不重新建号。

```bash
.venv/bin/python -I -c "from backend.app.main import app; from backend.app.agent.history import TOOL_NAMES; assert app and not TOOL_NAMES"
.venv/bin/python -m alembic current
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m alembic current
# 仅首次空账号目录。交互设置密码，不能用 admin、demo、pilot_admin
.venv/bin/python scripts/staging_portal.py bootstrap --username stage_owner
.venv/bin/python scripts/staging_portal.py check
```

- 核对版本 20261225_0030。0029 新增指标与固定报表结果，0030 新增主键标记、指标检索与访问记录。0025 新增报送版本与审批，0026 新增短期指引引用，0027 新增长任务、事件与草案，0028 新增报送经办交接、纠错处理记录与批准别名。旧表按 sys_asset_scope 回填 owner_tenant_id，未归属不自动授权。跨单位同名允许，同单位同工作空间内完整物理名保持唯一。表名含库或模式前缀时保留全名。不支持原地将 SQLite URL 改成 PostgreSQL 以迁移数据。旧 SQLite 有数据时须另做受控导出、回填、对账和审批。
- 内置 AGENT 角色不再包含 sql:test。新增 SQL_TESTER 无默认绑定。自定义同名冲突要在旧系统中用新角色替换原绑定并审计后再迁移。组织预发布不开放旧 Agent、外部模型和 SQL 执行。
- 首次管理员只用来建组织、部门、用户和分派权限。管理员不自动获得业务资产读取能力。用[已审核字典导入](../../docs/v2/native-dictionary.md)创建新资产，再由三位独立人员编制、审核、发布报送口径。禁止导入业务行。

## 3　入口与核验

将 datacontrol-portal-staging.service 安装到 systemd，校验实际路径、用户、文件权限、cgroup 和出站策略。使用 `systemd-analyze verify` 核验服务，再按运维流程启动。代理模板位于 ../nginx。两个独立的 HTTPS 443 域名必须同步修改 server_name、Host 检查及 env 来源。替换证书和批准的管理网段。管理端默认仅本机。反向代理覆盖来源及协议信息并剥离服务凭据，8000 仅允许可信本机代理访问。不要在代理日志记录 Cookie、查询词或请求正文。执行 `nginx -t` 后再按变更窗口切换。

| 操作 | 预期 |
|---|---|
| 无 Agent 启动，在服务器本机经门户域访问 /health 和 /ready | 均为 200。隔离演练中暂时中断应用库，存活仍为 200，就绪返回 503。恢复后重新检查 |
| 用管理域登录、创建组织和用户、配置基本阅读，用户首次改密 | 仅 Secure、HttpOnly、SameSite=Strict Cookie，门户和管理会话不可互换，旧密码和被撤销会话失效 |
| 用户域访问管理 API、跨域写入、匿名读取、旧 Agent 请求 | 拒绝。按触发层可能为 401、403、404，不得返回资产、工具或凭据 |
| 缺配置、错误域名、旧模式版本、测试标志、演示账户、只读库 | 启动或预检失败。不得关闭校验启动 |
| 合成账号在两副本之间注销或撤权 | 后续读取不得返回原内容。保存双端证据与时间，不记录会话值 |

回退先摘除流量和停止写入，保留现有增量、审计、授权和撤权。0024 不能直接降级到全局表名唯一。仅在确认无待保全写入并完成对账后切换到验证过的恢复库。禁止回到未授权全局入口。该候选单机模板不证明双机容灾、高峰容量或正式认证通过。

## 4　分部门试运行与巡检

1. 按[签收记录](../../docs/v2/native-signoff.md)分开管理门户、智能指引、长任务与合成试验。仅供隔离预发布。部门资产入口通过组织角色逐批授予。授权变动后需复查历史链接与结果。
2. 指引试验在同一部门内同时授予 BASIC、AGENT。设置 `DATACONTROL_SCOPED_GUIDANCE=1` 和 `DATACONTROL_GUIDANCE_COHORT='[["单位ID","部门ID"]]'`，将两个标识换成实际 ID。未列入的单位或部门不能访问。空值、非法格式均不开通。答案来自内部授权元数据，无模型、无外部工具。
3. 任务使用 `DATACONTROL_SCOPED_WORK=1` 与 `DATACONTROL_WORK_COHORT`，名单采用同一格式，只列已通过指引核验的部门。新配置需同时应用于 API、两个 Worker 和接替节点，按批次重新启动。关闭时先停新提交并排空或取消工作，紧急撤权先撤销用户授权并检查所有副本。任务结果仅供本人确认，不能发布或执行 SQL。
4. 指标库在预发布默认关闭。按 [指标库验收手册](../../docs/v2/metric-library.md) 确认资产与发布授权、历史可见范围和复用判定，获批后在全部副本统一设置 `DATACONTROL_SCOPED_METRICS=1` 并重启。分别核对门户、管理端入口及授权 API。回退时全量恢复为 `0`，核对两端菜单隐藏及指标 API 返回 404。配置仅接受 `0` 或 `1`。
4. 把审核后的 `datacontrol-worker@.service`、`datacontrol-maintenance.service` 和 `datacontrol-maintenance.timer` 放入 systemd 单元目录。核对路径、权限和应用库地址。先用相同环境运行 `.venv/bin/python scripts/native_operations.py` 检查对账。它只输出汇总数字。退出码 0 正常，1 有告警，2 配置或执行错误，3 另一个副本持锁。定时巡检默认只读，每 15 分钟加随机延时。另行批准 `--cleanup` 后每批最多删除 1,000 条已过期且创建超过 24 小时的核对引用。审计和任务保留。
5. 两个 API 和两个 Worker 按每进程最多 10 个连接估算为 40 个连接。另加巡检、导入、迁移、接管及 DBA 余量。每个 API 进程最多 8 个进库请求，登录在进入共享名额前独立排队。超载返回 503 和 Retry-After。Worker 进程各有连接池。仍须用目标机器确认预算。
6. `DATACONTROL_OBSERVABILITY=1` 时收集 stderr 脱敏请求事件。按路由模板、状态码、耗时、complete 和响应 X-Request-ID 定位。代理、Uvicorn、APM 和异常收集器不得记录请求参数、正文、票据、Cookie 或连接参数。将 503、积压、失联租约、对账异常和未完成响应接入值班告警，演练到人。复核权限与保留期。

以下命令仅供已配置的独立预发布主机。模板依赖默认路径、本机数据库和审批后的环境文件。

```bash
systemctl daemon-reload
systemctl start datacontrol-maintenance.service
systemctl start datacontrol-maintenance.timer
systemctl start datacontrol-worker@1.service datacontrol-worker@2.service
systemctl status datacontrol-maintenance.timer datacontrol-worker@1.service datacontrol-worker@2.service
```

**回退**　先停流量，保全记录与审计。暂停对应进程并核对租约、审批和未结工单。停止任务可停两个 worker 单元并关闭队列开关。关闭指引需同步清空名单并关闭开关，更新全部 API。若需回到 0024 候选，必须使用已演练的旧版应用与隔离恢复库配对，补偿备份后新增授权、撤权、变更和审计。禁止直接降级带有新写入的数据库，禁止放开全局检索。
