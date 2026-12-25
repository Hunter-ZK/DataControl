# R01　原生门户离线候选与落盘核对

适用 Linux 隔离预发布。候选、无签名的本地验收包、共享运行目录分别管理。候选工具不启动服务、不建立账号、不接数据库、不执行迁移。签名、风险核准、双机验收和生产批准需单独取得。请把验证工具本身放在独立可信目录。

## 一、固定构建输入

在一次性、网络隔离的构建机上准备以下材料。禁止从现有运行目录、含真实元数据或凭据的开发环境提取制品。候选、输入、安装三处都使用不同的受控目录，关闭其他写入者。机型仅支持 x86_64 和 aarch64，使用 Linux、Python 3.13 或 3.14、Node 24。保存精确运行时、npm、pip、编译工具版本和构建镜像摘要。

- 干净的 Git 检出，固定 40 位提交。保留完整仓库以检查脚本、迁移及产品 wheel 的应用代码。构建 wheel 请在同一提交的另一份干净副本进行，避免污染候选检出。
- 外部输入目录下的 wheelhouse 只放本机型适用的 datacontrol 产品 wheel 与全部运行依赖，每个包只留一个已审版本。按项目的 postgres extra 准备，包括 psycopg、psycopg-binary。在受控准备机按审核清单下载或构建，再移入构建机。图形模型、Agent 服务、业务库驱动参数和测试材料均不进入安装目录。
- 外部输入目录下的 locks/web.json 和 locks/admin-web.json 分别放两个前端的完整 npm v3 package-lock.json，包括根项目和每个依赖的完整性摘要。使用已审核的 HTTPS 仓库地址，禁止凭据、查询串、本地链接和缺失摘要。预装离线 npm 缓存，保存与锁文件相符的制备记录。缓存应由平台另行归档，目标机无需 Node。
- 入库前独立进行压缩包内容、恶意文件、依赖漏洞、许可证、机密数据和构建来源检查。命令只核验受支持的结构与内容一致性。锁定当前输入不能证明输入本身可信。

示例变量采用隔离目录，按实际批准情况填写。运行命令的 Python 环境须提供支持 dry-run 的 pip。

~~~bash
COMMIT=$(git rev-parse HEAD)
TARGET=linux-x86_64-py3.13
INPUTS=/srv/dc-build/inputs
CANDIDATE=/srv/dc-build/release-001
python scripts/native_offline_layout.py assemble "$CANDIDATE" \
  --inputs "$INPUTS" --commit "$COMMIT" --target "$TARGET"
~~~

构建过程读取完整 wheel 元数据，核对产品 wheel 中每个应用 Python 文件，生成带 SHA-256 的逐包锁，并在本机用 pip 无索引预解析。两端从 Git 跟踪文件单独复制，用给定锁运行 npm 离线安装和构建，不复用历史 dist、本地环境文件或 node_modules。npm 安装钩子默认禁用。构建需防火墙和专属身份隔离，npm 离线参数本身不能代替操作系统隔离。

生成结果包含原候选清单、安装映射、组件清点、锁和候选文件。归档输出的 manifestSha256 及独立审批记录。第二位构建人可使用相同输入在另一目录重建并逐文件核对，摘要不同先检查锁、编译环境和构建输出。这个工具不保证任意工具链版本之间逐字节相同。

## 二、逐文件映射

| 候选位置 | 目标位置或处理 |
|---|---|
| frontend/web/dist、frontend/admin-web/dist | web/dist、admin-web/dist，每个文件核对大小与摘要 |
| images/runtime/scripts | scripts 下仅含 staging_portal、native_operations、native_dictionary、scoped_worker 四个原脚本，以及新增的 native_dictionary_changes 字典变更工具，均为 Python 文件 |
| images/runtime/alembic.ini、images/runtime/migrations | 原路径去掉 images/runtime 前缀，迁移覆盖 0001 至 0030，含 0023、0027 和 0028 |
| images/runtime/templates | templates 目录，保留双域预发布环境空模板和四个 systemd 单元模板。不复制任何有效环境配置 |
| locks/install-map.json | 记录提交、目标平台、版本、每个源文件和目标文件以及摘要。核验时按固定白名单重新推导，拒绝外加路径 |
| locks/python.txt、locks/web.json、locks/admin-web.json、wheelhouse | 作为离线依赖和构建证据保留在候选目录。运行环境另行安装 |
| evidence/component-inventory.json | 逐个列出 Python 和 npm 组件版本、摘要、可读取的许可证声明。缺失声明单列待审，完整 SBOM 和许可证复核另交 |
| candidate-manifest.json | 由原 release_manifest.py 对整个候选清点，顶层白名单未扩大 |

## 三、断网还原

在两台目标机分别执行。必须先通过单位独立签名验签和批准流程，从受信渠道取得摘要、提交、平台。验收工具目录中的 scripts/native_offline_layout.py 与 scripts/release_manifest.py 同样需独立核验，不能从待验候选自行加载。两机使用相同架构和 Python 补丁版本。DEST 为不存在的新版本目录，禁止指向旧版或当前服务。

~~~bash
CANDIDATE=/mnt/approved/release-001
DEST=/opt/datacontrol-001
VERIFY=/opt/approved-tools/scripts/native_offline_layout.py
read -r -p "受信清单摘要 " DIGEST
read -r -p "获准提交 " COMMIT
TARGET=linux-x86_64-py3.13
ARGS=("$CANDIDATE" "$DEST" --digest "$DIGEST" --commit "$COMMIT" --target "$TARGET")
python "$VERIFY" install "${ARGS[@]}"
python "$VERIFY" check "${ARGS[@]}"
~~~

install 先校验候选和安装映射，再写入同一文件系统下的临时目录。全量核对后才提升为目标目录。check 重新核对候选、路径、大小和散列，拒绝缺件、替换、链接、额外文件和错误运行时。失败时停止切换，保留前一版本。报告中的 payloadVerified 仅指干净程序目录。productionApproved、signatureVerified、environmentInstalled 始终为 false。

**必须在建立虚拟环境、写入字节码和配置之前核对落盘。** 后续由平台按目标策略安装依赖。例如可在隔离环境执行以下命令，禁止复用已有环境或开启联网补包。

~~~bash
python -m venv "$DEST/.venv"
"$DEST/.venv/bin/python" -I -m pip --isolated install --no-index --no-cache-dir \
  --only-binary=:all: --require-hashes --find-links "$CANDIDATE/wheelhouse" \
  -r "$CANDIDATE/locks/python.txt"
"$DEST/.venv/bin/python" -I -m pip check
~~~

## 四、独立放行条件

- 两台主机分别留存同一候选摘要、独立验签结果、安装前后清单、环境证明、依赖清单及文件数。缺一项即暂停。
- 在临时应用库分别演练空库升级至 0030 与 0023 → 0027 → 0028 → 0029 → 0030 升级，逐表核对条数、原资产稳定 ID、部门归属、权限、口径版本和工单状态。出现差异先停机保全增量，不回写旧库。
- 独立检查两个前端均可打开，脚本入口可用，停用账号和跨部门访问拒绝。后续双域配置、证书、最小授权及回退按预发布手册执行。模板交付不代表已启用单元。
- 仓库单测使用合成目录和惰性 wheel 元数据，覆盖映射、遗漏、变更、错误平台和中断回滚。它们没有替代真实锁、镜像、签名、双机实测或长期运行观察。
