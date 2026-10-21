"""Own only this launcher's service processes, including their descendants."""

from __future__ import annotations

import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import socket
import subprocess


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("user_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
        ("flags", w.DWORD), ("min_working_set", ctypes.c_size_t),
        ("max_working_set", ctypes.c_size_t), ("active_processes", w.DWORD),
        ("affinity", ctypes.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD),
    ]


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in
                ("read_ops", "write_ops", "other_ops", "read_bytes", "write_bytes", "other_bytes")]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("basic", _BasicLimits), ("io", _IoCounters),
                ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t)]


class _StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
        ("x", w.DWORD), ("y", w.DWORD), ("width", w.DWORD), ("height", w.DWORD),
        ("chars_x", w.DWORD), ("chars_y", w.DWORD), ("fill", w.DWORD), ("flags", w.DWORD),
        ("show", w.WORD), ("reserved_size", w.WORD), ("reserved_bytes", ctypes.c_void_p),
        ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE),
    ]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE),
                ("pid", w.DWORD), ("thread_id", w.DWORD)]


class _TcpRow(ctypes.Structure):
    _fields_ = [(name, w.DWORD) for name in
                ("state", "local_address", "local_port", "remote_address", "remote_port", "pid")]


class WindowsJob:
    """Suspended creation prevents children escaping before assignment to the job.

    The non-inheritable job handle belongs to the controller. Windows closes it
    when the controller exits or its console is closed, terminating service trees.
    """

    def __init__(self):
        if os.name != "nt":
            raise RuntimeError("此启动入口适用于 Windows。")
        self._kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        declarations = {
            "CreateJobObjectW": ([ctypes.c_void_p, w.LPCWSTR], w.HANDLE),
            "SetInformationJobObject": ([w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD], w.BOOL),
            "AssignProcessToJobObject": ([w.HANDLE, w.HANDLE], w.BOOL),
            "CreateProcessW": ([w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
                                w.BOOL, w.DWORD, ctypes.c_void_p, w.LPCWSTR,
                                ctypes.POINTER(_StartupInfo), ctypes.POINTER(_ProcessInfo)], w.BOOL),
            "ResumeThread": ([w.HANDLE], w.DWORD),
            "TerminateProcess": ([w.HANDLE, w.UINT], w.BOOL),
            "GetExitCodeProcess": ([w.HANDLE, ctypes.POINTER(w.DWORD)], w.BOOL),
            "CloseHandle": ([w.HANDLE], w.BOOL),
            "OpenProcess": ([w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
            "IsProcessInJob": ([w.HANDLE, w.HANDLE, ctypes.POINTER(w.BOOL)], w.BOOL),
        }
        for name, (args, result) in declarations.items():
            fn = getattr(self._kernel, name)
            fn.argtypes, fn.restype = args, result
        self.handle = self._kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self.processes: dict[str, int] = {}
        limits = _ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self._kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            raise error

    def start(self, name: str, command: list[str], cwd: Path, env: dict[str, str], log: Path) -> None:
        import msvcrt

        info = _ProcessInfo()
        startup = _StartupInfo()
        startup.cb = ctypes.sizeof(startup)
        startup.flags = 0x100  # STARTF_USESTDHANDLES
        environment = ctypes.create_unicode_buffer(
            "\0".join(f"{key}={value}" for key, value in sorted(env.items(), key=lambda item: item[0].casefold())) + "\0\0"
        )
        command_line = ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
        with log.open("wb", buffering=0) as output, open(os.devnull, "rb") as null_input:
            startup.stdout = startup.stderr = msvcrt.get_osfhandle(output.fileno())
            startup.stdin = msvcrt.get_osfhandle(null_input.fileno())
            os.set_handle_inheritable(startup.stdout, True)
            os.set_handle_inheritable(startup.stdin, True)
            created = self._kernel.CreateProcessW(
                command[0], command_line, None, None, True,
                0x08000000 | 0x00000004 | 0x00000400,  # hidden, suspended, Unicode environment
                environment, str(cwd), ctypes.byref(startup), ctypes.byref(info),
            )
        if not created:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not self._kernel.AssignProcessToJobObject(self.handle, info.process):
                raise ctypes.WinError(ctypes.get_last_error())
            if self._kernel.ResumeThread(info.thread) == 0xFFFFFFFF:
                raise ctypes.WinError(ctypes.get_last_error())
            self.processes[name] = info.process
        except BaseException:
            self._kernel.TerminateProcess(info.process, 1)
            self._kernel.CloseHandle(info.process)
            raise
        finally:
            self._kernel.CloseHandle(info.thread)

    def exited(self) -> tuple[str, int] | None:
        for name, process in self.processes.items():
            code = w.DWORD()
            if not self._kernel.GetExitCodeProcess(process, ctypes.byref(code)):
                raise ctypes.WinError(ctypes.get_last_error())
            if code.value != 259:  # STILL_ACTIVE
                return name, code.value
        return None

    def owns_listener(self, port: int) -> bool:
        api = ctypes.WinDLL("iphlpapi", use_last_error=True).GetExtendedTcpTable
        api.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.DWORD), w.BOOL, w.ULONG, ctypes.c_int, w.ULONG]
        api.restype = w.DWORD
        size = w.DWORD()
        status = api(None, ctypes.byref(size), False, 2, 3, 0)  # IPv4 owner-PID listeners
        if status not in (0, 122):
            raise ctypes.WinError(status)
        # The system-wide table can grow between calls.
        for _ in range(5):
            buffer = ctypes.create_string_buffer(size.value)
            status = api(buffer, ctypes.byref(size), False, 2, 3, 0)
            if status == 122:
                continue
            if status:
                raise ctypes.WinError(status)
            count = w.DWORD.from_buffer(buffer).value
            for index in range(count):
                row = _TcpRow.from_buffer(buffer, ctypes.sizeof(w.DWORD) + index * ctypes.sizeof(_TcpRow))
                if socket.ntohs(row.local_port & 0xFFFF) != port or row.local_address not in (0, 0x0100007F):
                    continue
                process = self._kernel.OpenProcess(0x1000, False, row.pid)
                if not process:
                    continue
                try:
                    belongs = w.BOOL()
                    if self._kernel.IsProcessInJob(process, self.handle, ctypes.byref(belongs)) and belongs.value:
                        return True
                finally:
                    self._kernel.CloseHandle(process)
            return False
        raise RuntimeError("无法稳定读取端口归属，请重新启动。")

    def close(self) -> None:
        if self.handle:
            self._kernel.CloseHandle(self.handle)
            self.handle = None
        for process in self.processes.values():
            self._kernel.CloseHandle(process)
        self.processes.clear()

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        self.close()
