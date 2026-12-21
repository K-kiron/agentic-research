"""Bounded trusted local subprocesses; this is not a filesystem/network sandbox.

POSIX process groups and Windows Job Objects terminate ordinary descendants.
Processes deliberately escaping POSIX groups are outside this cleanup contract.
Windows containment fails closed before the suspended child starts executing.
Remote work and external effects cannot be undone by process termination.
"""

import errno
import math
import os
from pathlib import Path
import signal
import subprocess
import threading
import time


class ProcessCleanupError(RuntimeError):
    """Dispatch must stop because owned child cleanup is uncertain."""


class _WindowsJob:
    def __init__(self):
        import ctypes
        from ctypes import wintypes as w

        self.c = ctypes
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)

        class Basic(ctypes.Structure):
            _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", w.DWORD),
                        ("min_working", ctypes.c_size_t), ("max_working", ctypes.c_size_t), ("active", w.DWORD),
                        ("affinity", ctypes.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD)]

        class IO(ctypes.Structure):
            _fields_ = [(str(i), ctypes.c_uint64) for i in range(6)]

        class Limits(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", IO), ("process_mem", ctypes.c_size_t),
                        ("job_mem", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]

        class Thread(ctypes.Structure):
            _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("tid", w.DWORD), ("pid", w.DWORD),
                        ("priority", w.LONG), ("base", w.LONG), ("flags", w.DWORD)]

        class Accounting(ctypes.Structure):
            _fields_ = [(str(i), ctypes.c_int64) for i in range(4)] + [
                ("faults", w.DWORD), ("total", w.DWORD), ("active", w.DWORD), ("terminated", w.DWORD)]

        self.Thread = Thread
        self.Accounting = Accounting
        signatures = {
            "CreateJobObjectW": ([ctypes.c_void_p, w.LPCWSTR], w.HANDLE),
            "SetInformationJobObject": ([w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD], w.BOOL),
            "AssignProcessToJobObject": ([w.HANDLE, w.HANDLE], w.BOOL),
            "TerminateJobObject": ([w.HANDLE, w.UINT], w.BOOL),
            "QueryInformationJobObject": ([w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p], w.BOOL),
            "CreateToolhelp32Snapshot": ([w.DWORD, w.DWORD], w.HANDLE),
            "Thread32First": ([w.HANDLE, ctypes.POINTER(Thread)], w.BOOL),
            "Thread32Next": ([w.HANDLE, ctypes.POINTER(Thread)], w.BOOL),
            "OpenThread": ([w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
            "ResumeThread": ([w.HANDLE], w.DWORD), "CloseHandle": ([w.HANDLE], w.BOOL),
        }
        for name, (arguments, result) in signatures.items():
            getattr(self.api, name).argtypes = arguments
            getattr(self.api, name).restype = result
        self.handle = self.api.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = Limits()
        limits.basic.flags = 0x2000
        if not self.api.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            self.close()
            raise ctypes.WinError(ctypes.get_last_error())

    def start(self, process):
        c, api = self.c, self.api
        if not api.AssignProcessToJobObject(self.handle, int(process._handle)):
            raise c.WinError(c.get_last_error())
        snapshot = api.CreateToolhelp32Snapshot(4, 0)
        if snapshot == c.c_void_p(-1).value:
            raise c.WinError(c.get_last_error())
        try:
            entry = self.Thread()
            entry.size = c.sizeof(entry)
            found = api.Thread32First(snapshot, c.byref(entry))
            while found:
                if entry.pid == process.pid:
                    thread = api.OpenThread(2, False, entry.tid)
                    if not thread:
                        raise c.WinError(c.get_last_error())
                    try:
                        if api.ResumeThread(thread) == 0xFFFFFFFF:
                            raise c.WinError(c.get_last_error())
                        return
                    finally:
                        api.CloseHandle(thread)
                found = api.Thread32Next(snapshot, c.byref(entry))
            raise RuntimeError("Suspended child thread was not found")
        finally:
            api.CloseHandle(snapshot)

    def close(self):
        if self.handle:
            try:
                if not self.api.TerminateJobObject(self.handle, 1):
                    raise self.c.WinError(self.c.get_last_error())
                deadline = time.monotonic() + 5
                while True:
                    info = self.Accounting()
                    if not self.api.QueryInformationJobObject(self.handle, 1, self.c.byref(info), self.c.sizeof(info), None):
                        raise self.c.WinError(self.c.get_last_error())
                    if not info.active:
                        break
                    if time.monotonic() >= deadline:
                        raise RuntimeError("Windows child cleanup could not be confirmed")
                    time.sleep(.01)
            finally:
                self.api.CloseHandle(self.handle)
                self.handle = None


def run_process(argv: list[str], cwd: Path, timeout: float, stdin: str | None = None, *, env=None):
    """Return bounded text output; throw TimeoutError or an execution/capture error.

    Each output stream is capped at 1 MiB. Exceeding the cap fails the invocation.
    Successful parent exit also terminates remaining owned descendants.
    """
    if not argv or any(not isinstance(item, str) or not item or "\x00" in item for item in argv):
        raise ValueError("argv must be nonempty strings")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be positive and finite")
    limit = 1_048_576
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    overflow = threading.Event()
    errors = []
    process = job = None
    threads = []
    started = time.monotonic()
    timed_out = False
    try:
        options = {"cwd": str(cwd), "env": env, "shell": False, "stdin": subprocess.PIPE,
                   "stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        if os.name == "nt":
            job = _WindowsJob()
            options["creationflags"] = subprocess.CREATE_NO_WINDOW | 4
        else:
            options["start_new_session"] = True
        process = subprocess.Popen(argv, **options)
        if job:
            job.start(process)

        def read(name):
            try:
                with getattr(process, name) as pipe:
                    while chunk := pipe.read(65536):
                        remaining = limit - len(buffers[name])
                        buffers[name].extend(chunk[:remaining])
                        if len(chunk) > remaining:
                            overflow.set()
            except Exception as exc:
                errors.append(exc)

        def write():
            try:
                with process.stdin as pipe:
                    pipe.write((stdin or "").encode("utf-8"))
            except BrokenPipeError:
                pass
            except OSError as exc:
                # Windows can report a closed child pipe as EINVAL on write or close.
                if os.name != "nt" or exc.errno != errno.EINVAL:
                    errors.append(exc)
            except Exception as exc:
                errors.append(exc)

        for name in buffers:
            thread = threading.Thread(target=read, args=(name,), daemon=True)
            thread.start()
            threads.append(thread)
        writer = threading.Thread(target=write, daemon=True)
        writer.start()
        threads.append(writer)
        while process.poll() is None:
            if overflow.is_set():
                break
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 0:
                timed_out = True
                break
            try:
                process.wait(timeout=min(remaining, .05))
            except subprocess.TimeoutExpired:
                pass
    finally:
        cleanup_error = None
        try:
            if job:
                job.close()
            elif process is not None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        except Exception as exc:
            cleanup_error = exc
        if process is not None:
            try:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=5)
            except Exception as exc:
                cleanup_error = exc
        for thread in threads:
            thread.join(timeout=5)
        if any(thread.is_alive() for thread in threads):
            cleanup_error = RuntimeError("Child stream cleanup could not be confirmed")
        if cleanup_error is not None:
            raise ProcessCleanupError("Child cleanup could not be confirmed") from cleanup_error
    output = {name: bytes(value).decode("utf-8", "replace") for name, value in buffers.items()}
    if timed_out or overflow.is_set():
        failure = (TimeoutError("Local process exceeded its timeout") if timed_out else
                   RuntimeError("Local process output exceeded the 1 MiB stream limit"))
        failure.stdout, failure.stderr = output["stdout"], output["stderr"]
        raise failure
    if errors:
        raise RuntimeError("Local process stream capture failed") from errors[0]
    return {"returncode": process.returncode, **output}
