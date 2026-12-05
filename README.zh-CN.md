# Windows ETW 飞行记录器

[English](./README.md) | 简体中文

[![最新版本](https://img.shields.io/github/v/release/ATP-01/win-flight-recorder?color=475569)](https://github.com/ATP-01/win-flight-recorder/releases/latest)
[![MIT 许可证](https://img.shields.io/badge/license-MIT-475569)](LICENSE)

本工具使用 Windows 事件跟踪（ETW）记录和分析偶发的桌面卡顿、音频异常及短时性能问题。Windows 性能记录器（WPR）将近期事件保存在 288 MB 的内存环形缓冲区中。触发采集后，可用随附的 Python 分析器读取导出的 `.etl` 文件，无需安装 Windows 评估和部署工具包（ADK）。

## 工作流程

```mermaid
flowchart LR
    A["Windows ETW 事件"] --> B["WPR 内存环形缓冲区"]
    B --> C["手动触发或检测到卡顿"]
    C --> D["将 ETL 跟踪写入磁盘"]
    D --> E["生成 Python 分析报告"]
```

缓冲区填满后会覆盖最早的事件，因此可回溯的时长取决于事件产生速率。分析器会列出跟踪记录中的时间间隔、DPC 和 ISR 耗时、音频事件及邻近的进程活动，为排查提供线索。

## 运行环境

- 64 位 Windows 10 或 11，并提供 Windows 性能记录器（`wpr.exe`）。
- Python 3.10 或更高版本，且已加入 `PATH`。监控器和分析器均使用 Python 标准库。
- 安装和管理记录任务需要管理员权限。监控器启动后，手动触发和离线分析可在普通权限下执行。

## 快速开始

在[最新发行版](https://github.com/ATP-01/win-flight-recorder/releases/latest)下载 ZIP 并解压。

| 操作 | 命令文件 | 结果 |
| --- | --- | --- |
| 启动记录 | `1-Install-And-Start.cmd` | 启动 WPR 并安装计划任务。监控器默认配置为七天后到期。 |
| 保存跟踪 | `2-Trigger-Capture-Now.cmd` | 将近期跟踪导出到 `outputs/`。建议在出现异常后尽快触发。 |
| 分析跟踪 | `3-Analyze-ETL-Drop-Here.cmd` | 分析 `outputs/` 中最新的跟踪，或拖入的 `.etl` 文件，并在同目录生成 `.report.txt` 报告。 |
| 暂停监控 | `4-Pause-1-Hour.cmd` | 暂停监控一小时。 |
| 卸载 | `5-Uninstall-Self-Destruct.cmd` | 停止记录并移除监控器。已采集的跟踪可在 `outputs/` 中查看。 |

安装脚本会先取消当前正在运行的 WPR 记录。运行脚本前，请先保存其他 WPR 会话。

## PowerShell 与 Python 命令

```powershell
# 在管理员 PowerShell 中启动记录
.\capture\Install-StutterCapture.ps1

# 触发采集并查询监控状态
.\capture\Trigger-Now.cmd
.\capture\Status-Check.cmd

# 分析已保存的跟踪
python .\analyzer\analyze_etl.py .\outputs\trace_YYYYMMDD_HHMMSS.etl

# 暂停监控，或在排查结束后卸载
.\capture\Pause-Until.ps1 -Minutes 120
.\capture\Self-Destruct.ps1
```

| 分析参数 | 作用 |
| --- | --- |
| `--gap-ms 30` | 设置标记跟踪间隔的最小时长，单位为毫秒，默认 30。 |
| `--window-sec 5` | 设置回溯跟踪间隔前进程及 DLL 活动的时长，单位为秒，默认 5。 |
| `--json report.json` | 同时将分析报告保存为 JSON。 |

## 分析报告示例

以下示例展示了所有 CPU 核心上的跟踪间隔，以及相近时间内的音频事件和身份验证或 TPM 活动。可以根据这些时间关联继续排查。

```text
============================================================================
WIN-FLIGHT-RECORDER | ZERO-ADK ETW FORENSIC REPORT
============================================================================
File       : trace_20261202_202747.etl (88.75 MB)
Active Span: 20:12:43.927 -> 20:27:48.600 (904.67s) | CPUs: 16
Events     : 6,719,641 | Lost Events: 0 | Lost Buffers: 0
Max DPC/ISR: DPC = 2.18 ms | ISR = 0.13 ms
Audio 118  : 21x (20:27:44.607 -> 20:27:45.247)

--- AUTOMATED VERDICT ---
  * HARDWARE/FIRMWARE ALL-CORE FREEZE DETECTED: 18 consecutive global gaps
    (total 1146.4 ms frozen, median 66.3 ms, freeze density 87%) while max
    DPC=2.18 ms and max ISR=0.13 ms. Strongly matches AMD Ryzen fTPM
    SPI-flash stall (PA-410) or BIOS SMI.
  * AUDIO GLITCH CONFIRMED: 21x Microsoft-Windows-Audio Event 118.
  * AUTH / TPM TRIGGER CORRELATED RIGHT BEFORE FREEZE: oneauth.dll,
    aadWamExtension.dll, AAD.Core.dll, wlidsvc.dll, tbs.dll.
```

如果旧款 Ryzen 5000 笔记本的跟踪结果提示问题可能涉及 AMD fTPM，请参阅[配套缓解方案](https://github.com/ATP-01/ryzen-ftpm-stutter-mitigation)。

## 目录结构

| 路径 | 内容 |
| --- | --- |
| [`profiles/`](profiles/) | WPR 记录配置 |
| [`capture/`](capture/) | 监控、采集、暂停、状态查询和清理脚本 |
| [`analyzer/`](analyzer/) | ETL 分析器 |

## 许可证

[MIT](LICENSE)
