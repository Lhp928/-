param([int]$Port = 8000)

$ErrorActionPreference = 'Stop'
$backendDirectory = Join-Path (Split-Path -Parent $PSScriptRoot) 'backend'
$pythonExe = Join-Path $backendDirectory '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) {
    throw '缺少 backend/.venv，请先按 README 安装 requirements 依赖。'
}
Push-Location $backendDirectory
try {
    & $pythonExe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port $Port
    if ($LASTEXITCODE -ne 0) { throw "后端退出，退出码 $LASTEXITCODE" }
} finally { Pop-Location }
