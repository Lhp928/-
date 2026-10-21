param([int]$Port = 5173)

$ErrorActionPreference = 'Stop'
$frontendDirectory = Join-Path (Split-Path -Parent $PSScriptRoot) 'frontend'
$viteEntry = Join-Path $frontendDirectory 'node_modules/vite/bin/vite.js'
if (-not (Test-Path -LiteralPath $viteEntry)) {
    throw '缺少前端依赖，请先在 frontend 执行 npm ci。'
}
$nodeExe = (Get-Command node -ErrorAction Stop).Source
$previousDataMode = $env:VITE_DATA_MODE
Push-Location $frontendDirectory
try {
    $env:VITE_DATA_MODE = 'api'
    & $nodeExe $viteEntry --host 127.0.0.1 --port $Port --strictPort
    if ($LASTEXITCODE -ne 0) { throw "前端退出，退出码 $LASTEXITCODE" }
} finally {
    $env:VITE_DATA_MODE = $previousDataMode
    Pop-Location
}
