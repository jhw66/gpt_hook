# Windows 发布检查

## 生成候选包

1. 在 `src/codex_monitor/__init__.py` 修改版本。主程序版本资源、托盘、App Server 客户端版本和便携包文件名都使用这个值。采集器按自身 .NET 项目版本构建。可选扩展的版本在 `work-browser/manifest.json` 中独立维护。
2. 更新 `README.md`、`docs/release.md` 和第三方组件说明。按 README 安装依赖。
3. 首次签名时准备独立正式私钥。后续始终使用原密钥，换钥将导致已安装客户端无法验证新版本。仓库内只允许放在已被 Git 忽略的 `signing-local/` 直属目录，或使用仓库外的受限路径。不要提交或分享该目录。请单独做加密离线备份，删除工作区、重新克隆或 `git clean -fdx` 均可能导致本机密钥丢失。临时测试使用不同的密钥，参见[更新说明](updates.md)。
4. 从仓库根目录运行以下命令，指定尚不存在的输出目录。冒烟测试会执行本地构建产物，仅用于可信构建。单独运行 `.\build.ps1 -Release` 只在 `build/preview` 生成无更新签名的预览包。

```powershell
$key = '.\signing-local\CodexUsageMonitor.production.key'
$out = '.\build\release-v1-final'
.\.venv\Scripts\python.exe -B packaging\signed_windows.py --key $key --production --output $out --notes docs\release.md
if ($LASTEXITCODE) { throw 'Build failed' }
.\.venv\Scripts\python.exe -B packaging\smoke_windows.py "$out\CodexUsageMonitor-v1.0.0-windows-x64-portable.zip"
if ($LASTEXITCODE) { throw 'Smoke test failed' }
```

确认输出为 `PRODUCTION`，两份清单验签成功，七个组件逐文件与完整包匹配。将旧的 `dist/portable` 移出后再把整套已验证文件放入该目录。不要混合不同批次的文件。更新清单签名与 Windows Authenticode 是两种独立的签名，本流程只完成前者及安装清单签名。

构建先运行 Python 测试与 C# 进程归组测试，再打包窗口程序、独立采集器和便携启动器。向导使用 Windows 自带的 Framework64 C# 编译器。ZIP 只取临时构建目录下的程序和许可文件，以及明确列出的文档与扩展文件。脚本检查必需文件、意外的运行数据、CRC 和 SHA-256。冒烟测试在临时中文路径中分别解压 ZIP 与 EXE，逐文件比对结果，检查非空目录拒绝覆盖，再使用隔离的 `CODEX_HOME` 和模拟日志，验证二次启动、退出、设置落盘、调用计数和采集器启动或权限提示。

## 手动验收

- 在目标版本的 Windows 10/11 x64 标准用户环境启动，检查托盘、显示与收起、重启和退出。确认无 Codex 时仍能打开网络页。
- 使用测试账户检查登录、切换账户及刷新失败后的提示。对比本地调用、账户总量和 Work 估算，确认显示范围清楚。
- 检查 100%、125%、150% 系统缩放、混合 DPI、左右停靠与显示器热插拔。
- 分别验证拒绝和同意 ETW 授权，确认退出后采集器停止。分别启用两个启动开关，实测重新登录和从商店应用入口打开 Codex，然后恢复原设置。
- 如分发扩展，在 Chrome 和 Edge 选择 `data/work-sync`，核对授权前后、关闭同步页和再次启动后的行为。

## 在 GitHub 发布

1. 使用 `git status -sb`、`git rev-parse HEAD` 和 `git ls-remote origin refs/heads/main` 确认准备发布的源码与远程一致。保留当次构建的哈希和验收结果。
2. 确认发布范围。私有仓库中的 Release 仍仅供有权限的成员访问。如要公开源码，先检查历史提交、个人信息、第三方声明和项目许可。
3. 在 Releases 新建版本，目标选通过验证的提交，标签使用 `v1.0.0`，标题使用“刻度 · Codex v1.0.0”。将 `docs/release.md` 作为正文，上传 `dist/portable` 中的 全部 13 个文件，包括两个便携包、两个 `.sha256`、`core.zip`、`python.zip`、`collector.zip`、`dotnet.zip`、`launcher.zip`、`work.zip`、`docs.zip`、`update.json` 和 `update.json.sig`。只要尚未准备正式发布，就不要创建标签。
4. 发布后匿名检查 `releases/latest/download/update.json` 和签名文件，重新下载并复核校验值。只有公开可读的稳定版才能用于当前客户端的自动检查。不要上传本机运行目录或测试日志。
