[CmdletBinding()]
param([string]$ProjectRoot = '')

$ErrorActionPreference = 'Stop'
$script:AcBootstrapScriptRoot = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($ProjectRoot)) { $ProjectRoot = Split-Path -Parent $PSScriptRoot }

function Get-AcSha256File {
    param([string]$Path)
    $stream = [IO.File]::OpenRead($Path)
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($algorithm.ComputeHash($stream))).Replace('-', '') }
    finally { $algorithm.Dispose(); $stream.Dispose() }
}

function ConvertTo-AcNativeArgument {
    param([AllowEmptyString()][string]$Value)
    if ($Value.Length -gt 0 -and $Value -notmatch '[\s"]') { return $Value }
    $escaped = [regex]::Replace($Value, '(\\*)"', '$1$1\"')
    $escaped = [regex]::Replace($escaped, '(\\+)$', '$1$1')
    return '"' + $escaped + '"'
}

function Invoke-AcNative {
    param([string]$Executable, [string[]]$Arguments, [hashtable]$Environment = @{})
    if ($Arguments.Count -gt 0 -and $Arguments[0] -eq '-I') {
        $Arguments = @('-X', 'utf8') + $Arguments
    }
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $Executable
    $info.Arguments = (($Arguments | ForEach-Object { ConvertTo-AcNativeArgument $_ }) -join ' ')
    $info.WorkingDirectory = $script:AcBackend
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardOutputEncoding = New-Object System.Text.UTF8Encoding($false)
    $info.StandardErrorEncoding = New-Object System.Text.UTF8Encoding($false)
    $defaults = @{
        UV_CACHE_DIR = (Join-Path $script:AcRuntime 'cache/uv')
        PIP_CACHE_DIR = (Join-Path $script:AcRuntime 'cache/pip')
        PIP_DISABLE_PIP_VERSION_CHECK = '1'
        PYTHONUTF8 = '1'
        PYTHONDONTWRITEBYTECODE = '1'
        PYTHON_DOTENV_DISABLED = '1'
    }
    foreach ($key in $defaults.Keys) { $info.EnvironmentVariables[$key] = $defaults[$key] }
    foreach ($key in $Environment.Keys) { $info.EnvironmentVariables[$key] = $Environment[$key] }
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $info
    try {
        [void]$process.Start()
        $outTask = $process.StandardOutput.ReadToEndAsync()
        $errTask = $process.StandardError.ReadToEndAsync()
        $process.WaitForExit()
        return [pscustomobject]@{ ExitCode = $process.ExitCode; Output = $outTask.Result; Error = $errTask.Result }
    } catch {
        return [pscustomobject]@{ ExitCode = -1; Output = ''; Error = '无法执行本地环境工具。' }
    } finally { $process.Dispose() }
}

function Invoke-AcInstallCommand {
    param([string]$Executable, [string[]]$Arguments, [string]$Stage, [hashtable]$Environment = @{})
    Write-Host $Stage
    $result = Invoke-AcNative $Executable $Arguments $Environment
    foreach ($message in @($result.Output, $result.Error)) {
        if ($message) { Write-Host ($message.Trim()) }
    }
    if ($result.ExitCode -ne 0) { throw "$Stage 失败，请检查网络连接、磁盘空间和安装权限后重试。" }
}

function Get-AcOwnedPath {
    param([string]$RelativePath)
    $path = [IO.Path]::GetFullPath((Join-Path $script:AcRoot $RelativePath))
    if (-not $path.StartsWith($script:AcRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        throw '环境目录不能位于项目之外。'
    }
    $current = $path
    while ($current.Length -ge $script:AcRoot.Length) {
        if (Test-Path -LiteralPath $current) {
            if (((Get-Item -LiteralPath $current -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw '环境目录包含链接，请使用项目内的普通目录。'
            }
        }
        if ($current -eq $script:AcRoot) { break }
        $current = Split-Path -Parent $current
    }
    return $path
}

function Initialize-AcEnvironment {
    param([string]$Root)
    $script:AcRoot = (Resolve-Path -LiteralPath $Root).Path.TrimEnd('\', '/')
    $script:AcBackend = Join-Path $script:AcRoot 'backend'
    foreach ($required in @('backend/requirements.txt', 'backend/pyproject.toml', 'backend/app/main.py', 'backend/src/buycare/__init__.py')) {
        if (-not (Test-Path -LiteralPath (Join-Path $script:AcRoot $required) -PathType Leaf)) {
            throw '项目文件不完整，请在完整的 aftercare-assistant 项目中启动。'
        }
    }
    $script:AcRuntime = Get-AcOwnedPath '.runtime'
    [void][IO.Directory]::CreateDirectory($script:AcRuntime)
    [void][IO.Directory]::CreateDirectory((Get-AcOwnedPath '.runtime/cache'))
}

function Get-AcPythonInfo {
    param([string]$Executable)
    if (-not $Executable -or -not (Test-Path -LiteralPath $Executable -PathType Leaf)) { return $null }
    if ($Executable -match '\\Microsoft\\WindowsApps\\') { return $null }
    $code = 'import json,sys; print(json.dumps({"version":list(sys.version_info[:3]),"executable":sys.executable,"prefix":sys.prefix,"base_prefix":sys.base_prefix,"base_executable":getattr(sys,"_base_executable",sys.executable)}))'
    $result = Invoke-AcNative $Executable @('-I', '-c', $code)
    if ($result.ExitCode -ne 0) { return $null }
    try {
        $data = $result.Output | ConvertFrom-Json
        if ($data.version[0] -ne 3 -or $data.version[1] -lt 11) { return $null }
        return $data
    } catch { return $null }
}

function Get-AcExistingUv {
    $candidates = @((Join-Path $script:AcRuntime 'tools/uv/uv.exe'))
    $command = Get-Command uv.exe -ErrorAction SilentlyContinue
    if ($command) { $candidates += $command.Source }
    if ($env:USERPROFILE) { $candidates += (Join-Path $env:USERPROFILE '.local/bin/uv.exe') }
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            $result = Invoke-AcNative $candidate @('--version')
            if ($result.ExitCode -eq 0 -and $result.Output -match 'uv (\d+\.\d+\.\d+)') {
                if ([version]$Matches[1] -ge [version]'0.12.10') { return $candidate }
            }
        }
    }
    return $null
}

function Save-AcOfficialDownload {
    param([string]$Uri, [string]$Destination)
    # No remote installer is executed. TLS certificate validation stays enabled.
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    try {
        Invoke-WebRequest -Uri $Uri -OutFile $Destination -UseBasicParsing -TimeoutSec 180 -ErrorAction Stop
        return
    } catch {
        # Some restricted Windows hosts deny Schannel credentials. An existing
        # Node runtime can download the same official URL with normal TLS.
        $node = Get-Command node.exe -ErrorAction SilentlyContinue
        if ($node) {
            $code = "const fs=require('node:fs');const{pipeline}=require('node:stream/promises');const{Readable}=require('node:stream');(async()=>{const r=await fetch(process.argv[1],{signal:AbortSignal.timeout(180000)});if(!r.ok||!r.body)throw Error('download');await pipeline(Readable.fromWeb(r.body),fs.createWriteStream(process.argv[2]));})().catch(()=>process.exit(1));"
            $result = Invoke-AcNative $node.Source @('-e', $code, $Uri, $Destination)
            if ($result.ExitCode -eq 0) { return }
        }
        throw '无法从官方下载环境工具，请检查网络连接后重试。'
    }
}

function Install-AcUv {
    $existing = Get-AcExistingUv
    if ($existing) { return $existing }
    Write-Host '未找到 Python 管理工具，正在下载项目内的 uv。'
    # Official Astral uv PyPI release metadata, pinned and checked 2026-10-15:
    # https://pypi.org/pypi/uv/0.12.10/json (Windows wheels are ZIP archives).
    $architecture = $env:PROCESSOR_ARCHITEW6432
    if (-not $architecture) { $architecture = $env:PROCESSOR_ARCHITECTURE }
    if ($architecture -eq 'ARM64') {
        $url = 'https://files.pythonhosted.org/packages/84/10/fa542546044f783060d09a624f9964b595c0a0713cf2d89ade69c6667d8b/uv-0.12.10-py3-none-win_arm64.whl'
        $sha = '4f097c6b7f63eceb3faf5102009f9a8cc22fd7d8a341858d2fd540f46a592f7a'
    } elseif ([Environment]::Is64BitOperatingSystem) {
        $url = 'https://files.pythonhosted.org/packages/a6/88/e980985d93283c546374b6b9dfa486a28091c4c056226711e31bb0f722d1/uv-0.12.10-py3-none-win_amd64.whl'
        $sha = '2ad71395c31b5db20c56327f62ee0299f75833308d4413284aba87324d092afa'
    } else { throw '自动安装 Python 需要 64 位 Windows。' }
    $archive = Get-AcOwnedPath ('.runtime/cache/uv-' + [guid]::NewGuid().ToString('N') + '.whl')
    $directory = Get-AcOwnedPath '.runtime/tools/uv'
    [void][IO.Directory]::CreateDirectory($directory)
    $target = Get-AcOwnedPath '.runtime/tools/uv/uv.exe'
    try {
        Save-AcOfficialDownload $url $archive
        if ((Get-AcSha256File $archive) -ne $sha) {
            throw 'uv 下载校验失败，未执行下载的文件，请重试。'
        }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = [IO.Compression.ZipFile]::OpenRead($archive)
        try {
            # Wheel scripts can live under <distribution>.data/scripts/. Only
            # one uv.exe is accepted; its archive path is never used on disk.
            $entries = @($zip.Entries | Where-Object { $_.Name -eq 'uv.exe' })
            if ($entries.Count -ne 1) { throw '官方 uv 安装包结构不正确。' }
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entries[0], $target, $true)
        } finally { $zip.Dispose() }
    } finally { if (Test-Path -LiteralPath $archive) { Remove-Item -LiteralPath $archive -Force } }
    $validated = Get-AcExistingUv
    if (-not $validated) { throw '项目内 uv 工具无法运行。' }
    return $validated
}

function Find-AcPython {
    foreach ($name in @('python.exe', 'python3.exe', 'python3.11.exe')) {
        $command = Get-Command $name -ErrorAction SilentlyContinue
        if ($command) {
            $info = Get-AcPythonInfo $command.Source
            if ($info) { return $info.executable }
        }
    }
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        # List only: invoking py with a missing version can trigger a global install.
        $listed = Invoke-AcNative $launcher.Source @('-0p')
        foreach ($line in ($listed.Output -split "`r?`n")) {
            if ($line -match '([A-Za-z]:\\.+python\.exe)\s*$') {
                $info = Get-AcPythonInfo $Matches[1]
                if ($info) { return $info.executable }
            }
        }
    }
    $uv = Get-AcExistingUv
    if ($uv) {
        $found = Invoke-AcNative $uv @('--no-config', 'python', 'find', '--no-python-downloads', '>=3.11')
        if ($found.ExitCode -eq 0) {
            $info = Get-AcPythonInfo $found.Output.Trim()
            if ($info) { return $info.executable }
        }
    }
    $uv = Install-AcUv
    $managed = Get-AcOwnedPath '.runtime/python'
    $environment = @{ UV_PYTHON_INSTALL_DIR = $managed; UV_PYTHON_BIN_DIR = (Get-AcOwnedPath '.runtime/tools/python-bin') }
    Invoke-AcInstallCommand $uv @('--no-config', 'python', 'install', '--install-dir', $managed, '--no-bin', '--no-registry', '3.11') '正在下载项目内的 Python 3.11（不会修改系统 PATH 或注册表）。' $environment
    $found = Invoke-AcNative $uv @('--no-config', 'python', 'find', '--managed-python', '--no-python-downloads', '3.11') $environment
    if ($found.ExitCode -eq 0) {
        $info = Get-AcPythonInfo $found.Output.Trim()
        if ($info) { return $info.executable }
    }
    throw '项目内 Python 安装失败，请检查网络后重试。'
}

function Test-AcBackend {
    param([string]$PythonExe)
    $code = @'
import importlib, importlib.metadata as metadata, pathlib, sys, tomllib
from packaging.requirements import Requirement
root = pathlib.Path(sys.argv[1]).resolve()
assert sys.version_info >= (3, 11)
assert pathlib.Path(sys.prefix).resolve() == (root / '.venv').resolve()
for name in ('fastapi','uvicorn','multipart','httpx','pydantic','PIL','dotenv','openai','pytest'):
    importlib.import_module(name)
app = importlib.import_module('app.main')
core = importlib.import_module('buycare.bootstrap')
assert pathlib.Path(app.__file__).resolve().is_relative_to(root / 'app')
assert pathlib.Path(core.__file__).resolve().is_relative_to(root / 'src' / 'buycare')
assert (root/'app/migrations/0001_init.sql').is_file()
assert (root/'app/migrations/0002_idempotency_attempt.sql').is_file()
requirements = [s.strip() for s in (root/'requirements.txt').read_text(encoding='utf-8-sig').splitlines() if s.strip() and not s.lstrip().startswith('#')]
requirements += tomllib.loads((root/'pyproject.toml').read_text(encoding='utf-8-sig'))['project'].get('dependencies', [])
pending = [Requirement(s) for s in requirements]
seen = set()
while pending:
    req = pending.pop()
    if req.marker and not req.marker.evaluate():
        continue
    assert metadata.version(req.name) in req.specifier
    for extra in req.extras:
        key = (req.name, extra)
        if key in seen: continue
        seen.add(key)
        for raw in metadata.requires(req.name) or []:
            child = Requirement(raw)
            if not child.marker or child.marker.evaluate({'extra':extra}):
                child.marker = None
                pending.append(child)
'@
    $imports = Invoke-AcNative $PythonExe @('-I', '-c', $code, $script:AcBackend)
    if ($imports.ExitCode -ne 0) { return $false }
    $check = Invoke-AcNative $PythonExe @('-I', '-m', 'pip', 'check')
    return ($check.ExitCode -eq 0)
}

function Ensure-AcBackend {
    $venv = Get-AcOwnedPath 'backend/.venv'
    $python = Join-Path $venv 'Scripts/python.exe'
    $info = Get-AcPythonInfo $python
    if ($info -and ([IO.Path]::GetFullPath($info.prefix) -ne $venv)) { $info = $null }
    if (-not $info) {
        $basePython = Find-AcPython
        if (Test-Path -LiteralPath $venv) {
            $backup = Get-AcOwnedPath ('.runtime/backups/venv-' + [guid]::NewGuid().ToString('N'))
            [void][IO.Directory]::CreateDirectory((Split-Path -Parent $backup))
            # Both resolved absolute targets were checked inside this project.
            Move-Item -LiteralPath $venv -Destination $backup
            Write-Host '旧 Python 环境无法运行，已保留备份并重建。'
        }
        $uv = Get-AcExistingUv
        if ($uv) {
            Invoke-AcInstallCommand $uv @('--no-config', 'venv', '--seed', '--python', $basePython, $venv) '正在创建后端 Python 环境。'
        } else {
            Invoke-AcInstallCommand $basePython @('-I', '-m', 'venv', $venv) '正在创建后端 Python 环境。'
        }
    }
    $pip = Invoke-AcNative $python @('-I', '-m', 'pip', '--version')
    if ($pip.ExitCode -ne 0) {
        $seed = Invoke-AcNative $python @('-I', '-m', 'ensurepip', '--upgrade')
        if ($seed.ExitCode -ne 0) {
            $uv = Install-AcUv
            Invoke-AcInstallCommand $uv @('--no-config', 'pip', 'install', '--python', $python, 'pip', 'setuptools', 'wheel') '正在补齐后端安装工具。'
        }
    }
    $stampPath = Get-AcOwnedPath '.runtime/backend-environment.json'
    $requirementsHash = Get-AcSha256File (Join-Path $script:AcBackend 'requirements.txt')
    $projectHash = Get-AcSha256File (Join-Path $script:AcBackend 'pyproject.toml')
    $previous = $null
    if (Test-Path -LiteralPath $stampPath) {
        try { $previous = Get-Content -LiteralPath $stampPath -Raw | ConvertFrom-Json } catch { $previous = $null }
    }
    $changed = $previous -and ($previous.RequirementsSha256 -ne $requirementsHash -or $previous.ProjectSha256 -ne $projectHash -or $previous.Schema -ne 1)
    $healthy = Test-AcBackend $python
    if ($changed -or -not $healthy) {
        Invoke-AcInstallCommand $python @('-I', '-m', 'pip', 'install', '-r', (Join-Path $script:AcBackend 'requirements.txt')) '正在自动安装后端 requirements 依赖。'
        $builder = Invoke-AcNative $python @('-I', '-c', 'import importlib.metadata as m; from packaging.version import Version; import wheel; assert Version(m.version("setuptools")) >= Version("68")')
        if ($builder.ExitCode -ne 0) {
            Invoke-AcInstallCommand $python @('-I', '-m', 'pip', 'install', 'setuptools>=68', 'wheel') '正在补齐项目安装工具。'
        }
        # All build requirements were checked above. Avoid a second temporary
        # environment downloading the same tools, while keeping dependency
        # installation explicit in the requirements step.
        Invoke-AcInstallCommand $python @('-I', '-m', 'pip', 'install', '--no-deps', '--no-build-isolation', '-e', $script:AcBackend) '正在连接本项目后端包。'
        if (-not (Test-AcBackend $python)) { throw '后端依赖安装后校验未通过，请检查安装输出后重试。' }
    } else { Write-Host '后端 Python 环境检查通过，无需重复安装。' }
    $stamp = @{ Schema = 1; RequirementsSha256 = $requirementsHash; ProjectSha256 = $projectHash; PythonExe = $python }
    $temporary = Get-AcOwnedPath ('.runtime/backend-state-' + [guid]::NewGuid().ToString('N') + '.tmp')
    try {
        [IO.File]::WriteAllText($temporary, ($stamp | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))
        Move-Item -LiteralPath $temporary -Destination $stampPath -Force
    } finally { if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary -Force } }
    return $python
}

# Dot-sourcing exposes the narrow helpers for isolated bootstrap regression tests.
if ($MyInvocation.InvocationName -eq '.') { return }
Initialize-AcEnvironment $ProjectRoot
$installLock = $null
$lockPath = Get-AcOwnedPath '.runtime/backend-install.lock'
$lockDeadline = [DateTime]::UtcNow.AddMinutes(3)
try {
    while ($null -eq $installLock) {
        try { $installLock = [IO.File]::Open($lockPath, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None) }
        catch [IO.IOException] {
            if ([DateTime]::UtcNow -gt $lockDeadline) { throw '另一个窗口正在准备后端环境，请稍后重试。' }
            Start-Sleep -Milliseconds 250
        }
    }
    $pythonExe = Ensure-AcBackend
} finally { if ($null -ne $installLock) { $installLock.Dispose() } }
$frontendHelper = Join-Path $script:AcBootstrapScriptRoot 'ensure-frontend.ps1'
if (-not (Test-Path -LiteralPath $frontendHelper -PathType Leaf)) { throw '缺少前端环境准备脚本。' }
$frontend = & $frontendHelper -ProjectRoot $script:AcRoot
if (-not $frontend.NodeExe -or -not (Test-Path -LiteralPath $frontend.NodeExe -PathType Leaf)) { throw '前端环境检查未返回可用 Node。' }
[pscustomobject]@{ PythonExe = $pythonExe; NodeExe = $frontend.NodeExe }
