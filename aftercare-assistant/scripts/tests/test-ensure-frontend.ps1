param(
    [string]$ProjectRoot = (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)),
    [string]$OfficialNodeArchive = ''
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding($false)
$helper = Join-Path $ProjectRoot 'scripts/ensure-frontend.ps1'
$nodeExe = (Get-Command node.exe -CommandType Application -ErrorAction Stop).Source
$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('aftercare-frontend-helper-check-' + [guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($testRoot) | Out-Null
$passed = 0
$utf8 = New-Object Text.UTF8Encoding($false)
function Assert-Check {
    param([bool]$Condition, [string]$Description)
    if (-not $Condition) { throw "FAIL: $Description" }
    $script:passed++
    Write-Host "PASS: $Description"
}
function Write-Json {
    param([string]$Path, $Value)
    [IO.Directory]::CreateDirectory((Split-Path -Parent $Path)) | Out-Null
    [IO.File]::WriteAllText($Path, ($Value | ConvertTo-Json -Depth 15), $script:utf8)
}
function Write-InstalledFixture {
    param([string]$Root)
    $frontend = Join-Path $Root 'frontend'
    $package = @{ name = 'fixture-tool'; version = '1.0.0'; main = 'index.js'; bin = @{ 'fixture-tool' = 'bin/cli.js' } }
    Write-Json (Join-Path $frontend 'node_modules/fixture-tool/package.json') $package
    [IO.File]::WriteAllText((Join-Path $frontend 'node_modules/fixture-tool/index.js'), 'module.exports = {};', $script:utf8)
    [IO.Directory]::CreateDirectory((Join-Path $frontend 'node_modules/fixture-tool/bin')) | Out-Null
    [IO.File]::WriteAllText((Join-Path $frontend 'node_modules/fixture-tool/bin/cli.js'), 'console.log("fixture");', $script:utf8)
    Write-Json (Join-Path $frontend 'node_modules/.package-lock.json') @{ lockfileVersion = 3; packages = @{ 'node_modules/fixture-tool' = @{ version = '1.0.0'; resolved = 'https://example.invalid/fixture-tool.tgz'; integrity = 'sha512-fixture' } } }
}
function New-Fixture {
    param([string]$Name, [switch]$Installed)
    $root = Join-Path $script:testRoot $Name
    $manifest = @{ name = 'environment-fixture'; version = '1.0.0'; private = $true; engines = @{ node = '^22.18.0 || >=24.12.0' }; dependencies = @{ 'fixture-tool' = '1.0.0' } }
    Write-Json (Join-Path $root 'frontend/package.json') $manifest
    Write-Json (Join-Path $root 'frontend/package-lock.json') @{ name = $manifest.name; version = $manifest.version; lockfileVersion = 3; packages = @{ '' = @{ name = $manifest.name; version = $manifest.version; dependencies = $manifest.dependencies }; 'node_modules/fixture-tool' = @{ version = '1.0.0'; resolved = 'https://example.invalid/fixture-tool.tgz'; integrity = 'sha512-fixture' } } }
    if ($Installed) { Write-InstalledFixture $root }
    return $root
}
function Get-NpmCalls {
    param([string]$Root)
    $log = Join-Path $Root 'frontend/npm-calls.jsonl'
    if (-not (Test-Path -LiteralPath $log)) { return 0 }
    return @([IO.File]::ReadAllLines($log)).Count
}
function Invoke-Fixture {
    param([string]$Root)
    $result = @(& $script:helper -ProjectRoot $Root)
    Assert-Check ($result.Count -eq 1 -and @($result[0].PSObject.Properties).Count -eq 1 -and $result[0].NodeExe -and (Test-Path -LiteralPath $result[0].NodeExe)) '成功 pipeline 只返回一个 NodeExe 对象'
    return $result[0]
}
function Invoke-LoggedFixture {
    param([string]$Root)
    $previousWriter = [Console]::Out
    $writer = New-Object IO.StringWriter
    try {
        [Console]::SetOut($writer)
        $result = Invoke-Fixture $Root
        return [pscustomobject]@{ Environment = $result; Text = $writer.ToString() }
    } finally { [Console]::SetOut($previousWriter); $writer.Dispose() }
}
function Expect-Failure {
    param([string]$Root, [string]$Pattern, [string]$Description)
    $message = ''
    try { & $script:helper -ProjectRoot $Root | Out-Null } catch { $message = $_.Exception.Message }
    Assert-Check ($message -match $Pattern) $Description
    Assert-Check (-not (Test-Path -LiteralPath (Join-Path $Root '.runtime/frontend-dependencies.json'))) '失败不写成功 stamp'
}

# Load only the version predicate from the real helper, rather than copying it.
$tokens = $null
$parseErrors = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($helper, [ref]$tokens, [ref]$parseErrors)
Assert-Check ($parseErrors.Count -eq 0) 'helper 可由当前 PowerShell 解析'
$versionFunction = $ast.Find({ param($item) $item -is [Management.Automation.Language.FunctionDefinitionAst] -and $item.Name -eq 'Test-FrontendEngine' }, $true)
. ([scriptblock]::Create($versionFunction.Extent.Text))
$hashFunction = $ast.Find({ param($item) $item -is [Management.Automation.Language.FunctionDefinitionAst] -and $item.Name -eq 'Get-FrontendFileSha256' }, $true)
. ([scriptblock]::Create($hashFunction.Extent.Text))
foreach ($entry in @(@('22.17.9', $false), @('22.18.0', $true), @('22.99.0', $true), @('23.99.0', $false), @('24.11.9', $false), @('24.12.0', $true), @('25.0.0', $true), @('24.12.0-rc.1', $false))) {
    Assert-Check ((Test-FrontendEngine $entry[0] '^22.18.0 || >=24.12.0') -eq $entry[1]) ("实际版本范围判断 $($entry[0])")
}
Assert-Check (([IO.File]::ReadAllBytes($helper)[0..2] -join ',') -eq '239,187,191') 'helper 保存为 UTF-8 BOM'

$fixtureNodeDirectory = Join-Path $testRoot 'node-with-fixture-npm'
[IO.Directory]::CreateDirectory($fixtureNodeDirectory) | Out-Null
Copy-Item -LiteralPath $nodeExe -Destination (Join-Path $fixtureNodeDirectory 'node.exe')
$npmPath = Join-Path $fixtureNodeDirectory 'node_modules/npm/bin/npm-cli.js'
[IO.Directory]::CreateDirectory((Split-Path -Parent $npmPath)) | Out-Null
$npmFixture = @'
const fs = require('node:fs');
const path = require('node:path');
fs.appendFileSync('npm-calls.jsonl', JSON.stringify(process.argv.slice(2)) + '\n');
if (process.argv.includes('--version')) { console.log('11.19.1'); process.exit(0); }
if (process.argv[2] !== 'ci' || !process.argv.includes('--include=dev')) process.exit(88);
if (!process.env.PATH.toLowerCase().startsWith(path.dirname(process.execPath).toLowerCase() + ';')) process.exit(89);
const root = process.cwd();
const lock = JSON.parse(fs.readFileSync('package-lock.json', 'utf8'));
const directory = path.join(root, 'node_modules/fixture-tool');
fs.mkdirSync(path.join(directory, 'bin'), { recursive: true });
if (fs.existsSync('.fixture-fail-npm')) {
  fs.unlinkSync('.fixture-fail-npm');
  fs.writeFileSync(path.join(directory, 'package.json'), '{');
  console.error('fixture npm warning and failure'); process.exit(42);
}
fs.writeFileSync(path.join(directory, 'package.json'), JSON.stringify({name:'fixture-tool',version:'1.0.0',main:'index.js',bin:{'fixture-tool':'bin/cli.js'}}));
fs.writeFileSync(path.join(directory, 'index.js'), 'module.exports = {};');
fs.writeFileSync(path.join(directory, 'bin/cli.js'), 'console.log("fixture");');
fs.writeFileSync(path.join(root,'node_modules/.package-lock.json'), JSON.stringify({lockfileVersion:3,packages:{'node_modules/fixture-tool':lock.packages['node_modules/fixture-tool']}}));
console.log('fixture npm ci stdout');
console.error('fixture npm nonfatal warning');
'@
[IO.File]::WriteAllText($npmPath, $npmFixture, $utf8)
$previousPath = $env:PATH
$previousProfile = $env:USERPROFILE
$existingDownloadFunction = Get-Item -LiteralPath Function:\Invoke-WebRequest -ErrorAction SilentlyContinue
$global:EnsureFrontendDownloadCalls = New-Object 'System.Collections.Generic.List[string]'
$global:EnsureFrontendArchive = ''
$global:EnsureFrontendHash = ''
$global:EnsureFrontendCorrupt = $false
function global:Invoke-WebRequest {
    param($Uri, $OutFile, [switch]$UseBasicParsing, $TimeoutSec, $ErrorAction)
    $global:EnsureFrontendDownloadCalls.Add([string]$Uri)
    if ([string]$Uri -eq 'https://nodejs.org/dist/latest-v24.x/SHASUMS256.txt') {
        [IO.File]::WriteAllText($OutFile, ($global:EnsureFrontendHash + '  ' + [IO.Path]::GetFileName($global:EnsureFrontendArchive) + "`n"))
    } elseif ($global:EnsureFrontendCorrupt) {
        [IO.File]::WriteAllText($OutFile, 'corrupted archive')
    } else {
        Copy-Item -LiteralPath $global:EnsureFrontendArchive -Destination $OutFile
    }
}
try {
    $env:PATH = $fixtureNodeDirectory + ';' + (Join-Path $env:SystemRoot 'System32')
    $env:USERPROFILE = Join-Path $testRoot 'empty-profile'
    $healthy = New-Fixture '中文路径 健康已有依赖' -Installed
    $lockHash = Get-FrontendFileSha256 (Join-Path $healthy 'frontend/package-lock.json')
    $firstLog = Invoke-LoggedFixture $healthy
    $first = $firstLog.Environment
    Assert-Check ($firstLog.Text -match '前端依赖检查通过，无需重复安装。' -and $firstLog.Text -notmatch '安装工具|正在下载|正正在在|前前端端') '健康提示单行输出且不误报安装或下载'
    Assert-Check ((Get-NpmCalls $healthy) -eq 0 -and $global:EnsureFrontendDownloadCalls.Count -eq 0) '无 stamp 但完整依赖与锁匹配时不调用 npm、不下载'
    Assert-Check (Test-Path -LiteralPath (Join-Path $healthy '.runtime/frontend-dependencies.json')) '首次健康采用建立 stamp'
    $second = Invoke-Fixture $healthy
    Assert-Check ((Get-NpmCalls $healthy) -eq 0 -and $second.NodeExe -eq $first.NodeExe) '健康再次启动不需要 npm'

    $stampPath = Join-Path $healthy '.runtime/frontend-dependencies.json'
    $legacyStamp = Get-Content -LiteralPath $stampPath -Raw | ConvertFrom-Json
    $legacyStamp.schema = 1
    $legacyStamp.PSObject.Properties.Remove('installManifestSha256')
    $legacyStamp.packageSha256 = 'old-package-without-the-new-check-command'
    Write-Json $stampPath $legacyStamp
    Invoke-Fixture $healthy | Out-Null
    $upgradedStamp = Get-Content -LiteralPath $stampPath -Raw | ConvertFrom-Json
    Assert-Check ((Get-NpmCalls $healthy) -eq 0 -and $upgradedStamp.schema -eq 2 -and $upgradedStamp.installManifestSha256) '旧安装状态健康时升级记录，不因新增检查命令重装'

    $originalStamp = [IO.File]::ReadAllText($stampPath)
    $stampObject = $originalStamp | ConvertFrom-Json
    $stampObject.lockSha256 = 'changed'
    Write-Json $stampPath $stampObject
    Invoke-Fixture $healthy | Out-Null
    Assert-Check ((Get-NpmCalls $healthy) -eq 2) 'stamp 锁哈希变化触发 npm ci'
    Assert-Check ((Get-FrontendFileSha256 (Join-Path $healthy 'frontend/package-lock.json')) -eq $lockHash) '安装保持项目锁文件不变'

    Remove-Item -LiteralPath (Join-Path $healthy 'frontend/node_modules/fixture-tool/bin/cli.js') -Force
    Invoke-Fixture $healthy | Out-Null
    Assert-Check ((Get-NpmCalls $healthy) -eq 4 -and (Test-Path -LiteralPath (Join-Path $healthy 'frontend/node_modules/fixture-tool/bin/cli.js'))) '构建工具文件损坏时自动修复'
    [IO.File]::WriteAllText((Join-Path $healthy 'frontend/node_modules/fixture-tool/package.json'), '{')
    Invoke-Fixture $healthy | Out-Null
    Assert-Check ((Get-NpmCalls $healthy) -eq 6) '依赖 package.json 损坏时自动重装'

    $manifestPath = Join-Path $healthy 'frontend/package.json'
    [IO.File]::AppendAllText($manifestPath, "`n", $utf8)
    Invoke-Fixture $healthy | Out-Null
    Assert-Check ((Get-NpmCalls $healthy) -eq 6) '只调整 package.json 格式不重复安装'
    $changedManifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    $changedManifest | Add-Member -NotePropertyName scripts -NotePropertyValue @{ 'check:new' = 'node check.mjs'; dev = 'vite' }
    Write-Json $manifestPath $changedManifest
    Invoke-Fixture $healthy | Out-Null
    Assert-Check ((Get-NpmCalls $healthy) -eq 6) '只新增检查命令或启动命令不重复安装'
    $changedManifest.scripts['postinstall'] = 'node install.mjs'
    Write-Json $manifestPath $changedManifest
    $changedLog = Invoke-LoggedFixture $healthy
    Assert-Check ((Get-NpmCalls $healthy) -eq 8 -and $changedLog.Text -match '安装配置或运行环境已更新') '安装生命周期变化必须安装且提示准确'
    Assert-Check ($changedLog.Text -match 'fixture npm nonfatal warning') '保留真实 npm 警告，不靠隐藏日志伪装修复'
    [IO.File]::AppendAllText((Join-Path $healthy 'frontend/package-lock.json'), "`n", $utf8)
    Invoke-Fixture $healthy | Out-Null
    Assert-Check ((Get-NpmCalls $healthy) -eq 10) '真实锁文件哈希变化触发安装'

    $interrupted = New-Fixture '中断后恢复'
    [IO.File]::WriteAllText((Join-Path $interrupted 'frontend/.fixture-fail-npm'), 'once')
    Expect-Failure $interrupted 'npm ci 失败.*42' 'npm 非零退出可见且不会被 stderr 误判为成功'
    Invoke-Fixture $interrupted | Out-Null
    Assert-Check ((Get-NpmCalls $interrupted) -eq 4) '中断留下的部分 node_modules 可在下次启动恢复'

    if ($OfficialNodeArchive) {
        $global:EnsureFrontendArchive = (Resolve-Path -LiteralPath $OfficialNodeArchive).Path
        $global:EnsureFrontendHash = Get-FrontendFileSha256 $global:EnsureFrontendArchive
        Assert-Check ([IO.Path]::GetFileName($global:EnsureFrontendArchive) -match '^node-v24\.\d+\.\d+-win-(x64|arm64)\.zip$') '下载分支使用官方格式 Node 24 ZIP'
        $env:PATH = Join-Path $env:SystemRoot 'System32'
        $missingNode = New-Fixture '无 Node 自动补装' -Installed
        $downloaded = Invoke-Fixture $missingNode
        Assert-Check ($downloaded.NodeExe.StartsWith((Join-Path $missingNode '.runtime/runtimes/node'), [StringComparison]::OrdinalIgnoreCase)) '无 PATH 和 Codex Node 时安装项目私有 Node'
        Assert-Check ((Get-NpmCalls $missingNode) -eq 0) '补 Node 后保留健康依赖无需 npm ci'
        Assert-Check ($global:EnsureFrontendDownloadCalls.Count -eq 2 -and $global:EnsureFrontendDownloadCalls[1] -match '^https://nodejs.org/dist/v24\.\d+\.\d+/node-v24\.\d+\.\d+-win-(x64|arm64)\.zip$') '下载清单与 ZIP 仅使用官方 HTTPS 来源'
        $nodeOnly = Join-Path $testRoot 'node-without-npm'
        [IO.Directory]::CreateDirectory($nodeOnly) | Out-Null
        Copy-Item -LiteralPath $nodeExe -Destination (Join-Path $nodeOnly 'node.exe')
        $env:PATH = $nodeOnly + ';' + (Join-Path $env:SystemRoot 'System32')
        # npm itself is an external boundary here: package installation uses
        # the same synthetic CLI as above, never example.invalid/the network.
        $archiveName = [IO.Path]::GetFileName($global:EnsureFrontendArchive)
        $distribution = Join-Path $testRoot ('npm-distribution/' + [IO.Path]::GetFileNameWithoutExtension($archiveName))
        [IO.Directory]::CreateDirectory((Join-Path $distribution 'node_modules/npm/bin')) | Out-Null
        Copy-Item -LiteralPath $nodeExe -Destination (Join-Path $distribution 'node.exe')
        [IO.File]::WriteAllText((Join-Path $distribution 'node_modules/npm/bin/npm-cli.js'), $npmFixture, $utf8)
        $fixtureArchive = Join-Path $testRoot ('npm-fixture/' + $archiveName)
        [IO.Directory]::CreateDirectory((Split-Path -Parent $fixtureArchive)) | Out-Null
        Compress-Archive -LiteralPath $distribution -DestinationPath $fixtureArchive -CompressionLevel Fastest
        $global:EnsureFrontendArchive = $fixtureArchive
        $global:EnsureFrontendHash = Get-FrontendFileSha256 $fixtureArchive
        $missingNpm = New-Fixture '已有Node但缺少npm'
        $npmLog = Invoke-LoggedFixture $missingNpm
        Assert-Check ($npmLog.Text -match '已有可用 Node.js，但缺少 npm 安装工具' -and $npmLog.Text -notmatch '未找到符合项目版本要求的 Node.js') '已有 Node 缺 npm 时说明补装原因，不误报缺 Node'
        Assert-Check (Test-Path -LiteralPath (Join-Path $missingNpm '.runtime/frontend-dependencies.json')) '缺 npm 补齐工具后实际安装并记录健康状态'
        $downloadCount = $global:EnsureFrontendDownloadCalls.Count
        $npmCalls = Get-NpmCalls $missingNpm
        $repeatNpmLog = Invoke-LoggedFixture $missingNpm
        Assert-Check ($global:EnsureFrontendDownloadCalls.Count -eq $downloadCount -and (Get-NpmCalls $missingNpm) -eq $npmCalls -and $repeatNpmLog.Text -match '无需重复安装') '补齐 npm 后再次启动不下载、不重装'
        $env:PATH = Join-Path $env:SystemRoot 'System32'
        $global:EnsureFrontendCorrupt = $true
        $corrupted = New-Fixture '错误 SHA 拒绝执行' -Installed
        Expect-Failure $corrupted 'SHA-256.*不一致' '官方清单与实际 ZIP 不一致时拒绝解压执行'
        Assert-Check (-not (Test-Path -LiteralPath (Join-Path $corrupted '.runtime/runtimes/node/node.exe'))) '错误 ZIP 没有安装可执行文件'
    } else {
        Write-Host 'SKIP: 未提供 OfficialNodeArchive，未运行 Node ZIP 解压与损坏校验分支。'
    }
    Write-Host ("Frontend environment helper: $passed passed, 0 failed; fixture: $testRoot")
} finally {
    $env:PATH = $previousPath
    $env:USERPROFILE = $previousProfile
    Remove-Item -LiteralPath Function:\Invoke-WebRequest -ErrorAction SilentlyContinue
    if ($existingDownloadFunction) { Set-Item -LiteralPath Function:\Invoke-WebRequest -Value $existingDownloadFunction.ScriptBlock }
    Remove-Variable EnsureFrontendDownloadCalls, EnsureFrontendArchive, EnsureFrontendHash, EnsureFrontendCorrupt -Scope Global -ErrorAction SilentlyContinue
}
