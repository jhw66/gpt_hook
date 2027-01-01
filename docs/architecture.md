# 代码结构与数据流

## 从哪里开始读

| 路径 | 职责 |
| --- | --- |
| `src/main.py`、`src/codex_monitor/paths.py` | 确定便携目录，初始化日志、DPI 和单实例，再创建用量、流量和账户服务 |
| `src/codex_monitor/sources.py` | 统一解析数据目录、CLI、账户同步开关和按目录隔离的本机统计库 |
| `src/codex_monitor/updates/`、`packaging/update/host/` | Python 检查更新、准备文件和验证数据，C# 固定入口和安装引擎验签、切换版本、恢复中断，见[更新与回退](updates.md) |
| `src/codex_monitor/platform/` | `windows.py` 负责窗口、重启与实例通信，`shell.py` 定位系统工具和 Codex，`startup.py` 管理两种当前用户计划任务 |
| `src/codex_monitor/usage/` | `engine.py` 调度扫描和发布快照，`ingestion.py` 解析日志，`state.py` 与 `signals.py` 处理运行状态，`reports.py` 聚合，`account.py` 同步账户，`work_sync.py` 读取估算 |
| `src/codex_monitor/network/` | `meter.py` 统计网卡，`collector.py` 管理进程采集与 SQLite，其他模块负责网卡地址、连通和分流诊断 |
| `src/collector/` | .NET 独立进程。`Program.cs` 订阅 Windows ETW 事件，`ProcessLedger.cs` 按进程归组并汇总 |
| `src/codex_monitor/ui/` | `monitor.py` 管理 Tk 主循环、设置与托盘。`drawer/panel.py` 组合窗口、侧边预览、滚动导航和绘制方法。`pages/` 放具体业务页，账户页面将图表、会话目录和展示格式分别放到 `analysis_charts.py`、`chat_directory.py` 和 `account_display.py`，`pages/network/` 放网络视图 |
| `src/codex_monitor/robots/` | 任务分配、活动选择、姿态和像素图。`ui/topbar.py` 与 `ui/companion.py` 把任务状态显示成机器人和提示 |
| `work-browser/` | 独立可选的 Chromium 扩展，包含已经打包的分词器 |
| `tests/`、`tools/` | 按功能分组的自动测试和手动检查工具。`tools/live_drawer.py` 依赖真实本地数据库，截图可能有私人信息，不在自动测试中运行 |
| `packaging/`、`build.ps1` | Windows 构建、版本资源、依赖声明与 ZIP 校验。`build`、`dist` 和 `app` 都是本地生成目录 |

## 一条日志怎样变成页面上的数字

1. `Sources` 优先读取手选目录，自动模式依次取 `CODEX_HOME` 和 `%USERPROFILE%\.codex`。`Engine.run()` 每轮扫描该目录下 `sessions` 和 `archived_sessions` 中的 JSONL 及压缩日志。用文件大小、修改时间、读取位置和解析状态判断从哪里继续。
2. `LogIngestion.ingest()` 按行解析。普通文件支持续读，压缩文件变化后重放。`event()` 按 `response_id` 去重，按 `thread_id`、`turn_id` 和 `root_turn_id` 关联调用、轮次和子代理。输入已经包含缓存输入，输出已经包含推理输出。例如输入 100、缓存 50、输出 20、推理 10，对应合计 120。
3. `Engine.titles()` 读取 `session_index.jsonl`、`state_5.sqlite`、`sqlite/codex.db` 补充标题和桌面目录。`thread_history_1.sqlite`、`logs_2.sqlite`、系统连通状态和桌面日志只在证据足够时补充状态。索引版本变化可能使部分信息缺失。
4. `Engine.publish()` 生成对话和轮次快照，关联可用的 Work 估算，预计算常用报表。`Monitor.refresh()` 在 Tk 主线程更新侧栏和顶部状态。新增页面可从 `ui/drawer/panel.py` 的 `draw()` 分派开始找。修改统计口径先看 `usage/reports.py` 和 `tests/usage/`。

## 与本地记录并行的数据

- **账户**。在线同步默认关闭。开启后，`codex.exe app-server --stdio` 提供 `account/rateLimits/read` 与 `account/usage/read`。分类与排行读取本机 `auth.json` 中匹配账户的令牌，向 `https://chatgpt.com/backend-api/wham/usage/` 下的分类和排行接口发请求。令牌仅用于认证。快照按账户 ID 摘要分区，历史额度保留 90 天。相对消耗百分比不能反推单条聊天的 Token。
- **Work**。可选扩展 `observe.js` 读取已渲染消息，授权的同步页 `sync.js` 用本地分词器估算，按聊天和提问标识保存计数与观察时间。`work_sync.py` 只关联已有桌面目录的聊天。纯桌面目录可能只有标题和活动标记。估算保持独立，不加入本地 Codex 调用总数。
- **网络**。`psutil` 每秒读取网卡累计值并计算差量。ETW 采集器写出 TCP/UDP 事件和进程日汇总，Python 按文件断点和序号导入。单轮只显示同一时段的进程流量，并发轮次会共享事件。网卡与 ETW 的统计范围不同，不能相加。
- **诊断**。地址页读取本机接口，公网对比按需访问 ipify。连通检测对指定站点发 HTTPS HEAD。应用分流只读关联本机连接与可用的 Mihomo 管道快照，匹配不足时只给出推断。目标和转发链留在内存。

## 文件与备份

`packaging/portable/` 包含便携启动器和向导。构建时先生成根目录的 `刻度.exe`，将其与主程序、运行库、文档和扩展一起压成 ZIP，再将同一 ZIP 嵌入自解压 EXE。自解压时校验内置 ZIP，文件只在目标目录下暂存和展开。首次运行 ZIP 或按住 Shift 打开启动器时显示选项。

Windows 快捷方式和任务计划仅在选择后创建。其余由刻度管理的运行文件均以便携目录为根。Codex 自身的登录和会话日志、浏览器的扩展授权与 Windows 系统记录由各自程序管理。选用 Work 扩展时请指定本目录下的 `data/work-sync`。

所有相对路径从 `app` 的上一级计算。源码模式下为仓库根目录。

| 路径 | 内容 |
| --- | --- |
| `config/sources.json` | 数据源目录、CLI 路径、在线同步偏好 |
| `cache/updates/` | 更新清单、下载分片、安装暂存、上一个版本与恢复材料 |
| `data/monitor.sqlite3` 或 `data/monitor-<目录摘要>.sqlite3` | 线程元数据、调用、阶段、轮次、事件去重、读取位置和解析诊断 |
| `data/account.sqlite3` | 账户快照与额度历史 |
| `data/network-*.jsonl`、`data/network.sqlite3` | 采集器事件、样本、进程日统计和导入位置 |
| `data/traffic-today.json` | 当天和过往各日的网卡收发量 |
| `data/work-sync/*.json` | 可选的 Work 统计快照 |
| `config/settings.json`、`config/instance.key` | 用户偏好和本机实例间通信密钥 |
| `logs/monitor.log`、`temp/`、`cache/` | 轮转错误日志、诊断和停止信号、运行缓存 |

退出后备份 `data` 和 `config`，跨电脑迁移时让新机器自行生成 `instance.key`。本机日志与网络历史没有统一的自动过期机制，需留意磁盘占用。切换账户不会清空本机记录。同步故障先检查界面数据源状态，再看 `logs/monitor.log`，反馈问题前请移除路径、标识和隐私内容。
