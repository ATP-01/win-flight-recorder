# Windows 飞行黑匣子 (`win-flight-recorder`)

[English](./README.md) | 简体中文

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![OS: Windows 10/11](https://img.shields.io/badge/OS-Windows%2010%2F11-0078D6.svg)](#)
[![零外部依赖](https://img.shields.io/badge/%E5%88%86%E6%9E%90%E5%99%A8-%E7%BA%AF%20Python%20(%E5%85%8D%E8%A3%85%20ADK)-brightgreen.svg)](#)

**轻量、纯内存环形缓冲、可一键自毁清理的 Windows“飞行黑匣子”抓包器 + 免装 ADK 纯 Python ETW 鉴证分析工具——专抓一切“等你打开任务管理器就已经消失了”的瞬时系统故障。**

### 适用场景（不止抓卡顿！）
- 偶发 1–2 秒整机冻屏 / 鼠标定格
- 音频爆音、电音卡顿、声画断流（`Microsoft-Windows-Audio Event 118`）
- 瞬时黑屏、掉帧、显卡或电源状态异常抖动
- 莫名其妙的瞬时 CPU 飙升或固态硬盘 I/O 假死
- 一闪而过的神秘黑框窗口、后台进程高频偷跑或异常 DLL 注入风暴
- **LatencyMon 完全抓不到的底层硬件/固件卡死**（如 AMD fTPM `PA-410`、BIOS SMI 中断）

---

## 为什么不用 LatencyMon 或默认 WPR/WPA？

| 传统工具 | 常见痛点 | `win-flight-recorder` 的解法 |
|---|---|---|
| **LatencyMon** | 只测软件层 DPC/ISR 耗时，遇到硬件/固件层全核冻屏（卡死 1.2 秒但 DPC 仅 `0.44 ms`）会直接误判“一切正常”，且看不到进程/DLL 诱因。 | 同步记录内核 `SampledProfile`、`DPC/ISR`、`Process/ImageLoad`、`DiskIO`、`Audio`、`Kernel-Power` 与 `DxgKrnl` 完整时间线。 |
| **默认 WPR 配置** | 默认 Profile 开满调用栈和线程切换，**4~6 秒**就把缓冲区冲爆，或者持续往硬盘写大文件损耗 SSD。 | 调优后的 **288 MB 纯内存环形缓冲**（`stutter_ring.wprp`）：**平时 0 硬盘写入**，稳定保留 **10~22 分钟** 现场且 **0 丢事件**。 |
| **WPA（Windows 性能分析器）** | 需要下载 ~1 GB 的 Windows ADK，界面复杂上手门槛极高。 | 自带 **`analyzer/analyze_etl.py`** —— **零第三方包、纯 Python `ctypes`（直调 `advapi32.dll`）**，20 秒自动吐出根因诊断报告。 |
| **常驻监控脚本** | 反复遍历 `OpenProcess()` 容易与火绒/杀软冲突，用完还残留一堆计划任务和垃圾文件。 | 每秒仅 1 次 `NtQuerySystemInformation(5)` 系统调用；触发时**优先落盘 WPR** 防覆盖；内置 `Pause-Until.ps1` 与一键 **`Self-Destruct.ps1`**。 |

---

## 快速开始

### 方式一：直接下载开箱即用（推荐，双击即可）

1. 前往 [**Releases 页面**](https://github.com/ATP-01/win-flight-recorder/releases/latest) 下载最新版 **`win-flight-recorder-v1.0.2.zip`** 并解压到任意目录。
2. 双击 **`1-Install-And-Start.cmd`**（点“是”授予管理员权限），启动 288 MB 纯内存环形黑匣子（平时 0 硬盘写入，且**默认 7 天后自动停止并清理计划任务**，忘了关也完全放心）。
3. 以后无论遇到什么瞬时怪现象（卡顿、爆音、闪黑框、掉帧），**双击 `2-Trigger-Capture-Now.cmd`**（无需管理员权限！），立刻定格过去 **10~22 分钟** 的内核现场到 `outputs\` 目录。
4. 双击 **`3-Analyze-ETL-Drop-Here.cmd`**（或把任意 `.etl` 文件直接拖到它上面），免装 ADK 自动输出并保存根因分析报告。
5. 打游戏前想暂停？双击 **`4-Pause-1-Hour.cmd`**。想提前关闭？双击 **`5-Uninstall-Self-Destruct.cmd`**（自动保留你的 `outputs\` 证据文件）。

### 方式二：PowerShell 命令行用法

#### 1. 启动黑匣子环形录制（管理员 PowerShell）

```powershell
# 启动 288 MB 纯内存环形 WPR 缓冲 + 轻量守护进程（检测到 >= 350 ms 调度卡顿自动抓包）
.\capture\Install-StutterCapture.ps1
```

- **平时零硬盘磨损**：所有内核事件全部在 288 MB 内存中滚动覆盖，只有触发抓包时才落盘一次。
- **随时一键“留证”**：无论遇到什么瞬时怪现象（爆音、卡顿、闪黑框、掉帧），**双击 `capture\Trigger-Now.cmd`**，立刻把过去 **10~22 分钟** 的内核完整现场定格保存到 `outputs\trace_YYYYMMDD_HHMMSS.etl`！
- **打游戏/跑分前想临时暂停？** 运行 `.\capture\Pause-Until.ps1 -Minutes 120`（或 `-Until "23:30"`）。
- **随时查看状态**：双击 **`capture\Status-Check.cmd`**。

### 2. 免装 ADK，纯 Python 一键分析 `.etl`

```powershell
python .\analyzer\analyze_etl.py .\outputs\trace_YYYYMMDD_HHMMSS.etl
```

常用可选参数：
- `--gap-ms 30` — 全核冻屏空洞检测阈值（默认 `30` 毫秒）
- `--window-sec 5` — 关联冻屏前多少秒内的进程启动与敏感 DLL 加载（默认 `5` 秒）
- `--json report.json` — 同时导出完整结构化 JSON 报告

### 3. 抓完一键自毁卸载（保留所有已抓文件）

```powershell
.\capture\Self-Destruct.ps1
```

自动停止 WPR、卸载计划任务、清理状态文件，仅保留你的 `outputs\` 证据目录，不留系统垃圾。

---

## 真实诊断报告示例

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

> **如果你的报告同样出现了“低 DPC/ISR + 锯齿状全核冻屏 + `oneauth.dll`/`tbs.dll` 触发链”，且你是停更 BIOS 的老款 AMD Ryzen 5000 笔记本：**
> 请移步配套缓解方案仓库：[**ryzen-ftpm-stutter-mitigation**](https://github.com/ATP-01/ryzen-ftpm-stutter-mitigation)（保留微软账户 & Edge 同步的一键可逆缓解脚本）。

---

## 目录结构

```text
win-flight-recorder/
├── profiles/
│   └── stutter_ring.wprp           # 调优版 288 MB 纯内存环形 WPR 配置文件
├── capture/
│   ├── stutter_monitor.py          # 单系统调用守护进程 + WPR 优先落盘器
│   ├── Install-StutterCapture.ps1  # 一键安装启动（兼容 PS 5.1 与 PS 7）
│   ├── Pause-Until.ps1             # 定时暂停/恢复
│   ├── Trigger-Now.cmd             # 双击立刻抓包留证
│   ├── Status-Check.cmd            # 查看 WPR、监听状态与已抓文件
│   └── Self-Destruct.ps1           # 一键清理卸载（保留 outputs/）
└── analyzer/
    └── analyze_etl.py              # 零 ADK 纯 Python ctypes ETW 分析器
```

## 运行环境

- Windows 10 / 11（64 位），使用系统自带 `wpr.exe`
- Python 3.10+（仅用标准库，无需 `pip install` 任何依赖）
- 安装/启停 WPR 抓包需要管理员权限；离线运行 `analyze_etl.py` 分析 `.etl` **无需管理员权限**

## 开源协议

[MIT](LICENSE)
