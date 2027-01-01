# 许可证与第三方组件

刻度的原创代码使用 MIT 许可证，版权署名为 jhw66。源码仓库根目录的 `LICENSE` 与便携包内的 `licenses/LICENSE` 内容相同。分发原创代码或其实质性部分时须保留版权及许可声明。下列组件由各自权利人授权，项目 MIT 许可不改变它们的条款。

## Windows x64 v1.0.0 随包清单

| 组件 | 许可或分发依据 | 安装目录中的文本及说明 |
| --- | --- | --- |
| CPython 3.12.10、标准库和相关二进制依赖 | PSF 及各组件条款 | `licenses/python.txt` 含历史声明、libffi、Apache 2.0 和 Microsoft Distributable Code 的分发条件 |
| Tcl/Tk 8.6.15、zlib 1.3.1 | Tcl/Tk 宽松许可、zlib | `licenses/tcl.txt`、`licenses/tk8.6.txt`、`licenses/zlib.txt` |
| Pillow 13.0.0 | MIT-CMU 及其内嵌库各自的许可 | `licenses/pillow-13.0.0/LICENSE` 保留随轮子提供的第三方声明 |
| psutil 7.2.2、six 1.17.0 | BSD-3-Clause、MIT | `licenses/psutil-7.2.2/LICENSE`、`licenses/six-1.17.0/LICENSE` |
| pystray 0.19.5 | LGPL-3.0-or-later | `licenses/pystray-0.19.5/COPYING` 与 `COPYING.LGPL`，另见下文 |
| zstandard 0.25.0、Zstandard 1.5.7 | BSD-3-Clause，底层库采用其 BSD 选项 | `licenses/zstandard-0.25.0/LICENSE`、`licenses/zstd.txt` |
| ttkbootstrap 2.2.12、Bootstrap Icons | 元数据为 MIT AND (Apache-2.0 OR BSD-2-Clause)，选用 Apache-2.0 选项。图标为 MIT | `licenses/ttkbootstrap-2.2.12/LICENSE`、`licenses/python.txt` 中的 Apache 2.0 全文、`app/_internal/ttkbootstrap/assets/icons/LICENSE` |
| PyInstaller 6.22.3 | GPL-2.0-or-later，带引导程序例外。运行时钩子按 Apache-2.0 分发 | `licenses/pyinstaller-6.22.3/COPYING.txt`，使用原版引导程序 |
| .NET 10.0.15、Microsoft.Extensions 6.0.0 组件 | MIT 及第三方声明 | `licenses/dotnet/` 下的许可、第三方声明、`packages.txt` 和各包的文本 |
| TraceEvent 3.1.21、NETCore.Client 0.2.510501 | NuGet 包声明 MIT，© Microsoft Corporation. All rights reserved. | `licenses/dotnet-diagnostics.txt`。随 Windows 工具链分发的原生组件保留各自权利及限制 |
| gpt-tokenizer 4.1.2 及相关分词资料 | MIT | `work-browser/LICENSE-tokenizer.txt` 和 `licenses/tiktoken.txt` |

仅面向 Windows x64 分发。Microsoft 运行时、诊断工具及其他可再分发二进制文件仍受各自条款约束。再分发时须保留相应通知，并遵守 `licenses/python.txt` 中 Microsoft Distributable Code 的限制，不得移除声明、暗示微软背书或将受限文件另行用于未经授权的平台。

## 替换托盘库

刻度使用 [pystray](https://github.com/moses-palmer/pystray)（Copyright © 2016–2022 Moses Palmér）。库及其使用适用 GNU LGPL 第 3 版或更新版本。允许按许可修改该库，并为调试这些修改进行逆向工程。完整 GPLv3 与 LGPLv3 文本随包提供。

1. 完全退出刻度。在自己的测试副本中备份 `app/_internal/pystray/`。
2. 该目录含可读的 Python 源码。修改或换成接口兼容的版本，保留包结构和所需依赖，重新启动。无需项目私钥或在线服务。
3. 官方更新会检查受管文件的完整性。安装官方更新或回退前先另存修改并恢复原版库。也可以从与版本对应的公开源码按 README 构建自己的程序，普通构建无需正式签名。

## 复核来源

Python 版本和安装包许可证来自构建环境及 `requirements.txt`。采集器以发布后的 `CodexNetworkCollector.deps.json` 和各 NuGet 包的元数据为准。补充原文来自 [Tcl](https://github.com/tcltk/tcl/blob/core-8-6-15/license.terms)、[zlib](https://github.com/madler/zlib/blob/v1.3.1/LICENSE)、[Zstandard](https://github.com/facebook/zstd/blob/v1.5.7/LICENSE)、[tiktoken](https://github.com/openai/tiktoken/blob/main/LICENSE)、[PerfView](https://github.com/microsoft/perfview/blob/main/LICENSE.TXT) 与 [.NET Diagnostics](https://github.com/dotnet/diagnostics/blob/8c08c89a0643d31db91e119b1adb463be3e0ffe5/LICENSE.TXT)。后两者的许可原文相同，合并保存一份。
