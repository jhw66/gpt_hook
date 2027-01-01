# 刻度 · Codex v1.0.0

首个 Windows x64 便携版。任选自解压 EXE 或 ZIP。自解压向导会将程序展开到你指定的新目录或空目录。ZIP 请完整解压后双击根目录的 `刻度.exe`。两种版本均可选择创建快捷方式和登录自启。常规使用从解压目录启动，保留整个文件夹结构。

## 主要功能

- 首次展开侧栏可选择 Codex 数据目录和程序路径，也可跳过。账户在线同步默认关闭，可在设置中开启。
- 查看 Codex 额度、重置时间、账户用量趋势和对话排行。
- 从本机活动和归档日志统计调用、轮次、子代理、工具耗时和事件时间线。
- 使用可停靠侧栏、托盘、边缘提示和可选机器人查看任务状态。
- 查看网卡速率、每日流量，按需授权 Windows 进程流量采集。支持地址、连通性和应用分流诊断。
- 可选浏览器扩展估算 ChatGPT Work 可见文字的 Token 数量。
- “设置 → 更新”默认在启动约 15 秒后及每 12 小时匿名检查 GitHub。可改为手动检查。也可用“本地更新”选择签名发布目录，安装更高版本。支持按组件下载、完整包重试、异常恢复和兼容版本回退。

## 下载校验

首次安装只需下载文件名含 `windows-x64-portable` 的 EXE 或 ZIP。其余七个组件 ZIP 和 `update.json`、`update.json.sig` 供应用更新使用，无需手动拼装。

将下载的便携包和同名 `.sha256` 文件放到同一目录，在该目录打开 PowerShell。校验 ZIP 时将第一行的扩展名改为 `.zip`。

```powershell
$file = 'CodexUsageMonitor-v1.0.0-windows-x64-portable.exe'
$expected = (Get-Content -LiteralPath "$file.sha256" -Raw).Split(' ')[0]
(Get-FileHash -Algorithm SHA256 -LiteralPath $file).Hash -eq $expected
```

结果为 `True` 表示下载文件与校验文件匹配。程序会校验更新清单和安装清单的数字签名。EXE 未使用 Windows Authenticode 代码签名。

## 许可证与源码

[项目原创代码](https://github.com/jhw66/gpt_hook/tree/v1.0.0)使用 [MIT 许可证](https://github.com/jhw66/gpt_hook/blob/v1.0.0/LICENSE)。系统托盘依赖 pystray，按 LGPL-3.0-or-later 提供。安装目录的 `licenses` 包含许可原文，`docs/third-party.md` 说明如何替换组件。第三方代码和运行库继续适用各自条款。

## 使用限制

- 账户同步使用本机登录状态和在线接口，对话排行请求包含聊天标识、创建时间及子代理标识。客户端版本、登录方式和接口权限会影响可用数据。Work 估算不代表真实账单。
- 网卡数据只覆盖运行期间。拒绝进程采集授权仍可使用本地用量和网卡统计。跟随 Codex 启动需要可用的商店应用激活事件。
- 目标平台为 Windows 10/11 x64。不同系统版本、混合 DPI 多屏、显示器热插拔和重新登录后的计划任务仍需更多实机验证。
- 使用过开发版时，请关闭旧版自动启动，退出并备份 `data` 和 `config`。将这两个目录复制到新解压且尚未运行的版本，再重新创建快捷方式和启动任务。不要覆盖新版程序文件。
