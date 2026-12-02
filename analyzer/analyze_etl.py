#!/usr/bin/env python3
"""
analyze_etl.py — Zero-ADK pure-Python Windows ETW (.etl) flight-recorder forensic analyzer.

Requires ZERO external packages and ZERO Windows ADK / WPA installation.
Uses built-in Windows advapi32.dll (OpenTraceW / ProcessTrace / CloseTrace) via ctypes.

What it detects automatically for ANY transient Windows issue:
  1. Global all-CPU hardware freeze holes (e.g., AMD Ryzen fTPM sawtooth ~60-70ms bursts
     or BIOS SMI stalls that LatencyMon completely misses because kernel DPC/ISR < 1 ms).
  2. Kernel DPC & ISR execution latency spikes + offending .sys driver attribution.
  3. Audio glitch correlation (Microsoft-Windows-Audio Event 118: Pump missed deadline).
  4. Process spawn storms (mystery flashing consoles, runaway background helpers) and
     pre-freeze process/DLL trigger timelines (including auth/TPM DLLs).
  5. Overall kernel driver CPU breakdown (SampledProfile) & slow Disk I/O (>= 80 ms).
  6. Automated root-cause heuristic verdict.

Usage:
    python analyze_etl.py path/to/trace.etl
    python analyze_etl.py path/to/trace.etl --gap-ms 30 --window-sec 5 --json report.json
"""

import argparse
import bisect
import collections
import ctypes
import ctypes.wintypes as wt
import datetime
import json
import os
import pathlib
import struct
import sys
import uuid

# ---- Win32 / ETW GUIDs ----
GUID_PERFINFO = uuid.UUID("ce1dbfb4-137e-4da6-87b0-3f59aa102cbc")
GUID_PROCESS = uuid.UUID("3d6fa8d0-fe05-11d0-9dda-00c04fd7ba7c")
GUID_IMAGE = uuid.UUID("2cb15d1d-5fc1-11d2-abe1-00a0c911f518")
GUID_DISKIO = uuid.UUID("3d6fa8d4-fe05-11d0-9dda-00c04fd7ba7c")
GUID_AUDIO = uuid.UUID("ae4bd3be-f36f-45b6-8d21-bdd6fb832853")  # Microsoft-Windows-Audio

PROCESS_TRACE_MODE_EVENT_RECORD = 0x10000000
PROCESS_TRACE_MODE_RAW_TIMESTAMP = 0x00001000
INVALID_PROCESSTRACE_HANDLE = ctypes.c_uint64(-1).value
FILETIME_EPOCH_DIFF = 116444736000000000  # 100ns intervals between 1601 and 1970

WATCH_DLL_KEYWORDS = (
    "oneauth",
    "aadwam",
    "wlidsvc",
    "wlidprov",
    "tbs.dll",
    "tpm",
    "tokenbroker",
    "aad.core",
)


# ---- ctypes ETW structures (x64 Windows) ----
class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class SYSTEMTIME(ctypes.Structure):
    _fields_ = [
        ("wYear", wt.WORD),
        ("wMonth", wt.WORD),
        ("wDayOfWeek", wt.WORD),
        ("wDay", wt.WORD),
        ("wHour", wt.WORD),
        ("wMinute", wt.WORD),
        ("wSecond", wt.WORD),
        ("wMilliseconds", wt.WORD),
    ]


class TIME_ZONE_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("Bias", wt.LONG),
        ("StandardName", wt.WCHAR * 32),
        ("StandardDate", SYSTEMTIME),
        ("StandardBias", wt.LONG),
        ("DaylightName", wt.WCHAR * 32),
        ("DaylightDate", SYSTEMTIME),
        ("DaylightBias", wt.LONG),
    ]


class TRACE_LOGFILE_HEADER(ctypes.Structure):
    _fields_ = [
        ("BufferSize", wt.ULONG),
        ("Version", wt.ULONG),
        ("ProviderVersion", wt.ULONG),
        ("NumberOfProcessors", wt.ULONG),
        ("EndTime", ctypes.c_int64),
        ("TimerResolution", wt.ULONG),
        ("MaximumFileSize", wt.ULONG),
        ("LogFileMode", wt.ULONG),
        ("BuffersWritten", wt.ULONG),
        ("StartBuffers", wt.ULONG),
        ("PointerSize", wt.ULONG),
        ("EventsLost", wt.ULONG),
        ("CpuSpeedInMHz", wt.ULONG),
        ("LoggerName", wt.LPWSTR),
        ("LogFileName", wt.LPWSTR),
        ("TimeZone", TIME_ZONE_INFORMATION),
        ("BootTime", ctypes.c_int64),
        ("PerfFreq", ctypes.c_int64),
        ("StartTime", ctypes.c_int64),
        ("ReservedFlags", wt.ULONG),
        ("BuffersLost", wt.ULONG),
    ]


class EVENT_DESCRIPTOR(ctypes.Structure):
    _fields_ = [
        ("Id", wt.USHORT),
        ("Version", ctypes.c_ubyte),
        ("Channel", ctypes.c_ubyte),
        ("Level", ctypes.c_ubyte),
        ("Opcode", ctypes.c_ubyte),
        ("Task", wt.USHORT),
        ("Keyword", ctypes.c_uint64),
    ]


class EVENT_HEADER(ctypes.Structure):
    _fields_ = [
        ("Size", wt.USHORT),
        ("HeaderType", wt.USHORT),
        ("Flags", wt.USHORT),
        ("EventProperty", wt.USHORT),
        ("ThreadId", wt.ULONG),
        ("ProcessId", wt.ULONG),
        ("TimeStamp", ctypes.c_int64),
        ("ProviderId", GUID),
        ("EventDescriptor", EVENT_DESCRIPTOR),
        ("KernelTime", wt.ULONG),
        ("UserTime", wt.ULONG),
        ("ActivityId", GUID),
    ]


class ETW_BUFFER_CONTEXT(ctypes.Structure):
    _fields_ = [
        ("ProcessorNumber", ctypes.c_ubyte),
        ("Alignment", ctypes.c_ubyte),
        ("LoggerId", wt.USHORT),
    ]


class EVENT_RECORD(ctypes.Structure):
    _fields_ = [
        ("EventHeader", EVENT_HEADER),
        ("BufferContext", ETW_BUFFER_CONTEXT),
        ("ExtendedDataCount", wt.USHORT),
        ("UserDataLength", wt.USHORT),
        ("ExtendedData", ctypes.c_void_p),
        ("UserData", ctypes.c_void_p),
        ("UserContext", ctypes.c_void_p),
    ]


class EVENT_TRACE_HEADER(ctypes.Structure):
    _fields_ = [
        ("Size", wt.USHORT),
        ("HeaderType", ctypes.c_ubyte),
        ("MarkerFlags", ctypes.c_ubyte),
        ("Type", ctypes.c_ubyte),
        ("Level", ctypes.c_ubyte),
        ("Version", wt.USHORT),
        ("ThreadId", wt.ULONG),
        ("ProcessId", wt.ULONG),
        ("TimeStamp", ctypes.c_int64),
        ("Guid", GUID),
        ("KernelTime", wt.ULONG),
        ("UserTime", wt.ULONG),
    ]


class EVENT_TRACE(ctypes.Structure):
    _fields_ = [
        ("Header", EVENT_TRACE_HEADER),
        ("InstanceId", wt.ULONG),
        ("ParentInstanceId", wt.ULONG),
        ("ParentGuid", GUID),
        ("MofData", ctypes.c_void_p),
        ("MofLength", wt.ULONG),
        ("BufferContext", ETW_BUFFER_CONTEXT),
    ]


EVENT_RECORD_CALLBACK = ctypes.WINFUNCTYPE(None, ctypes.POINTER(EVENT_RECORD))
BUFFER_CALLBACK = ctypes.WINFUNCTYPE(wt.ULONG, ctypes.c_void_p)


class EVENT_TRACE_LOGFILEW(ctypes.Structure):
    _fields_ = [
        ("LogFileName", wt.LPWSTR),
        ("LoggerName", wt.LPWSTR),
        ("CurrentTime", ctypes.c_int64),
        ("BuffersRead", wt.ULONG),
        ("ProcessTraceMode", wt.ULONG),
        ("CurrentEvent", EVENT_TRACE),
        ("LogfileHeader", TRACE_LOGFILE_HEADER),
        ("BufferCallback", BUFFER_CALLBACK),
        ("BufferSize", wt.ULONG),
        ("Filled", wt.ULONG),
        ("EventsLost", wt.ULONG),
        ("EventRecordCallback", EVENT_RECORD_CALLBACK),
        ("IsKernelTrace", wt.ULONG),
        ("Context", ctypes.c_void_p),
    ]


def ft_to_local_str(ft: int) -> str:
    if ft <= FILETIME_EPOCH_DIFF:
        return "00:00:00.000"
    sec = (ft - FILETIME_EPOCH_DIFF) / 1e7
    dt = datetime.datetime.fromtimestamp(sec)
    return dt.strftime("%H:%M:%S.%f")[:-3]


def read_c_wstring(buf: bytes, offset: int) -> str:
    end = offset
    n = len(buf)
    while end + 1 < n and not (buf[end] == 0 and buf[end + 1] == 0):
        end += 2
    try:
        return buf[offset:end].decode("utf-16le", errors="ignore")
    except Exception:
        return ""


class DriverMap:
    """Fast binary-search kernel/driver address-to-name resolver."""

    def __init__(self) -> None:
        self._dirty = False
        self._entries: dict[int, tuple[int, str]] = {}
        self._starts: list[int] = []
        self._ends: list[int] = []
        self._names: list[str] = []

    def add(self, base: int, size: int, path: str) -> None:
        if base >= 0xFFFF800000000000 and size > 0:
            name = os.path.basename(path) if path else f"0x{base:x}"
            self._entries[base] = (base + size, name)
            self._dirty = True

    def _rebuild(self) -> None:
        items = sorted(self._entries.items())
        self._starts = [k for k, _ in items]
        self._ends = [v[0] for _, v in items]
        self._names = [v[1] for _, v in items]
        self._dirty = False

    def resolve(self, addr: int) -> str:
        if addr < 0xFFFF800000000000:
            return "USERMODE"
        if self._dirty:
            self._rebuild()
        idx = bisect.bisect_right(self._starts, addr) - 1
        if 0 <= idx < len(self._starts) and addr < self._ends[idx]:
            return self._names[idx]
        return f"UNKNOWN_KERNEL(0x{addr:x})"


def analyze_etl(
    etl_path: pathlib.Path, gap_ms: float = 30.0, window_sec: float = 5.0
) -> dict:
    advapi32 = ctypes.WinDLL("advapi32")
    advapi32.OpenTraceW.argtypes = [ctypes.POINTER(EVENT_TRACE_LOGFILEW)]
    advapi32.OpenTraceW.restype = ctypes.c_uint64
    advapi32.ProcessTrace.argtypes = [
        ctypes.POINTER(ctypes.c_uint64),
        wt.ULONG,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    advapi32.ProcessTrace.restype = wt.ULONG
    advapi32.CloseTrace.argtypes = [ctypes.c_uint64]
    advapi32.CloseTrace.restype = wt.ULONG

    perf_guid_bytes = GUID_PERFINFO.bytes_le
    proc_guid_bytes = GUID_PROCESS.bytes_le
    img_guid_bytes = GUID_IMAGE.bytes_le
    disk_guid_bytes = GUID_DISKIO.bytes_le
    audio_guid_bytes = GUID_AUDIO.bytes_le

    driver_map = DriverMap()
    pid_names: dict[int, str] = {}
    proc_spawns: list[tuple[int, int, str]] = []  # (raw_ts, pid, image)
    proc_spawn_counts: collections.Counter = collections.Counter()
    all_img_loads: list[tuple[int, int, str]] = []  # (raw_ts, pid, basename)
    watch_dll_loads: list[tuple[int, int, str, str]] = []  # (raw_ts, pid, proc, dll)

    total_events = 0
    active_start_ts = 0
    last_ts = 0
    prev_ts = 0
    global_gaps: list[tuple[float, int, int]] = []  # (ms, start_raw_ts, end_raw_ts)

    dpc_max_ms = 0.0
    isr_max_ms = 0.0
    dpc_spikes: list[tuple[float, int, int]] = []  # (ms, raw_ts, routine_addr)
    isr_spikes: list[tuple[float, int, int]] = []  # (ms, raw_ts, routine_addr)
    sample_addrs: collections.Counter = collections.Counter()

    audio_missed: list[tuple[int, int]] = []  # (raw_ts, pid)
    slow_disk: list[tuple[float, str, int, int]] = []  # (ms, rw, kb, raw_ts)
    total_disk_bytes = 0

    perf_freq = 10_000_000
    clock_type = 1  # 1 = QPC, 2 = SystemTime
    end_time_ft = 0
    ticks_per_ms = 10_000.0

    def on_event(rec_ptr):
        nonlocal total_events, active_start_ts, last_ts, prev_ts, dpc_max_ms, isr_max_ms, total_disk_bytes
        rec = rec_ptr.contents
        hdr = rec.EventHeader
        ts = hdr.TimeStamp
        total_events += 1

        if ts > 0:
            if active_start_ts == 0:
                active_start_ts = ts
            if prev_ts > 0 and ts > prev_ts:
                dt_ms = (ts - prev_ts) / ticks_per_ms
                if dt_ms > 10_000.0:
                    # Circular ring-buffer wrap jump from session header to active rolling window
                    active_start_ts = ts
                    global_gaps.clear()
                elif dt_ms >= gap_ms:
                    global_gaps.append((dt_ms, prev_ts, ts))
            if ts > prev_ts:
                prev_ts = ts
            if ts > last_ts:
                last_ts = ts

        g_bytes = ctypes.string_at(ctypes.byref(hdr.ProviderId), 16)
        opcode = hdr.EventDescriptor.Opcode
        ulen = rec.UserDataLength
        udata_ptr = rec.UserData

        if g_bytes == perf_guid_bytes and udata_ptr:
            # 46 = SampledProfile (IP at offset 0, 8 bytes on x64)
            if opcode == 46 and ulen >= 8:
                ip = struct.unpack_from("<Q", ctypes.string_at(udata_ptr, 8), 0)[0]
                sample_addrs[ip >> 12] += 1
            # 66 = ThreadedDPC, 68 = DPC, 69 = TimerDPC: InitialTime(8), Routine(8)
            elif opcode in (66, 68, 69) and ulen >= 16:
                raw = ctypes.string_at(udata_ptr, 16)
                init_t, routine = struct.unpack_from("<qQ", raw, 0)
                if 0 < init_t <= ts:
                    dur_ms = (ts - init_t) / ticks_per_ms
                    if dur_ms < 10_000.0:
                        if dur_ms > dpc_max_ms:
                            dpc_max_ms = dur_ms
                        if dur_ms >= 2.0:
                            dpc_spikes.append((dur_ms, ts, routine))
            # 67 = ISR: InitialTime(8), Routine(8)
            elif opcode == 67 and ulen >= 16:
                raw = ctypes.string_at(udata_ptr, 16)
                init_t, routine = struct.unpack_from("<qQ", raw, 0)
                if 0 < init_t <= ts:
                    dur_ms = (ts - init_t) / ticks_per_ms
                    if dur_ms < 10_000.0:
                        if dur_ms > isr_max_ms:
                            isr_max_ms = dur_ms
                        if dur_ms >= 1.0:
                            isr_spikes.append((dur_ms, ts, routine))

        elif g_bytes == img_guid_bytes and udata_ptr and ulen >= 56:
            # ImageLoad (10) / ImageDCStart (3) / ImageDCEnd (4) on x64
            if opcode in (3, 4, 10):
                raw = ctypes.string_at(udata_ptr, ulen)
                img_base, img_size, img_pid = struct.unpack_from("<QQI", raw, 0)
                fn_off = raw.find(b"\\\x00")
                if fn_off < 48:
                    fn_off = 56 if len(raw) > 56 else 48
                path = read_c_wstring(raw, fn_off)
                bname = os.path.basename(path)
                if img_base >= 0xFFFF800000000000:
                    driver_map.add(img_base, img_size, path)
                if opcode == 10 and bname:
                    all_img_loads.append((ts, img_pid, bname))
                    low = bname.lower()
                    if any(k in low for k in WATCH_DLL_KEYWORDS):
                        watch_dll_loads.append(
                            (ts, img_pid, pid_names.get(img_pid, "?"), bname)
                        )

        elif g_bytes == proc_guid_bytes and udata_ptr and ulen >= 32:
            # Process Start (1) / DCStart (3) / DCEnd (4) on x64
            if opcode in (1, 3, 4):
                raw = ctypes.string_at(udata_ptr, ulen)
                pid = struct.unpack_from("<I", raw, 8)[0]
                exe_idx = raw.lower().find(b".exe\x00")
                if exe_idx != -1:
                    start = exe_idx
                    while start > 0 and 32 <= raw[start - 1] < 127:
                        start -= 1
                    img_name = raw[start : exe_idx + 4].decode("ascii", errors="ignore")
                else:
                    img_name = ""
                if img_name:
                    pid_names[pid] = img_name
                    if opcode == 1:
                        proc_spawns.append((ts, pid, img_name))
                        proc_spawn_counts[img_name] += 1

        elif g_bytes == audio_guid_bytes:
            if hdr.EventDescriptor.Id == 118:
                audio_missed.append((ts, hdr.ProcessId))

        elif g_bytes == disk_guid_bytes and udata_ptr and ulen >= 48:
            if opcode in (10, 11):
                raw = ctypes.string_at(udata_ptr, 48)
                xfer_size = struct.unpack_from("<I", raw, 8)[0]
                resp_ticks = struct.unpack_from("<q", raw, 40)[0]
                total_disk_bytes += xfer_size
                if perf_freq > 0 and resp_ticks > 0:
                    dur_ms = (resp_ticks / perf_freq) * 1000.0
                    if 80.0 <= dur_ms < 60_000.0:
                        slow_disk.append(
                            (dur_ms, "R" if opcode == 10 else "W", xfer_size // 1024, ts)
                        )

    cb_ref = EVENT_RECORD_CALLBACK(on_event)
    logfile = EVENT_TRACE_LOGFILEW()
    logfile.LogFileName = str(etl_path)
    logfile.ProcessTraceMode = (
        PROCESS_TRACE_MODE_EVENT_RECORD | PROCESS_TRACE_MODE_RAW_TIMESTAMP
    )
    logfile.EventRecordCallback = cb_ref

    handle = advapi32.OpenTraceW(ctypes.byref(logfile))
    if handle == INVALID_PROCESSTRACE_HANDLE:
        raise RuntimeError(
            f"OpenTraceW failed for {etl_path} (WinError={ctypes.get_last_error()})"
        )

    if logfile.LogfileHeader.PerfFreq > 0:
        perf_freq = logfile.LogfileHeader.PerfFreq
    clock_type = logfile.LogfileHeader.ReservedFlags
    end_time_ft = logfile.LogfileHeader.EndTime
    ticks_per_ms = (perf_freq / 1000.0) if clock_type == 1 else 10_000.0

    events_lost = logfile.LogfileHeader.EventsLost
    buffers_lost = logfile.LogfileHeader.BuffersLost
    num_cpus = logfile.LogfileHeader.NumberOfProcessors

    try:
        h_arr = (ctypes.c_uint64 * 1)(handle)
        rc = advapi32.ProcessTrace(h_arr, 1, None, None)
        if rc != 0:
            raise RuntimeError(f"ProcessTrace returned error code {rc}")
    finally:
        advapi32.CloseTrace(handle)

    def ts_to_str(raw_ts: int) -> str:
        if raw_ts <= 0:
            return "00:00:00.000"
        if clock_type == 1 and end_time_ft > FILETIME_EPOCH_DIFF and last_ts > 0:
            delta_100ns = int(((last_ts - raw_ts) / perf_freq) * 10_000_000.0)
            return ft_to_local_str(end_time_ft - delta_100ns)
        return ft_to_local_str(raw_ts)

    # Resolve kernel driver CPU shares from page-bucketed SampledProfile
    driver_samples: collections.Counter = collections.Counter()
    total_samples = 0
    for page, cnt in sample_addrs.items():
        total_samples += cnt
        driver_samples[driver_map.resolve(page << 12)] += cnt

    # Resolve DPC / ISR top spikes
    dpc_spikes.sort(reverse=True)
    isr_spikes.sort(reverse=True)
    top_dpc = [
        {"ms": round(ms, 2), "time": ts_to_str(ts), "driver": driver_map.resolve(r)}
        for ms, ts, r in dpc_spikes[:10]
    ]
    top_isr = [
        {"ms": round(ms, 2), "time": ts_to_str(ts), "driver": driver_map.resolve(r)}
        for ms, ts, r in isr_spikes[:10]
    ]

    # Cluster global gaps into bursts (gaps within 1.5s of each other),
    # excluding the final 3 seconds (WPR -stop flush artifact).
    tail_cutoff = int(3.0 * 1000.0 * ticks_per_ms)
    cluster_gap = int(1.5 * 1000.0 * ticks_per_ms)
    active_gaps = [g for g in global_gaps if (last_ts - g[2]) > tail_cutoff]

    clusters: list[list[tuple[float, int, int]]] = []
    for g in active_gaps:
        if not clusters or (g[1] - clusters[-1][-1][2]) > cluster_gap:
            clusters.append([g])
        else:
            clusters[-1].append(g)

    def cluster_metrics(cl: list[tuple[float, int, int]]) -> tuple[int, float, float, float]:
        gaps_ms = sorted(g[0] for g in cl)
        med = gaps_ms[len(gaps_ms) // 2]
        max_g = gaps_ms[-1]
        total_ms = sum(gaps_ms)
        span_ms = max(1.0, (cl[-1][2] - cl[0][1]) / ticks_per_ms)
        density = total_ms / span_ms
        # High-density multi-hole hardware freeze burst (e.g. AMD fTPM 16x66ms = ~87% frozen)
        # OR a single extreme freeze >= 150ms. Cleanly separates from tickless idle (~35ms scattered).
        is_hw_burst = 1 if (len(cl) >= 5 and med >= 55.0 and density >= 0.70) or max_g >= 150.0 else 0
        return (is_hw_burst, total_ms, med, density)

    ranked_clusters = sorted(
        clusters,
        key=lambda cl: (cluster_metrics(cl)[0], cluster_metrics(cl)[3], cluster_metrics(cl)[1]),
        reverse=True,
    )
    worst_cluster = ranked_clusters[0] if ranked_clusters else []
    worst_is_hw, worst_total_ms, worst_med_ms, worst_density = (
        cluster_metrics(worst_cluster) if worst_cluster else (0, 0.0, 0.0, 0.0)
    )

    # Correlate processes & DLLs in [-window_sec, +1s] around the worst hardware freeze (or audio glitch)
    focus_ts = 0
    if worst_is_hw:
        focus_ts = worst_cluster[0][1]
    elif audio_missed:
        focus_ts = audio_missed[0][0]

    pre_freeze_events: list[dict] = []
    if focus_ts > 0:
        win_start = focus_ts - int(window_sec * 1000.0 * ticks_per_ms)
        win_end = focus_ts + int(1000.0 * ticks_per_ms)
        for ts, pid, img in proc_spawns:
            if win_start <= ts <= win_end:
                pre_freeze_events.append(
                    {
                        "ts": ts,
                        "time": ts_to_str(ts),
                        "rel_ms": round((ts - focus_ts) / ticks_per_ms, 1),
                        "type": "PROC_START",
                        "pid": pid,
                        "proc": img,
                        "detail": img,
                    }
                )
        for ts, pid, dll in all_img_loads:
            if win_start <= ts <= win_end:
                low = dll.lower()
                if any(k in low for k in WATCH_DLL_KEYWORDS):
                    pre_freeze_events.append(
                        {
                            "ts": ts,
                            "time": ts_to_str(ts),
                            "rel_ms": round((ts - focus_ts) / ticks_per_ms, 1),
                            "type": "WATCH_DLL",
                            "pid": pid,
                            "proc": pid_names.get(pid, "?"),
                            "detail": dll,
                        }
                    )
        pre_freeze_events.sort(key=lambda x: x["ts"])

    # Automated diagnostic verdict
    verdicts = []
    if worst_is_hw:
        if dpc_max_ms < 5.0 and isr_max_ms < 2.0:
            verdicts.append(
                f"HARDWARE/FIRMWARE ALL-CORE FREEZE DETECTED: {len(worst_cluster)} consecutive global gaps "
                f"(total {worst_total_ms:.1f} ms frozen, median {worst_med_ms:.1f} ms, freeze density {worst_density*100:.0f}%) "
                f"while max DPC={dpc_max_ms:.2f} ms and max ISR={isr_max_ms:.2f} ms. "
                f"Strongly matches AMD Ryzen fTPM SPI-flash stall (PA-410) or BIOS SMI."
            )
        else:
            verdicts.append(
                f"GLOBAL FREEZE WITH ELEVATED KERNEL LATENCY: {len(worst_cluster)} gaps ({worst_total_ms:.1f} ms), "
                f"max DPC={dpc_max_ms:.2f} ms, max ISR={isr_max_ms:.2f} ms."
            )
    elif dpc_max_ms >= 5.0 or isr_max_ms >= 2.0:
        verdicts.append(
            f"KERNEL DRIVER LATENCY SPIKE: max DPC={dpc_max_ms:.2f} ms, max ISR={isr_max_ms:.2f} ms. "
            f"Inspect top DPC/ISR driver list."
        )
    else:
        verdicts.append(
            "No severe all-core hardware freeze burst or kernel DPC/ISR spike found in active trace window."
        )

    if audio_missed:
        verdicts.append(
            f"AUDIO GLITCH CONFIRMED: {len(audio_missed)}x Microsoft-Windows-Audio Event 118 "
            f"({ts_to_str(audio_missed[0][0])} -> {ts_to_str(audio_missed[-1][0])})."
        )
    if any(e["type"] == "WATCH_DLL" for e in pre_freeze_events):
        dlls = sorted({e["detail"] for e in pre_freeze_events if e["type"] == "WATCH_DLL"})
        verdicts.append(
            f"AUTH / TPM TRIGGER CORRELATED RIGHT BEFORE FREEZE: {', '.join(dlls)}."
        )

    slow_disk.sort(reverse=True)
    duration_sec = (
        (last_ts - active_start_ts) / (1000.0 * ticks_per_ms)
        if last_ts > active_start_ts
        else 0.0
    )

    return {
        "file": str(etl_path),
        "size_mb": round(etl_path.stat().st_size / (1024 * 1024), 2),
        "cpus": num_cpus,
        "duration_sec": round(duration_sec, 2),
        "start_time": ts_to_str(active_start_ts),
        "end_time": ts_to_str(last_ts),
        "total_events": total_events,
        "events_lost": events_lost,
        "buffers_lost": buffers_lost,
        "max_dpc_ms": round(dpc_max_ms, 2),
        "max_isr_ms": round(isr_max_ms, 2),
        "top_dpc": top_dpc,
        "top_isr": top_isr,
        "audio_event_118_count": len(audio_missed),
        "audio_event_118_first": ts_to_str(audio_missed[0][0]) if audio_missed else None,
        "audio_event_118_last": ts_to_str(audio_missed[-1][0]) if audio_missed else None,
        "worst_freeze_is_hardware": bool(worst_is_hw),
        "worst_freeze_cluster": [
            {
                "gap_ms": round(ms, 2),
                "start": ts_to_str(s),
                "end": ts_to_str(e),
            }
            for ms, s, e in (worst_cluster[:30] if worst_is_hw else [])
        ],
        "worst_freeze_total_ms": round(worst_total_ms, 2) if worst_is_hw else 0.0,
        "pre_freeze_timeline": pre_freeze_events,
        "all_watch_dll_loads": [
            {
                "time": ts_to_str(ts),
                "pid": pid,
                "proc": pid_names.get(pid, proc),
                "dll": dll,
            }
            for ts, pid, proc, dll in watch_dll_loads
        ],
        "top_process_spawns": proc_spawn_counts.most_common(12),
        "top_kernel_drivers_cpu": [
            {
                "driver": drv,
                "samples": cnt,
                "pct": round((cnt / total_samples) * 100.0, 2) if total_samples else 0.0,
            }
            for drv, cnt in driver_samples.most_common(12)
        ],
        "total_disk_io_mb": round(total_disk_bytes / (1024 * 1024), 2),
        "slow_disk_io": [
            {"ms": round(ms, 2), "op": op, "kb": kb, "time": ts_to_str(ts)}
            for ms, op, kb, ts in slow_disk[:10]
        ],
        "verdicts": verdicts,
    }


def print_report(r: dict) -> None:
    print("=" * 76)
    print("WIN-FLIGHT-RECORDER | ZERO-ADK ETW FORENSIC REPORT")
    print("=" * 76)
    print(f"File       : {os.path.basename(r['file'])} ({r['size_mb']} MB)")
    print(f"Active Span: {r['start_time']} -> {r['end_time']} ({r['duration_sec']}s) | CPUs: {r['cpus']}")
    print(f"Events     : {r['total_events']:,} | Lost Events: {r['events_lost']} | Lost Buffers: {r['buffers_lost']}")
    print(f"Max DPC/ISR: DPC = {r['max_dpc_ms']} ms | ISR = {r['max_isr_ms']} ms")
    print(
        f"Audio 118  : {r['audio_event_118_count']}x"
        + (f" ({r['audio_event_118_first']} -> {r['audio_event_118_last']})" if r["audio_event_118_count"] else "")
    )
    print("\n--- AUTOMATED VERDICT ---")
    for v in r["verdicts"]:
        print(f"  * {v}")

    if r["worst_freeze_cluster"]:
        print(
            f"\n--- HARDWARE FREEZE BURST ({len(r['worst_freeze_cluster'])} gaps, total {r['worst_freeze_total_ms']} ms) ---"
        )
        for g in r["worst_freeze_cluster"][:25]:
            print(f"  {g['gap_ms']:7.2f} ms | {g['start']} -> {g['end']}")

    if r["pre_freeze_timeline"]:
        print("\n--- PRE-FREEZE TRIGGER TIMELINE (relative to freeze start) ---")
        for e in r["pre_freeze_timeline"]:
            print(
                f"  [{e['time']}] ({e['rel_ms']:+7.1f} ms) | {e['type']:10s} | PID={e['pid']:5d} ({e['proc']}) | {e['detail']}"
            )

    if r["all_watch_dll_loads"]:
        print("\n--- ALL WATCHED AUTH / TPM DLL LOADS IN TRACE ---")
        for d in r["all_watch_dll_loads"][:25]:
            print(f"  [{d['time']}] PID={d['pid']:5d} ({d['proc']}) | {d['dll']}")

    if r["top_dpc"]:
        print("\n--- TOP KERNEL DPC SPIKES (>= 2 ms) ---")
        for d in r["top_dpc"][:8]:
            print(f"  {d['ms']:6.2f} ms | {d['time']} | {d['driver']}")

    if r["top_process_spawns"]:
        print("\n--- TOP PROCESS SPAWNS IN ACTIVE TRACE ---")
        for proc, cnt in r["top_process_spawns"][:10]:
            print(f"  {cnt:5d}x | {proc}")

    print("\n--- OVERALL CPU SAMPLED PROFILE BY KERNEL DRIVER ---")
    for drv in r["top_kernel_drivers_cpu"][:10]:
        print(f"  {drv['pct']:6.2f}% ({drv['samples']:7d}) | {drv['driver']}")

    print(f"\n--- DISK I/O (Total: {r['total_disk_io_mb']} MB | Slow >= 80 ms: {len(r['slow_disk_io'])}) ---")
    for io in r["slow_disk_io"][:8]:
        print(f"  {io['ms']:7.2f} ms | {io['op']} | {io['kb']:5d} KB | [{io['time']}]")
    print("=" * 76)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Zero-ADK pure-Python Windows ETW flight-recorder forensic analyzer"
    )
    parser.add_argument("etl", help="Path to .etl trace file")
    parser.add_argument(
        "--gap-ms", type=float, default=30.0, help="Global gap threshold in ms (default: 30)"
    )
    parser.add_argument(
        "--window-sec",
        type=float,
        default=5.0,
        help="Seconds before freeze to correlate process/DLL triggers (default: 5)",
    )
    parser.add_argument("--json", dest="json_out", help="Optional path to save JSON report")
    args = parser.parse_args()

    etl_path = pathlib.Path(args.etl).resolve()
    if not etl_path.exists():
        print(f"Error: file not found: {etl_path}", file=sys.stderr)
        return 1

    report = analyze_etl(etl_path, gap_ms=args.gap_ms, window_sec=args.window_sec)
    print_report(report)
    if args.json_out:
        pathlib.Path(args.json_out).write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"JSON report saved to: {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
