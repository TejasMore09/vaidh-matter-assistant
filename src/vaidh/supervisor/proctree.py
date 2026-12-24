"""Starts a process so that it can later be ended together with everything it started.

The process we start is not always the one that does the work. In a Windows virtual environment
`python.exe` is a small launcher and the interpreter is its child, so ending the launcher and waiting for
it says nothing about the worker. A job object (Windows) or a process group (elsewhere) holds the whole
tree, and `kill` returns only when no process of it is left.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import time
from typing import Any

import psutil


class StillAlive(Exception):
    """A process did not end in time. Nothing may take its place."""


class Tree:
    def __init__(self, args: list[str], **options: Any) -> None:
        self._job: _Job | None = None
        if sys.platform == "win32":
            self._job = _Job()
            suspended = 0x4  # it must be in the job before it can start a child
            self.process = subprocess.Popen(args, creationflags=suspended, **options)
            try:
                self._job.add(self.process)
                psutil.Process(self.process.pid).resume()
            except BaseException:
                self.process.kill()
                raise
        else:
            self.process = subprocess.Popen(args, start_new_session=True, **options)

    def members(self) -> list[psutil.Process]:
        """The started process and everything below it that still runs."""
        try:
            top = psutil.Process(self.process.pid)
            return [top, *top.children(recursive=True)]
        except psutil.NoSuchProcess:
            return []

    def kill(self, timeout: float = 10.0) -> None:
        """End every process of the tree and wait until each one is really gone."""
        members = self.members()  # psutil knows them by PID and start time, so a reused PID is not confused
        self._end_all()
        end = time.monotonic() + timeout
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.process.wait(timeout=timeout)
        # On Windows a process can be listed for a moment after its exit was signalled. psutil waits for
        # the exit and then for the PID to disappear.
        _, alive = psutil.wait_procs(members, timeout=max(0.0, end - time.monotonic()))
        while not alive and self._left() and time.monotonic() < end:
            time.sleep(0.005)  # a child that started after the list was made; the job or group ends it too
        if alive or self._left():
            raise StillAlive(f"processes still running: {[p.pid for p in alive] or 'unknown'}")
        if self._job:
            self._job.close()

    def _end_all(self) -> None:
        if self._job:
            self._job.terminate()
        else:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(self.process.pid, signal.SIGKILL)  # type: ignore[attr-defined]

    def _left(self) -> bool:
        if self._job:
            return self._job.active() > 0
        try:
            os.killpg(self.process.pid, 0)  # type: ignore[attr-defined]
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        # An ended process that its new parent has not collected yet still counts as a group member.
        return any(_in_group(p, self.process.pid) for p in psutil.process_iter())


def _in_group(process: psutil.Process, group: int) -> bool:
    try:
        same = os.getpgid(process.pid) == group  # type: ignore[attr-defined]
        return same and process.status() != psutil.STATUS_ZOMBIE
    except (ProcessLookupError, PermissionError, psutil.Error):
        return False


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
    ]  # fmt: skip
    _kernel.QueryInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID,
    ]  # fmt: skip

    class _BasicLimits(ctypes.Structure):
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

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("Basic", _BasicLimits),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    class _Accounting(ctypes.Structure):
        _fields_ = [
            ("Times", ctypes.c_int64 * 4),
            ("TotalPageFaultCount", wintypes.DWORD),
            ("TotalProcesses", wintypes.DWORD),
            ("ActiveProcesses", wintypes.DWORD),
            ("TotalTerminatedProcesses", wintypes.DWORD),
        ]

    class _Job:
        """A Windows job. Its processes also end when this process ends, whatever the reason."""

        def __init__(self) -> None:
            self._handle = _kernel.CreateJobObjectW(None, None)
            limits = _ExtendedLimits()
            limits.Basic.LimitFlags = 0x2000  # end everything when the last handle to the job closes
            size = ctypes.sizeof(limits)
            _check(self._handle)
            _check(_kernel.SetInformationJobObject(self._handle, 9, ctypes.byref(limits), size))

        def add(self, process: subprocess.Popen[Any]) -> None:
            _check(_kernel.AssignProcessToJobObject(self._handle, int(process._handle)))  # type: ignore[attr-defined]

        def terminate(self) -> None:
            if self._handle:
                _kernel.TerminateJobObject(self._handle, 1)

        def active(self) -> int:
            if not self._handle:
                return 0
            found = _Accounting()
            size = ctypes.sizeof(found)
            _check(_kernel.QueryInformationJobObject(self._handle, 1, ctypes.byref(found), size, None))
            return int(found.ActiveProcesses)

        def close(self) -> None:
            if self._handle:
                _kernel.CloseHandle(self._handle)
                self._handle = None

    def _check(result: Any) -> None:
        if not result:
            raise ctypes.WinError(ctypes.get_last_error())

else:

    class _Job:  # never made on these systems; here so that both have the same names
        def add(self, process: Any) -> None: ...
        def terminate(self) -> None: ...
        def active(self) -> int:
            return 0

        def close(self) -> None: ...
