# 第三方组件

本项目使用 Python 3.12、Tcl/Tk、Pillow、psutil、pystray、six、ttkbootstrap、zstandard、PyInstaller 和 .NET 10。进程采集基于 Microsoft.Diagnostics.Tracing.TraceEvent。Windows ZIP 的 `licenses/` 收录构建环境中这些运行库和工具提供的许可文本及 .NET 组件清单。

- Python 依赖见仓库根目录 `requirements.txt`。pystray 使用 LGPLv3，源码见 [pystray](https://github.com/moses-palmer/pystray)。可以在 Python 环境中替换该库后按 README 重新构建。
- .NET 项目依赖见 `src/collector/CodexNetworkCollector.csproj`。TraceEvent 来自 [Microsoft PerfView](https://github.com/microsoft/perfview)。
- 可选浏览器扩展使用 gpt-tokenizer 4.1.2，许可文本随 `work-browser/LICENSE-tokenizer.txt` 分发。

组件许可仅适用于对应组件。本项目自身尚未声明开源许可证。
