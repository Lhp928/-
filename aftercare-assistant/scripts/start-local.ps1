param(
    [switch]$NoBrowser,
    [switch]$StopAfterReady
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding
$projectRoot = Split-Path -Parent $PSScriptRoot
$hashProvider = [Security.Cryptography.SHA256]::Create()
try {
    $rootHash = [BitConverter]::ToString($hashProvider.ComputeHash([Text.Encoding]::UTF8.GetBytes($projectRoot.ToLowerInvariant()))).Replace('-', '')
} finally { $hashProvider.Dispose() }
$mutex = New-Object Threading.Mutex($false, ('Local\AftercareAssistant.' + $rootHash))
$ownsMutex = $false
try {
    try { $ownsMutex = $mutex.WaitOne(0) }
    catch [Threading.AbandonedMutexException] { $ownsMutex = $true }
    if (-not $ownsMutex) { throw '本项目已有启动或安装窗口，请使用已有窗口，或关闭后再启动。' }
    Write-Host '售后有据：正在检查运行环境，缺失时自动安装。' -ForegroundColor Cyan
    $environment = & (Join-Path $PSScriptRoot 'ensure-environment.ps1') -ProjectRoot $projectRoot
    if (@($environment).Count -ne 1 -or -not $environment.PythonExe -or -not $environment.NodeExe) {
        throw '环境检查未返回完整的运行环境，请检查项目启动脚本。'
    }
    $configFile = Join-Path $projectRoot 'backend/.env'
    if (-not (Test-Path -LiteralPath $configFile)) {
        [IO.File]::Copy((Join-Path $projectRoot 'backend/.env.example'), $configFile, $false)
        Write-Host '已创建 backend/.env 配置；启动后可在页面的 OCR 设置中填写密钥。'
    }
    $arguments = @((Join-Path $PSScriptRoot 'start_local.py'), '--node-executable', $environment.NodeExe)
    if ($NoBrowser) { $arguments += '--no-browser' }
    if ($StopAfterReady) { $arguments += '--stop-after-ready' }
    & $environment.PythonExe @arguments
    if ($LASTEXITCODE -ne 0) { throw '服务启动未完成，请查看上方提示和 .runtime 中的日志。' }
} catch {
    Write-Host ('启动失败：' + $_.Exception.Message) -ForegroundColor Red
    exit 1
} finally {
    if ($ownsMutex) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
