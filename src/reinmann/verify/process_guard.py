"""
src/reinmann/verify/process_guard.py — Process-Tree Resource Guard & Safe Atomic I/O

Provides:
  1. `atomic_write_text_safe`: fsync + Windows PermissionError retry backoff around `os.replace`
     (safe under OneDrive / antivirus file-lock contention).
  2. `run_bounded_subprocess`: cross-platform bounded subprocess runner with hard wall-clock
     timeout, optional virtual/commit memory limit, and full process-tree termination
     (Windows Job Object `KILL_ON_JOB_CLOSE` + `TerminateJobObject` + `taskkill /T /F`;
     POSIX `setsid` + `RLIMIT_AS` + `os.killpg`).
"""
from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any


def atomic_write_text_safe(path: Path, text: str, retries: int = 5) -> None:
    """Atomically writes UTF-8 text with fsync and Windows PermissionError retry backoff."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        delay = 0.03
        for attempt in range(max(1, int(retries))):
            try:
                os.replace(tmp, target)
                return
            except PermissionError:
                if attempt >= retries - 1:
                    raise
                time.sleep(delay)
                delay *= 2.0
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _attach_windows_job(pid: int, memory_limit_mb: int) -> Any:
    """Attaches a Windows process handle to a Job Object enforcing kill-on-close & memory cap."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    JobObjectExtendedLimitInformation = 9
    PROCESS_SET_QUOTA = 0x0100
    PROCESS_TERMINATE = 0x0001

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_uint64),
            ("WriteOperationCount", ctypes.c_uint64),
            ("OtherOperationCount", ctypes.c_uint64),
            ("ReadTransferCount", ctypes.c_uint64),
            ("WriteTransferCount", ctypes.c_uint64),
            ("OtherTransferCount", ctypes.c_uint64),
        ]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
    ]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.TerminateJobObject.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return None

    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if memory_limit_mb > 0:
        flags |= JOB_OBJECT_LIMIT_PROCESS_MEMORY
        info.ProcessMemoryLimit = int(memory_limit_mb) * 1024 * 1024
    info.BasicLimitInformation.LimitFlags = flags

    ok_set = kernel32.SetInformationJobObject(
        job,
        JobObjectExtendedLimitInformation,
        ctypes.byref(info),
        ctypes.sizeof(info),
    )
    if not ok_set and memory_limit_mb > 0:
        # Retry with KILL_ON_JOB_CLOSE only if host policy restricts ProcessMemoryLimit
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        info.ProcessMemoryLimit = 0
        ok_set = kernel32.SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )

    proc_h = kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, pid)
    if not proc_h:
        kernel32.CloseHandle(job)
        return None
    try:
        if not ok_set or not kernel32.AssignProcessToJobObject(job, proc_h):
            kernel32.CloseHandle(job)
            return None
    finally:
        kernel32.CloseHandle(proc_h)

    return (kernel32, job)


def _kill_windows_tree(pid: int, job_handle_pair: Any) -> None:
    if job_handle_pair is not None:
        kernel32, job = job_handle_pair
        try:
            kernel32.TerminateJobObject(job, 1)
        except Exception:
            pass
    try:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            timeout=5,
        )
    except Exception:
        pass


def run_bounded_subprocess(
    cmd: list[str],
    *,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
    input_text: str | None = None,
    timeout_s: float = 60.0,
    memory_limit_mb: int = 1024,
) -> tuple[int, str, str, bool]:
    """
    Executes a subprocess with hard wall-clock timeout, memory cap, and process-tree cleanup.
    Returns (returncode, stdout, stderr, timed_out).
    """
    popen_kwargs: dict[str, Any] = {
        "cwd": str(cwd) if cwd is not None else None,
        "env": env,
        "stdin": subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }

    if os.name == "nt":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    else:
        popen_kwargs["start_new_session"] = True
        if memory_limit_mb > 0:
            import resource

            limit_bytes = int(memory_limit_mb) * 1024 * 1024

            def _set_limits() -> None:
                try:
                    resource.setrlimit(resource.RLIMIT_AS, (limit_bytes, limit_bytes))
                except Exception:
                    pass

            popen_kwargs["preexec_fn"] = _set_limits

    proc = subprocess.Popen(cmd, **popen_kwargs)
    job_pair = None
    if os.name == "nt":
        try:
            job_pair = _attach_windows_job(proc.pid, memory_limit_mb)
        except Exception:
            job_pair = None

    timed_out = False
    stdout = ""
    stderr = ""
    try:
        stdout, stderr = proc.communicate(input=input_text, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        if os.name == "nt":
            _kill_windows_tree(proc.pid, job_pair)
        else:
            import signal
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except Exception:
                pass
        try:
            proc.kill()
        except Exception:
            pass
        try:
            rem_out, rem_err = proc.communicate(timeout=3)
            stdout = rem_out or ""
            stderr = rem_err or ""
        except Exception:
            pass
    finally:
        if job_pair is not None:
            kernel32, job = job_pair
            try:
                kernel32.CloseHandle(job)
            except Exception:
                pass

    rc = -1 if timed_out else (proc.returncode if proc.returncode is not None else -1)
    return rc, stdout or "", stderr or "", timed_out
