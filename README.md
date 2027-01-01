# 刻度 · Codex

Windows x64 桌面侧栏，用来查看 Codex 账户额度、本机任务用量、对话状态和网络流量。支持托盘、边缘把手和可选的状态机器人。独立社区项目，与 OpenAI 无隶属关系。

## 运行 v1.0.0

[下载 Windows x64 自解压版](https://github.com/jhw66/gpt_hook/releases/download/v1.0.0/CodexUsageMonitor-v1.0.0-windows-x64-portable.exe) · [下载 ZIP](https://github.com/jhw66/gpt_hook/releases/download/v1.0.0/CodexUsageMonitor-v1.0.0-windows-x64-portable.zip) · [校验文件和更新说明](https://github.com/jhw66/gpt_hook/releases/tag/v1.0.0)

两种 Windows x64 便携包包含相同的程序和运行库，任选一种即可。

| 下载文件 | 使用方法 |
| --- | --- |
| `CodexUsageMonitor-v1.0.0-windows-x64-portable.exe` | 输入新目录的完整路径，或点“浏览”选空文件夹。确认后只解压一次 |
| `CodexUsageMonitor-v1.0.0-windows-x64-portable.zip` | 完整解压到自选位置，打开 `刻度` 文件夹，双击 `刻度.exe` |

- 用户可选择桌面快捷方式、开始菜单入口、登录 Windows 时启动及完成后打开应用。前三项默认关闭。已有同名的其他快捷方式会被保留。首次使用 ZIP 时由根目录启动器显示选项；已有设置时按住 Shift 双击 `刻度.exe` 可再次打开。
- 以后从所选目录运行 `刻度.exe` 或使用快捷方式。自解压文件可以移走。主程序也可由 `app\CodexUsageMonitor.exe` 直接启动。收起侧栏仍会采集，完全退出请用托盘菜单。
- 向导和启动器使用 Windows 自带的 .NET Framework 4.x。程序内含 Python 和采集器所需的 .NET 10 运行库。请选择只有可信用户可修改、路径较短的本地文件夹。
- 账户页需要本机已登录的 Codex 和可用的 `codex.exe`。网卡统计无需管理员权限，进程统计视 Windows ETW 权限而定。

目标为 Windows 10/11 x64，未逐个版本实机验证。自动启动默认关闭。跟随 Codex 启动依赖商店版应用的激活事件，只有命令行工具时请用 Windows 登录启动。

## 数据与隐私

- 默认读取 `%USERPROFILE%\.codex`，可用 `CODEX_HOME` 指定其他目录。统计数据库和偏好保存在解压目录的 `data` 和 `config` 下。
- 首次打开侧栏时会显示一次数据源引导，跳过后也不会再次自动打开。在“设置 → 常规 → 配置数据源”中可选择数据目录和可信的 `codex.exe`，也可分别恢复自动检测。无 Codex 时仍能使用网络工具，有历史日志时仍能查看本机记录。
- 账户在线同步默认关闭。开启后，程序使用本机 Codex 的登录状态，向 `chatgpt.com` 查询产品分类和对话排行。排行请求包含聊天 ID、创建时间和子代理 ID，不发送标题或正文。接口可用性取决于客户端、账户和服务端。
- 可选浏览器扩展在本机分词。Work 数字只覆盖已加载的可见文字，无法据此推算真实计费用量。公网地址查询和站点检测由用户点击触发。
- “设置 → 更新”默认半自动，启动约 15 秒后及每 12 小时匿名向 GitHub 检查稳定版，下载和安装需确认。可切换为手动检查，也可用“本地更新”选择已签名的发布目录。软件更新独立于账户同步。在线检查需要可公开访问的稳定版资产。
- 旧开发版迁移前先关闭旧版自启动，完全退出并备份 `data` 和 `config`，再将这两个目录复制到新解压且尚未启动的版本。保留原目录，重新配置快捷方式和启动任务。卸载前关闭启动任务并退出，如已启用扩展请另行移除。
- 分享程序时只发送构建生成的便携 ZIP 或自解压 EXE。请勿分享运行目录、数据库、日志或 `config/instance.key`。

[使用指南](docs/guide.md) · [代码结构和数据流](docs/architecture.md) · [更新与回退](docs/updates.md) · [版本说明](docs/release.md) · [第三方组件](docs/third-party.md)

## 许可证

刻度的原创代码采用 [MIT 许可证](https://github.com/jhw66/gpt_hook/blob/main/LICENSE)，允许商用、修改和再分发，需保留版权和许可声明。便携包内见 `licenses/LICENSE`。第三方依赖保留各自许可，其中系统托盘使用 LGPL-3.0-or-later 的 pystray，随包提供可替换的源码和许可文本。详见[第三方组件与替换说明](docs/third-party.md)。

## 从源码构建

在仓库根目录打开 PowerShell，准备 Python 3.12 x64（含 Tk）和 .NET 10 SDK。脚本优先使用 `build/dotnet/dotnet.exe`，其次使用 PATH。首次构建需要联网还原依赖。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\build.ps1 -Release
```

`-Release` 运行 Python 和 C# 测试，在 `build/preview/` 生成无更新签名的预览包和校验文件，不会替换本机程序或正式发布文件。正式签名、验证和发布步骤见源码仓库的 `docs/maintainers.md`。省略此参数会更新 `app`，请先退出正在运行的监视器。两种方式都不会创建 Git 标签或发布到 GitHub。

```powershell
$env:PYTHONPATH = "$PWD\src"
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -B src\main.py
```

后续开发与跨对话交接请在源码仓库查看 `docs/development.md`。

源码运行可使用已有的 `app/collector`。缺少采集器时仍能查看网卡流量。自动启动任务指向打包后的程序。
