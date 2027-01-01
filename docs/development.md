# 后续功能更新指南

## 先确定当前状态

新对话先读 [交接记录](handoff.md)，执行下面的检查。交接文件只记录上一阶段，实际提交、运行版本、发布版本可能不同。跨电脑先拉取已提交的文档，多个聊天共用同一个工作区时需先检查未提交改动。

```powershell
git status -sb
git log -5 --oneline
git ls-remote origin refs/heads/main
git tag --list
Get-Content -Encoding UTF8 src/codex_monitor/__init__.py
Get-Process -Name CodexUsageMonitor,MonitorCore,CodexNetworkCollector -ErrorAction SilentlyContinue | Select-Object Id,ProcessName,Path
```

- **开发环境**使用仓库内 `app` 或 `src/main.py`。普通编译无需私钥，不提供签名更新。仓库里保留的旧统计库不会自动接收日常版的新记录。
- **日常环境**安装在仓库外。通过根目录的 `刻度.exe` 启动。`app/CodexUsageMonitor.exe` 是固定验签入口，`app/MonitorCore.exe` 是可更新程序。不要绕过入口直接运行核心程序。快捷方式和两种启动任务应指向同一个日常版。
- **发布目录**是静态文件集合。不要直接在 `dist/portable` 内安装运行。应用会在安装根目录读写 `config`、`data` 和 `cache`，安装更新时还会替换 README、docs 等受管文件。

## 做一次功能修改

1. 按 [结构说明](architecture.md) 定位模块。先写能复现问题的测试。用量口径看 `usage`，界面看 `ui`，网络看 `network` 与 `src/collector`，更新看 `updates` 与 `packaging/update`，自解压看 `packaging/portable`。
2. 数据源、数据库或偏好格式变化时，检查 `sources.py`、`updates/health.py`、`updates/manifest.py` 和 `Transaction.cs` 的备份范围与兼容契约。需要不兼容变更时设计迁移并验证回退，不能仅修改版本常量放行。
3. 运行专项与全量测试。涉及界面时验证真实控件、键盘和 DPI，尤其要在 150% 下检查输入框和浏览按钮能否被点击。涉及自动启动时同时核对触发器、目标和工作目录。
4. 按 [README](../README.md) 安装依赖。关闭开发版后执行普通构建即可刷新仓库内 `app`。测试时在新的临时目录复制整套开发版，设置隔离的 `CODEX_HOME`，避免写入日常数据库。不需要替换正常运行的日常版。

```powershell
$env:PYTHONPATH = "$PWD\src"
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p 'test_update*.py'
.\.venv\Scripts\python.exe -B -m unittest discover -s tests
.\build.ps1
```

普通构建本身也会跑全量测试及 C# 测试。只需要临时安装包时使用 `.\build.ps1 -Release`，输出在 `build/preview`。不要把预览包拿去做正式更新。

## 两种方式更新同一个日常版

先在设置中确认日常版的当前版本。签名更新必须使用严格更高的三段式版本号。同一补丁版本只使用一套正式文件。同版本重复构建无法通过更新器安装。

### A. 本地编译签名，不上传 GitHub Release

1. 例如正式版为 1.0.0 时，小修复可升为 1.0.1，新功能可升为 1.1.0。在 `src/codex_monitor/__init__.py` 修改版本，同时更新 README、`docs/release.md` 和相关测试。
2. 在可信 Windows 环境按 [维护者检查表](maintainers.md) 的签名命令构建，用原正式密钥和一个新的空闲输出路径。不要把私钥复制到安装目录。运行冒烟测试，确认 PRODUCTION、两份签名和七个组件通过。
3. 备份日常版的 `data` 与 `config`。打开日常版的“设置 → 更新 → 本地更新”，选包含 `update.json` 的那级目录。优先保留全部 13 个文件。只有完整 ZIP 时也必须带同一次构建的 `update.json` 和 `update.json.sig`。
4. 核对版本，点“准备安装 → 安装并重启”。重新打开设置验证版本和安装结果，核对统计、手动数据源、账户开关及自启动任务。完成前保留本地包。此流程不会创建标签或发布。
5. 如果本地先升到 1.0.1，以后在线同为 1.0.1 会跳过。正式公开时沿用已验证的同一批文件，若有新的代码修改就继续升版。仅测试时应使用独立安装和测试密钥，避免日常版提前占用版本号。

### B. 与普通用户一样在线升级

经授权在对应提交创建 `v版本号` 的稳定版 Release，按 [发布检查表](maintainers.md) 上传同批次全部资产。仅把代码推到 main、开放仓库、创建草稿或只打标签都不能提供在线更新。发布后验证匿名获取清单、签名及下载文件。

日常版点“检查更新”查询 GitHub，按提示下载并安装。默认半自动，账户同步开关独立。两种路径使用同一个安装根目录、信任公钥和恢复机制。回退保留最新数据，在“安装与恢复”选择兼容的上一版本。详见 [更新机制](updates.md)。

## 如何让其他对话接上当前工作

完成一个阶段后，检查 `git diff --check`，更新 [交接记录](handoff.md)，分开暂存相关文件并使用英文 Conventional Commits 提交。按用户授权推送当前分支，核对远端 SHA。多人或多对话并行时先重新读取交接文件，合并各自新增内容。交接内容随 Git 文件共享，不会自动广播到已打开聊天。

可将下面这段直接发给新对话。

> 请先读取仓库根目录 AGENTS.md、docs/development.md 和 docs/handoff.md，再核对 Git 状态、近期提交、日常版与发布版本。保留已有修改、正式密钥、数据和配置。完成本次功能后更新测试与交接记录，说明哪些已经实测。除非本次有授权，不打标签、不发布 Release。
