#!/usr/bin/env python3
"""
stutter_monitor.py — Lightweight Windows stutter watchdog & WPR ring-buffer dumper.

Design highlights:
- Uses a single NtQuerySystemInformation(SystemProcessInformation=5) syscall per second
  instead of per-process OpenProcess() loops (zero antivirus/EDR hook friction).
- Detects scheduling/timer stalls directly via monotonic clock delta (> threshold_ms) AND
  supports instant manual capture via a flag file (Trigger-Now.cmd).
- WPR-first capture ordering: stops & flushes the 288 MB RAM ring buffer BEFORE taking
  user-space snapshots so the freeze window is never overwritten.
- 15-second dedup cooldown + millisecond collision-safe filenames.
- Honors pause_until.txt and automatically restarts the WPR ring after each dump.
"""

import argparse
import collections
import ctypes
import ctypes.wintypes as wt
import datetime
import json
import os
import pathlib
import subprocess
import sys
import time
import winreg

# Windows constants
STATUS_INFO_LENGTH_MISMATCH = 0xC0000004
SYSTEM_PROCESS_INFORMATION = 5
CREATE_NO_WINDOW = 0x08000000

ntdll = ctypes.WinDLL("ntdll")
kernel32 = ctypes.WinDLL("kernel32")


class UNICODE_STRING(ctypes.Structure):
    _fields_ = [
        ("Length", wt.USHORT),
        ("MaximumLength", wt.USHORT),
        ("Buffer", ctypes.c_void_p),
    ]


class SYSTEM_PROCESS_INFORMATION_PARTIAL(ctypes.Structure):
    _fields_ = [
        ("NextEntryOffset", wt.ULONG),
        ("NumberOfThreads", wt.ULONG),
        ("WorkingSetPrivateSize", ctypes.c_longlong),
        ("HardFaultCount", wt.ULONG),
        ("NumberOfThreadsHighWatermark", wt.ULONG),
        ("CycleTime", ctypes.c_ulonglong),
        ("CreateTime", ctypes.c_longlong),
        ("UserTime", ctypes.c_longlong),
        ("KernelTime", ctypes.c_longlong),
        ("ImageName", UNICODE_STRING),
        ("BasePriority", ctypes.c_long),
        ("UniqueProcessId", ctypes.c_void_p),
        ("InheritedFromUniqueProcessId", ctypes.c_void_p),
        ("HandleCount", wt.ULONG),
        ("SessionId", wt.ULONG),
        ("UniqueProcessKey", ctypes.c_void_p),
        ("PeakVirtualSize", ctypes.c_size_t),
        ("VirtualSize", ctypes.c_size_t),
        ("PageFaultCount", wt.ULONG),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivatePageCount", ctypes.c_size_t),
        ("ReadOperationCount", ctypes.c_longlong),
        ("WriteOperationCount", ctypes.c_longlong),
        ("OtherOperationCount", ctypes.c_longlong),
        ("ReadTransferCount", ctypes.c_longlong),
        ("WriteTransferCount", ctypes.c_longlong),
        ("OtherTransferCount", ctypes.c_longlong),
    ]


def snapshot_processes() -> list[dict]:
    """Single-syscall process snapshot via NtQuerySystemInformation(5)."""
    buf_size = 512 * 1024
    ret_len = wt.ULONG(0)
    while True:
        buf = (ctypes.c_ubyte * buf_size)()
        status = ntdll.NtQuerySystemInformation(
            SYSTEM_PROCESS_INFORMATION,
            ctypes.byref(buf),
            buf_size,
            ctypes.byref(ret_len),
        ) & 0xFFFFFFFF
        if status == STATUS_INFO_LENGTH_MISMATCH:
            buf_size = max(buf_size * 2, ret_len.value + 65536)
            continue
        if status != 0:
            return []
        break

    base_addr = ctypes.addressof(buf)
    offset = 0
    procs = []
    while True:
        info = SYSTEM_PROCESS_INFORMATION_PARTIAL.from_address(base_addr + offset)
        pid = int(info.UniqueProcessId or 0)
        name = "System Idle Process" if pid == 0 else "System"
        if info.ImageName.Buffer and info.ImageName.Length > 0:
            try:
                name = ctypes.wstring_at(
                    info.ImageName.Buffer, info.ImageName.Length // 2
                )
            except Exception:
                pass
        procs.append(
            {
                "pid": pid,
                "name": name,
                "cpu_100ns": int(info.UserTime + info.KernelTime),
                "ws_mb": round(info.WorkingSetSize / (1024 * 1024), 1),
                "commit_mb": round(info.PrivatePageCount / (1024 * 1024), 1),
                "read_kb": info.ReadTransferCount // 1024,
                "write_kb": info.WriteTransferCount // 1024,
                "threads": info.NumberOfThreads,
                "handles": info.HandleCount,
            }
        )
        if info.NextEntryOffset == 0:
            break
        offset += info.NextEntryOffset
    return procs


def run_wpr(args: list[str], timeout: int = 90) -> tuple[int, str]:
    try:
        res = subprocess.run(
            ["wpr.exe", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        out = (res.stdout + "\n" + res.stderr).strip()
        return res.returncode, out
    except Exception as exc:
        return -1, str(exc)


def start_wpr_ring(wprp_path: pathlib.Path) -> tuple[int, str]:
    # Cancel any stale session quietly first
    run_wpr(["-cancel"], timeout=30)
    return run_wpr(["-start", f"{wprp_path}!StutterRing"], timeout=60)


def check_pause_until(pause_file: pathlib.Path) -> datetime.datetime | None:
    if not pause_file.exists():
        return None
    try:
        raw = pause_file.read_text(encoding="utf-8").strip()
        until = datetime.datetime.fromisoformat(raw)
        if datetime.datetime.now() < until:
            return until
        pause_file.unlink(missing_ok=True)
    except Exception:
        pause_file.unlink(missing_ok=True)
    return None


def unique_prefix(out_dir: pathlib.Path, now: datetime.datetime) -> str:
    base = now.strftime("%Y%m%d_%H%M%S")
    if not (out_dir / f"trace_{base}.etl").exists():
        return base
    return now.strftime("%Y%m%d_%H%M%S_%f")[:-3]


def main() -> int:
    parser = argparse.ArgumentParser(description="Lightweight Windows stutter monitor")
    parser.add_argument("--wprp", required=True, help="Path to stutter_ring.wprp")
    parser.add_argument("--out-dir", required=True, help="Output directory for captures")
    parser.add_argument(
        "--state-dir", required=True, help="State directory for trigger/pause files"
    )
    parser.add_argument(
        "--stall-ms",
        type=float,
        default=350.0,
        help="Auto-trigger threshold for timer stall gap in ms (default: 350)",
    )
    parser.add_argument(
        "--cooldown-sec",
        type=float,
        default=15.0,
        help="Minimum seconds between consecutive captures (default: 15)",
    )
    parser.add_argument(
        "--max-captures",
        type=int,
        default=5,
        help="Stop auto-triggering after N captures to save disk space (default: 5)",
    )
    parser.add_argument(
        "--expire-days",
        type=float,
        default=7.0,
        help="Auto-stop WPR and remove scheduled task after N days; 0 disables (default: 7)",
    )
    args = parser.parse_args()

    wprp_path = pathlib.Path(args.wprp).resolve()
    out_dir = pathlib.Path(args.out_dir).resolve()
    state_dir = pathlib.Path(args.state_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    state_dir.mkdir(parents=True, exist_ok=True)

    trigger_file = state_dir / "trigger.now"
    pause_file = state_dir / "pause_until.txt"
    stop_file = state_dir / "stop.now"
    expire_file = state_dir / "expire_at.txt"
    pid_file = state_dir / "monitor.pid"
    log_file = out_dir / "monitor.log"

    pid_file.write_text(str(os.getpid()), encoding="utf-8")

    expire_at: datetime.datetime | None = None
    if args.expire_days > 0:
        if expire_file.exists():
            try:
                expire_at = datetime.datetime.fromisoformat(
                    expire_file.read_text(encoding="utf-8").strip()
                )
            except Exception:
                expire_at = None
        if expire_at is None:
            expire_at = datetime.datetime.now() + datetime.timedelta(days=args.expire_days)
            expire_file.write_text(expire_at.isoformat(timespec="seconds"), encoding="utf-8")

    def log(msg: str) -> None:
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        line = f"[{ts}] {msg}"
        with log_file.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    log(
        f"Monitor starting (stall_ms={args.stall_ms}, expire_at={expire_at.isoformat(timespec='seconds') if expire_at else 'none'}, wprp={wprp_path})"
    )
    rc, out = start_wpr_ring(wprp_path)
    log(f"Initial WPR start rc={rc} {out}")

    history: collections.deque = collections.deque(maxlen=120)
    prev_procs: dict[int, dict] = {}
    last_capture_mono = -9999.0
    capture_count = 0
    paused_active = False

    poll_interval = 0.25
    last_tick = time.monotonic()
    last_snap = 0.0

    while True:
        if expire_at is not None and datetime.datetime.now() >= expire_at:
            run_wpr(["-cancel"], timeout=30)
            try:
                subprocess.run(
                    ["schtasks.exe", "/Delete", "/TN", "WinStutterCatcher", "/F"],
                    capture_output=True,
                    timeout=15,
                    creationflags=CREATE_NO_WINDOW,
                )
            except Exception:
                pass
            expire_file.unlink(missing_ok=True)
            pid_file.unlink(missing_ok=True)
            log(
                f"Auto-expiry reached ({expire_at.isoformat(timespec='seconds')}). WPR stopped and scheduled task removed."
            )
            return 0

        if stop_file.exists():
            stop_file.unlink(missing_ok=True)
            pid_file.unlink(missing_ok=True)
            run_wpr(["-cancel"], timeout=30)
            log("Stop flag received. Exiting cleanly.")
            return 0

        until = check_pause_until(pause_file)
        if until is not None:
            if not paused_active:
                run_wpr(["-cancel"], timeout=30)
                paused_active = True
                log(f"Paused until {until.isoformat(timespec='seconds')}")
            time.sleep(2.0)
            last_tick = time.monotonic()
            continue
        elif paused_active:
            rc, out = start_wpr_ring(wprp_path)
            paused_active = False
            log(f"Resumed from pause; WPR start rc={rc} {out}")
            last_tick = time.monotonic()

        time.sleep(poll_interval)
        now_mono = time.monotonic()
        delta_ms = (now_mono - last_tick) * 1000.0
        stall_gap_ms = max(0.0, delta_ms - poll_interval * 1000.0)
        last_tick = now_mono

        # Sample process deltas once per second
        if now_mono - last_snap >= 1.0:
            last_snap = now_mono
            cur = snapshot_processes()
            deltas = []
            cur_map = {}
            for p in cur:
                pid = p["pid"]
                cur_map[pid] = p
                old = prev_procs.get(pid)
                if old and old["name"] == p["name"]:
                    d_cpu_ms = (p["cpu_100ns"] - old["cpu_100ns"]) / 10000.0
                    d_io_kb = (p["read_kb"] - old["read_kb"]) + (
                        p["write_kb"] - old["write_kb"]
                    )
                    if d_cpu_ms > 10.0 or d_io_kb > 256:
                        deltas.append(
                            {
                                "pid": pid,
                                "name": p["name"],
                                "cpu_ms": round(d_cpu_ms, 1),
                                "io_kb": int(d_io_kb),
                                "commit_mb": p["commit_mb"],
                            }
                        )
            prev_procs = cur_map
            deltas.sort(key=lambda x: x["cpu_ms"], reverse=True)
            history.append(
                {
                    "ts": datetime.datetime.now().strftime("%H:%M:%S"),
                    "top": deltas[:8],
                }
            )

        manual_trigger = trigger_file.exists()
        auto_trigger = (
            stall_gap_ms >= args.stall_ms and capture_count < args.max_captures
        )

        if not (manual_trigger or auto_trigger):
            continue

        if manual_trigger:
            trigger_file.unlink(missing_ok=True)

        if (now_mono - last_capture_mono) < args.cooldown_sec:
            log(
                f"Skipped duplicate trigger (reason={'manual' if manual_trigger else f'auto {stall_gap_ms:.0f}ms'}) within cooldown"
            )
            continue

        last_capture_mono = now_mono
        reason = "manual" if manual_trigger else f"auto_timer_stall_{stall_gap_ms:.0f}ms"
        stamp = unique_prefix(out_dir, datetime.datetime.now())
        etl_path = out_dir / f"trace_{stamp}.etl"
        meta_path = out_dir / f"snapshot_{stamp}.json"

        # CRITICAL: Flush WPR ring FIRST before any extra work
        log(f"CAPTURING ({reason}) -> {etl_path.name}")
        rc, wpr_out = run_wpr(["-stop", str(etl_path)], timeout=120)
        capture_count += 1
        log(f"WPR stop rc={rc} size={etl_path.stat().st_size if etl_path.exists() else 0} {wpr_out}")

        # Save lightweight rolling context JSON
        meta = {
            "timestamp": datetime.datetime.now().isoformat(timespec="milliseconds"),
            "reason": reason,
            "stall_gap_ms": round(stall_gap_ms, 1),
            "etl_file": etl_path.name,
            "wpr_stop_rc": rc,
            "recent_120s_top_processes": list(history),
        }
        meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

        # Restart ring buffer for next potential capture
        rc2, out2 = start_wpr_ring(wprp_path)
        log(f"WPR ring restarted rc={rc2} {out2}")
        last_tick = time.monotonic()


if __name__ == "__main__":
    raise SystemExit(main())
