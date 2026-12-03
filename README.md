# Windows Flight Recorder (`win-flight-recorder`)

English | [简体中文](./README.zh-CN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![OS: Windows 10/11](https://img.shields.io/badge/OS-Windows%2010%2F11-0078D6.svg)](#)
[![Zero External Dependencies](https://img.shields.io/badge/Analyzer-Pure%20Python%20(Zero%20ADK)-brightgreen.svg)](#)

**A lightweight, RAM-only, self-destructing "blackbox" flight recorder & zero-ADK pure-Python ETW forensic analyzer for catching ANY transient Windows issue the moment it happens.**

### Built for Transient Problems That Vanish Before You Open Task Manager
- Intermittent 1–2 second mouse / desktop freezes
- Audio crackling, robotic glitches, or dropouts (`Audio Event 118`)
- Brief black screens / GPU frame drops / power state glitches
- Sudden unexplained CPU spikes or SSD hang/stalls
- Mystery flashing console windows, runaway background process spawns, or high-frequency DLL injections
- Hardware/firmware freezes (AMD fTPM `PA-410`, BIOS SMI) that **LatencyMon completely misses**

---

## Why Not Just LatencyMon or Default WPR/WPA?

| Tool | Limitation | How `win-flight-recorder` Solves It |
|---|---|---|
| **LatencyMon** | Only measures software DPC/ISR latency; completely misses hardware/firmware all-core stalls (`DPC < 0.5 ms` during a 1.2 s freeze!) and doesn't show process/DLL triggers. | Records full kernel `SampledProfile`, `DPC/ISR`, `Process/ImageLoad`, `DiskIO`, `Audio`, `Kernel-Power`, and `DxgKrnl` in one unified timeline. |
| **Default WPR** | Default CPU/General profiles flood the ring buffer in **4–6 seconds** (because of `CSwitch`/`ReadyThread` stacks) or thrash your SSD continuously. | Tuned **288 MB RAM-only circular ring buffer** (`stutter_ring.wprp`): **0 SSD wear** until triggered, holds **10–22 minutes** of live history with **0 dropped events**. |
| **Windows Performance Analyzer (WPA)** | Requires downloading ~1 GB Windows ADK and has a steep learning curve. | Includes **`analyzer/analyze_etl.py`** — a **zero-dependency pure-Python `ctypes` (`advapi32.dll`)** ETW analyzer that gives you a clear root-cause report in ~20 seconds. |
| **Always-on monitors** | Poll every process with `OpenProcess()` (fighting antivirus/EDR hooks) and leave clutter behind. | Uses a single `NtQuerySystemInformation(5)` syscall per second, flushes WPR *first* before snapshotting, and ships with `Pause-Until.ps1` + one-click `Self-Destruct.ps1`. |

---

## Quick Start

### Option A: Out-of-the-Box Download (Recommended — Just Double-Click)

1. Download the latest release zip (**`win-flight-recorder-v1.0.1.zip`**) from [**Releases**](https://github.com/ATP-01/win-flight-recorder/releases/latest) and unzip it anywhere.
2. Double-click **`1-Install-And-Start.cmd`** (accept UAC prompt) to start the 288 MB RAM-only blackbox ring buffer (**automatically stops & cleans up its scheduled task after 7 days**, so you never have to worry about forgetting it!).
3. The instant you feel *any* glitch (audio crackle, brief freeze, mystery flash window, SSD lag), double-click **`2-Trigger-Capture-Now.cmd`** (no admin needed!) — it freezes the last **10–22 minutes** of kernel history into `outputs\`.
4. Double-click **`3-Analyze-ETL-Drop-Here.cmd`** (or drag-and-drop any `.etl` file onto it) to get an instant forensic report without installing Windows ADK.
5. Need to pause while gaming? Double-click **`4-Pause-1-Hour.cmd`**. Want to stop early? Double-click **`5-Uninstall-Self-Destruct.cmd`** to remove everything cleanly while keeping `outputs\`.

### Option B: PowerShell / CLI Usage

#### 1. Start the Blackbox Ring Buffer (Administrator PowerShell)

```powershell
# Starts a 288 MB RAM-only WPR ring buffer + lightweight watchdog (auto-triggers on >= 350 ms stalls)
.\capture\Install-StutterCapture.ps1
```

- **Zero continuous disk writes**: Everything stays in 288 MB of RAM until a glitch is caught.
- **Manual trigger anytime**: The instant you feel *any* glitch (audio crackle, brief freeze, mystery flash window, SSD lag), double-click **`capture\Trigger-Now.cmd`** — it freezes the last **10–22 minutes** of kernel history into `outputs\trace_YYYYMMDD_HHMMSS.etl`!
- **Need to pause while gaming/benchmarking?** Run `.\capture\Pause-Until.ps1 -Minutes 120` (or `-Until "23:30"`).
- **Check status anytime**: Double-click **`capture\Status-Check.cmd`**.

### 2. Analyze the Captured `.etl` Without Installing Windows ADK

```powershell
python .\analyzer\analyze_etl.py .\outputs\trace_YYYYMMDD_HHMMSS.etl
```

Optional flags:
- `--gap-ms 30` — Global all-core freeze gap threshold in milliseconds (default: `30`)
- `--window-sec 5` — Seconds before the freeze to correlate process launches & DLL loads (default: `5`)
- `--json report.json` — Also save the full structured forensic report as JSON

### 3. Clean Uninstall (Preserves All Captured Traces)

Once you've caught your issue, run:

```powershell
.\capture\Self-Destruct.ps1
```

It cleanly stops WPR, removes the Scheduled Task, deletes state files, and keeps your `outputs\` folder intact.

---

## Example Real-World Output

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

> **Did your trace show sawtooth all-core stalls with low DPC/ISR + `oneauth.dll`/`tbs.dll` on an older AMD Ryzen 5000 laptop?**
> Check out our companion mitigation guide & scripts: [**ryzen-ftpm-stutter-mitigation**](https://github.com/ATP-01/ryzen-ftpm-stutter-mitigation).

---

## Repository Layout

```text
win-flight-recorder/
├── profiles/
│   └── stutter_ring.wprp           # Tuned 288 MB RAM-only circular WPR profile
├── capture/
│   ├── stutter_monitor.py          # Single-syscall watchdog + WPR-first dumper
│   ├── Install-StutterCapture.ps1  # One-command installer (PS 5.1 & PS 7 compatible)
│   ├── Pause-Until.ps1             # Temporarily pause recording
│   ├── Trigger-Now.cmd             # One-click manual blackbox dump
│   ├── Status-Check.cmd            # Check WPR & monitor status + captured files
│   └── Self-Destruct.ps1           # Clean uninstall (preserves outputs/)
└── analyzer/
    └── analyze_etl.py              # Zero-ADK pure-Python ctypes ETW analyzer
```

## Requirements

- Windows 10 / 11 (64-bit) with built-in `wpr.exe` (included with Windows)
- Python 3.10+ (standard library only — `pip install` NOT needed)
- Administrator privileges for starting/stopping WPR capture (analyzing `.etl` files runs without admin)

## License

[MIT](LICENSE)
