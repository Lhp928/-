"""Exercise the real BAT/Windows PowerShell entry with synthetic dependencies.

No environment installer or service is run: only the delivered BAT and PS entry
are copied. Their environment helper and Python target are isolated temp fixtures.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


_PROJECT = Path(__file__).resolve().parents[1]
_SYNTHETIC_EXAMPLE = b"# synthetic bootstrap test only\r\nSYNTHETIC_CONFIGURATION=example\r\n"
_SYNTHETIC_CUSTOM = b"# existing synthetic user settings\r\nSYNTHETIC_CONFIGURATION=preserve\r\n"
_FAILURE = "SYNTHETIC_ENVIRONMENT_FAILURE_20261015"

_DUMMY_START = '''
import json, os, sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]
(root / "argv.json").write_text(json.dumps({"argv": sys.argv, "cwd": os.getcwd()}, ensure_ascii=False), encoding="utf-8")
with (root / "calls.txt").open("a", encoding="utf-8") as stream:
    stream.write("started\\n")
'''


@unittest.skipUnless(os.name == "nt", "The delivered entry requires Windows CMD and PowerShell")
class BootstrapEntryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="aftercare-bootstrap-entry-")
        self.addCleanup(self.temporary.cleanup)
        self.temporary_root = Path(self.temporary.name)
        self.project = self.temporary_root / "中文 项目 & 入口"
        self.scripts = self.project / "scripts"
        self.backend = self.project / "backend"
        self.unrelated = self.temporary_root / "其它 工作目录"
        for directory in (self.scripts, self.backend, self.unrelated):
            directory.mkdir(parents=True)
        shutil.copyfile(_PROJECT / "一键启动.bat", self.project / "一键启动.bat")
        shutil.copyfile(_PROJECT / "scripts/start-local.ps1", self.scripts / "start-local.ps1")
        (self.scripts / "start_local.py").write_text(_DUMMY_START, encoding="utf-8")
        (self.backend / ".env.example").write_bytes(_SYNTHETIC_EXAMPLE)
        windows = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        self.cmd = windows / "System32/cmd.exe"
        self.powershell_directory = windows / "System32/WindowsPowerShell/v1.0"
        self.assertTrue(self.cmd.is_file())
        self.assertTrue((self.powershell_directory / "powershell.exe").is_file())
        self.env = {
            "SystemRoot": str(windows), "WINDIR": str(windows),
            "COMSPEC": str(self.cmd),
            # BAT resolves powershell.exe to Windows PowerShell, not pwsh or a
            # user command. No user/provider environment variables are copied.
            "PATH": os.pathsep.join((str(self.powershell_directory), str(windows / "System32"), str(windows))),
            "TEMP": str(self.temporary_root), "TMP": str(self.temporary_root),
            "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHON_DOTENV_DISABLED": "1",
        }

    def _environment_stub(self, *, fail=False):
        if fail:
            source = "param([string]$ProjectRoot)\n$ErrorActionPreference = 'Stop'\nthrow '" + _FAILURE + "'\n"
        else:
            python_literal = "'" + sys.executable.replace("'", "''") + "'"
            source = """param([string]$ProjectRoot)
$ErrorActionPreference = 'Stop'
$record = [pscustomobject]@{
    projectRoot = $ProjectRoot
    major = $PSVersionTable.PSVersion.Major
    minor = $PSVersionTable.PSVersion.Minor
}
[IO.File]::WriteAllText((Join-Path $ProjectRoot 'environment.json'), ($record | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding($false)))
[pscustomobject]@{ PythonExe = PYTHON_LITERAL; NodeExe = PYTHON_LITERAL }
""".replace("PYTHON_LITERAL", python_literal)
        # Windows PowerShell 5.1 must see UTF-8 BOM for the fixture too.
        (self.scripts / "ensure-environment.ps1").write_text(source, encoding="utf-8-sig")

    def _run_bat(self):
        # /S /C needs the outer quotation pair in addition to the BAT filename's
        # pair. Passing an argument list would apply CRT escaping to CMD syntax.
        command_line = f'"{self.cmd}" /D /S /C ""{self.project / "一键启动.bat"}" -NoBrowser -StopAfterReady"'
        return subprocess.run(command_line, executable=str(self.cmd), shell=False,
                              cwd=self.unrelated, env=self.env, input="\r\n",
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              encoding="utf-8", errors="replace", timeout=30,
                              creationflags=subprocess.CREATE_NO_WINDOW)

    def _assert_forwarded_arguments(self):
        record = json.loads((self.project / "argv.json").read_text(encoding="utf-8"))
        self.assertEqual(Path(record["argv"][0]).resolve(), (self.scripts / "start_local.py").resolve())
        self.assertEqual(record["argv"][1:], ["--node-executable", sys.executable,
                                            "--no-browser", "--stop-after-ready"])
        # Success from this unrelated directory proves resolution is based on
        # the entry's location, rather than the caller's working directory.
        self.assertNotEqual(self.unrelated.resolve(), self.project.resolve())
        environment = json.loads((self.project / "environment.json").read_text(encoding="utf-8"))
        self.assertEqual(Path(environment["projectRoot"]).resolve(), self.project.resolve())
        self.assertEqual((environment["major"], environment["minor"]), (5, 1))

    def test_special_path_forwards_switches_and_creates_only_missing_config(self):
        self._environment_stub()
        config = self.backend / ".env"
        self.assertFalse(config.exists())
        first = self._run_bat()
        self.assertEqual(first.returncode, 0, first.stdout)
        self._assert_forwarded_arguments()
        self.assertEqual(config.read_bytes(), _SYNTHETIC_EXAMPLE)
        self.assertEqual((self.project / "calls.txt").read_text(encoding="utf-8").splitlines(), ["started"])

        config.write_bytes(_SYNTHETIC_CUSTOM)
        second = self._run_bat()
        self.assertEqual(second.returncode, 0, second.stdout)
        self._assert_forwarded_arguments()
        self.assertEqual(config.read_bytes(), _SYNTHETIC_CUSTOM)
        self.assertEqual((self.project / "calls.txt").read_text(encoding="utf-8").splitlines(), ["started", "started"])

    def test_environment_failure_preserves_error_and_existing_config(self):
        self._environment_stub(fail=True)
        config = self.backend / ".env"
        config.write_bytes(_SYNTHETIC_CUSTOM)
        result = self._run_bat()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(_FAILURE, result.stdout)
        self.assertIn("Startup failed", result.stdout)
        self.assertFalse((self.project / "argv.json").exists())
        self.assertFalse((self.project / "calls.txt").exists())
        self.assertEqual(config.read_bytes(), _SYNTHETIC_CUSTOM)


if __name__ == "__main__":
    unittest.main()
