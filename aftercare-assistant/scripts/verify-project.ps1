param(
    [string]$PythonExe = '',
    [string]$FrontendDirectory = '',
    [string]$NpmCli = '',
    [switch]$Live,
    [string]$ApiBase = 'http://127.0.0.1:8000'
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$backendDirectory = Join-Path $projectRoot 'backend'
if (-not $FrontendDirectory) {
    $FrontendDirectory = Join-Path $projectRoot 'frontend'
}
$FrontendDirectory = (Resolve-Path -LiteralPath $FrontendDirectory).Path
if (-not $PythonExe) {
    $candidate = Join-Path $backendDirectory '.venv/Scripts/python.exe'
    $PythonExe = if (Test-Path -LiteralPath $candidate) { $candidate } else { (Get-Command python -ErrorAction Stop).Source }
}
if (-not (Test-Path -LiteralPath (Join-Path $FrontendDirectory 'node_modules'))) {
    throw '前端依赖不存在，请先在 frontend 中执行 npm ci。'
}
if ($NpmCli) {
    $NpmCli = (Resolve-Path -LiteralPath $NpmCli).Path
    $nodeExe = (Get-Command node -ErrorAction Stop).Source
} else {
    $npmExe = (Get-Command npm.cmd -ErrorAction Stop).Source
}

function Invoke-CheckedPython {
    param([string[]]$Arguments)
    & $PythonExe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Python 检查失败，退出码 $LASTEXITCODE" }
}

function Invoke-CheckedNpm {
    param([string]$Script)
    if ($NpmCli) { & $nodeExe $NpmCli run $Script }
    else { & $npmExe run $Script }
    if ($LASTEXITCODE -ne 0) { throw "npm run $Script 失败，退出码 $LASTEXITCODE" }
}

# 每次使用全新临时目录，pytest 不会清理用户已有资料。
$testRoot = Join-Path ([System.IO.Path]::GetTempPath()) ('aftercare-verification-' + [guid]::NewGuid().ToString('N'))
[System.IO.Directory]::CreateDirectory($testRoot) | Out-Null
$previousBytecode = $env:PYTHONDONTWRITEBYTECODE
$previousDataMode = $env:VITE_DATA_MODE
$previousApiBase = $env:AFTERCARE_API_BASE
try {
    $env:PYTHONDONTWRITEBYTECODE = '1'
    Push-Location $backendDirectory
    try {
        Invoke-CheckedPython -Arguments @('-m', 'pytest', 'tests', '-q', '-o', 'addopts=', '-p', 'no:cacheprovider', ('--basetemp=' + (Join-Path $testRoot 'backend')))
        Invoke-CheckedPython -Arguments @('-m', 'unittest', 'discover', '-s', (Join-Path $projectRoot 'scripts'), '-p', 'test_*.py', '-v')
    } finally { Pop-Location }
    Push-Location $FrontendDirectory
    try {
        $env:VITE_DATA_MODE = 'api'
        foreach ($script in @('lint', 'build', 'check:validate', 'check:storage', 'check:calendar', 'check:api', 'check:evidence-delete', 'check:item-delete', 'check:local-mode', 'check:resilience', 'check:extraction', 'check:export', 'check:order-import', 'check:ocr-settings')) {
            $env:VITE_DATA_MODE = if ($script -in @('check:validate', 'check:storage', 'check:local-mode')) { 'local' } else { 'api' }
            Invoke-CheckedNpm $script
        }
        if ($Live) {
            $env:AFTERCARE_API_BASE = $ApiBase
            Invoke-CheckedNpm 'check:live'
        }
    } finally { Pop-Location }
    Write-Output '工作区验收检查全部通过。'
} finally {
    $env:PYTHONDONTWRITEBYTECODE = $previousBytecode
    $env:VITE_DATA_MODE = $previousDataMode
    $env:AFTERCARE_API_BASE = $previousApiBase
}
