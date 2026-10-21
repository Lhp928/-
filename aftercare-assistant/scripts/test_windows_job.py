"""Real Windows process regressions for the launcher's private Job Object.

Run from the delivery directory with::

    backend/.venv/Scripts/python.exe -m unittest discover -s scripts -p test_windows_job.py -v

Only standard-library fixtures, fresh temporary directories and dynamic loopback
ports are used. No application configuration or AI provider is loaded.
"""

from __future__ import annotations

from contextlib import ExitStack
import ctypes
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from windows_job import WindowsJob


_SCRIPTS = Path(__file__).resolve().parent
_WAIT_OBJECT_0 = 0
_WAIT_TIMEOUT = 258
_PROCESS_ACCESS = 0x100000 | 0x1000 | 0x0001  # synchronize, query, terminate

_WORKER = r'''
import json, os, socket, subprocess, sys, time
from pathlib import Path
mode, marker = sys.argv[1], Path(sys.argv[2])
if mode == "marker":
    payload = {"pid": os.getpid(), "cwd": os.getcwd(),
               "value": os.environ["SYNTHETIC_JOB_TEXT"], "argument": sys.argv[3]}
    marker.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
elif mode == "listener":
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)
    marker.write_text(json.dumps({"pid": os.getpid(), "port": listener.getsockname()[1]}), encoding="utf-8")
    while True:
        connection, _ = listener.accept()
        with connection:
            connection.sendall(b"synthetic-job-listener")
elif mode == "parent":
    subprocess.Popen([sys.executable, __file__, "listener", sys.argv[3]],
                     creationflags=subprocess.CREATE_NO_WINDOW)
    marker.write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
else:
    raise RuntimeError("Unknown synthetic worker mode")
while True:
    time.sleep(1)
'''

_CONTROLLER = r'''
import ctypes, json, os, sys, time
from ctypes import wintypes as w
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from windows_job import WindowsJob
root, worker = Path(sys.argv[2]), Path(sys.argv[3])
job = WindowsJob()
job.start("parent", [sys.executable, str(worker), "parent", str(root / "parent.json"), str(root / "leaf.json")],
          root, dict(os.environ), root / "controller-child.log")
kernel = job._kernel
kernel.GetProcessTimes.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
kernel.GetProcessTimes.restype = w.BOOL
deadline = time.monotonic() + 10
while time.monotonic() < deadline:
    try:
        records = [json.loads((root / name).read_text(encoding="utf-8")) for name in ("parent.json", "leaf.json")]
        break
    except (OSError, ValueError):
        time.sleep(0.02)
else:
    raise RuntimeError("Synthetic controller workers did not become ready")
for record in records:
    process = kernel.OpenProcess(0x1000, False, record["pid"])
    if not process:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        belongs = w.BOOL()
        if not kernel.IsProcessInJob(process, job.handle, ctypes.byref(belongs)) or not belongs.value:
            raise RuntimeError("Synthetic worker is not a member of this controller job")
        created, exited, system, user = (w.FILETIME() for _ in range(4))
        if not kernel.GetProcessTimes(process, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(system), ctypes.byref(user)):
            raise ctypes.WinError(ctypes.get_last_error())
        record["creation_time"] = created.dwLowDateTime | (created.dwHighDateTime << 32)
    finally:
        kernel.CloseHandle(process)
controller = {"pid": os.getpid()}
process = kernel.OpenProcess(0x1000, False, controller["pid"])
if not process:
    raise ctypes.WinError(ctypes.get_last_error())
try:
    created, exited, system, user = (w.FILETIME() for _ in range(4))
    if not kernel.GetProcessTimes(process, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(system), ctypes.byref(user)):
        raise ctypes.WinError(ctypes.get_last_error())
    controller["creation_time"] = created.dwLowDateTime | (created.dwHighDateTime << 32)
finally:
    kernel.CloseHandle(process)
(root / "controller-ready.json").write_text(json.dumps({"controller": controller, "workers": records}), encoding="utf-8")
# No context manager/finally: the test terminates this controller via its retained
# process handle, so only kernel closure of the non-inherited Job handle cleans up.
while True:
    time.sleep(1)
'''


@unittest.skipUnless(os.name == "nt", "Windows Job Objects require Windows")
class WindowsJobProcessTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="aftercare-windows-job-")
        self.root = Path(self.temporary.name) / "中文 路径"
        self.root.mkdir()
        self.worker = self.root / "synthetic worker.py"
        self.worker.write_text(_WORKER, encoding="utf-8")
        self.env = {
            "SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"),
            "WINDIR": os.environ.get("WINDIR", r"C:\Windows"),
            "TEMP": str(self.root), "TMP": str(self.root),
            "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
            "SYNTHETIC_JOB_TEXT": "合成测试 & spaces",
        }
        self.jobs = []
        self.handles = []
        self.independent = []
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        signatures = {
            "OpenProcess": ([w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
            "CloseHandle": ([w.HANDLE], w.BOOL),
            "WaitForSingleObject": ([w.HANDLE, w.DWORD], w.DWORD),
            "TerminateProcess": ([w.HANDLE, w.UINT], w.BOOL),
            "GetCurrentProcess": ([], w.HANDLE),
            "GetProcessId": ([w.HANDLE], w.DWORD),
            "DuplicateHandle": ([w.HANDLE, w.HANDLE, w.HANDLE,
                                 ctypes.POINTER(w.HANDLE), w.DWORD, w.BOOL, w.DWORD], w.BOOL),
            "GetProcessTimes": ([w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4, w.BOOL),
        }
        for name, (args, result) in signatures.items():
            function = getattr(self.kernel, name)
            function.argtypes, function.restype = args, result
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        # Popen.kill uses its retained process handle. Never look up an old PID
        # for termination; every other retained handle was ownership-validated.
        try:
            for process in self.independent:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=10)
            for job in self.jobs:
                job.close()
            for handle in self.handles:
                try:
                    if self.kernel.WaitForSingleObject(handle, 5000) == _WAIT_TIMEOUT:
                        if not self.kernel.TerminateProcess(handle, 1):
                            raise ctypes.WinError(ctypes.get_last_error())
                        if self.kernel.WaitForSingleObject(handle, 5000) != _WAIT_OBJECT_0:
                            raise RuntimeError("An owned synthetic child could not be stopped")
                finally:
                    self.kernel.CloseHandle(handle)
        finally:
            self.temporary.cleanup()

    def _new_job(self):
        job = WindowsJob()
        self.jobs.append(job)
        return job

    def _retain_root(self, job, name):
        current = self.kernel.GetCurrentProcess()
        duplicate = w.HANDLE()
        if not self.kernel.DuplicateHandle(current, job.processes[name], current,
                                           ctypes.byref(duplicate), 0, False, 2):
            raise ctypes.WinError(ctypes.get_last_error())
        self.handles.append(duplicate.value)
        return duplicate.value

    def _creation_time(self, handle):
        created, exited, system, user = (w.FILETIME() for _ in range(4))
        if not self.kernel.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited),
                                           ctypes.byref(system), ctypes.byref(user)):
            raise ctypes.WinError(ctypes.get_last_error())
        return created.dwLowDateTime | (created.dwHighDateTime << 32)

    def _retain_child(self, pid, *, job=None, creation_time=None):
        handle = self.kernel.OpenProcess(_PROCESS_ACCESS, False, pid)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if job is not None:
                belongs = w.BOOL()
                if not job._kernel.IsProcessInJob(handle, job.handle, ctypes.byref(belongs)):
                    raise ctypes.WinError(ctypes.get_last_error())
                self.assertTrue(belongs.value, "Only the current job's synthetic descendants may be retained")
            elif creation_time is not None:
                self.assertEqual(self._creation_time(handle), creation_time,
                                 "A PID has changed identity; never terminate that process")
            else:
                raise AssertionError("Process ownership must be established before retaining a cleanup handle")
        except BaseException:
            self.kernel.CloseHandle(handle)
            raise
        self.handles.append(handle)
        return handle

    def _read_json(self, name, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                return json.loads((self.root / name).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                time.sleep(0.02)
        self.fail(f"Synthetic worker did not write {name}")

    def _start(self, job, name, mode, marker, *arguments):
        job.start(name, [sys.executable, str(self.worker), mode, str(self.root / marker), *arguments],
                  self.root, self.env, self.root / (name + ".log"))
        return self._retain_root(job, name)

    def _assert_stopped(self, *handles):
        for handle in handles:
            self.assertEqual(self.kernel.WaitForSingleObject(handle, 5000), _WAIT_OBJECT_0,
                             "Closing the owning Job must stop the actual process")

    def _assert_listener_owned(self, job, port):
        # A short retry accommodates the system TCP table becoming observable.
        # Access errors propagate; there is no ownership or kill fallback.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if job.owns_listener(port):
                return
            time.sleep(0.02)
        self.fail("GetExtendedTcpTable did not identify the owned listener")

    def test_suspended_assignment_precedes_execution_and_unicode_paths_work(self):
        job = self._new_job()
        events, created_handle = [], []
        original_create = job._kernel.CreateProcessW
        original_assign = job._kernel.AssignProcessToJobObject
        original_resume = job._kernel.ResumeThread

        def create(*args):
            self.assertTrue(args[5] & 0x00000004, "CREATE_SUSPENDED is required")
            result = original_create(*args)
            if result:
                # The real output parameter is populated by CreateProcessW.
                info = args[9]._obj
                created_handle.append(info.process)
                events.append("created suspended")
            return result

        def assign(*args):
            self.assertFalse((self.root / "started.json").exists())
            result = original_assign(*args)
            if result:
                events.append("assigned")
            return result

        def resume(*args):
            belongs = w.BOOL()
            self.assertTrue(job._kernel.IsProcessInJob(created_handle[0], job.handle, ctypes.byref(belongs)))
            self.assertTrue(belongs.value)
            events.append("resumed while owned")
            return original_resume(*args)

        # These wrappers delegate to the actual OS APIs; no process is faked.
        with ExitStack() as stack:
            for name, wrapper in (("CreateProcessW", create), ("AssignProcessToJobObject", assign),
                                  ("ResumeThread", resume)):
                stack.enter_context(patch.object(job._kernel, name, side_effect=wrapper))
            self._start(job, "marker", "marker", "started.json", "参数 空格 & quote\"")
        record = self._read_json("started.json")
        self.assertEqual(events, ["created suspended", "assigned", "resumed while owned"])
        self.assertEqual(Path(record["cwd"]), self.root)
        self.assertEqual(record["value"], self.env["SYNTHETIC_JOB_TEXT"])
        self.assertEqual(record["argument"], "参数 空格 & quote\"")

    def test_owned_listener_is_identified(self):
        job = self._new_job()
        launcher = self._start(job, "listener", "listener", "listener.json")
        record = self._read_json("listener.json")
        worker = self._retain_child(record["pid"], job=job)
        self.assertEqual(record["pid"], self.kernel.GetProcessId(worker))
        self._assert_listener_owned(job, record["port"])
        self.assertIsNone(job.exited())
        job.close()
        self._assert_stopped(launcher, worker)

    def test_external_listener_is_not_owned_or_terminated(self):
        # A separate job owns the pre-existing fixture, so fixture cleanup is
        # safe even when the venv python.exe redirects to another Python PID.
        external_job = self._new_job()
        self._start(external_job, "external", "listener", "external.json")
        record = self._read_json("external.json")
        external_worker = self._retain_child(record["pid"], job=external_job)
        job = self._new_job()
        self.assertFalse(job.owns_listener(record["port"]))
        owned = self._start(job, "marker", "marker", "owned.json", "synthetic")
        self._read_json("owned.json")
        self.assertFalse(job.owns_listener(record["port"]))
        job.close()
        self._assert_stopped(owned)
        self.assertEqual(self.kernel.WaitForSingleObject(external_worker, 0), _WAIT_TIMEOUT,
                         "An unrelated listener must survive job closure")
        with socket.create_connection(("127.0.0.1", record["port"]), timeout=2) as connection:
            self.assertEqual(connection.recv(64), b"synthetic-job-listener")

    def test_job_close_terminates_actual_descendant(self):
        job = self._new_job()
        parent = self._start(job, "parent", "parent", "parent.json", str(self.root / "leaf.json"))
        parent_record = self._read_json("parent.json")
        leaf_record = self._read_json("leaf.json")
        actual_parent = self._retain_child(parent_record["pid"], job=job)
        leaf = self._retain_child(leaf_record["pid"], job=job)
        self._assert_listener_owned(job, leaf_record["port"])
        job.close()
        self._assert_stopped(parent, actual_parent, leaf)

    def test_failed_process_exit_code_is_reported(self):
        job = self._new_job()
        job.start("failure", [sys.executable, "-c", "raise SystemExit(17)"], self.root, self.env,
                  self.root / "failure.log")
        handle = self._retain_root(job, "failure")
        self._assert_stopped(handle)
        self.assertEqual(job.exited(), ("failure", 17))

    def test_forced_controller_exit_closes_job_and_kills_descendants(self):
        controller = self.root / "synthetic controller.py"
        controller.write_text(_CONTROLLER, encoding="utf-8")
        process = subprocess.Popen([sys.executable, str(controller), str(_SCRIPTS), str(self.root), str(self.worker)],
                                   cwd=self.root, env=self.env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        self.independent.append(process)
        ready = self._read_json("controller-ready.json", timeout=15)
        records = ready["workers"]
        self.assertEqual(len(records), 2)
        handles = [self._retain_child(record["pid"], creation_time=record["creation_time"]) for record in records]
        controller = self._retain_child(ready["controller"]["pid"], creation_time=ready["controller"]["creation_time"])
        self.assertIsNone(process.poll())
        # Terminate the actual controller, not merely a venv redirector parent.
        # Its held handle has been matched against its recorded creation time.
        self.assertTrue(self.kernel.TerminateProcess(controller, 1))
        self._assert_stopped(controller)
        process.wait(timeout=10)
        self._assert_stopped(*handles)


if __name__ == "__main__":
    unittest.main()
