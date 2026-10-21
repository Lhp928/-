param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectRoot
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

function Get-FrontendFileSha256 {
    param([string]$Path)
    $algorithm = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead($Path)
    try { return [BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '') }
    finally { $stream.Dispose(); $algorithm.Dispose() }
}

function Get-FrontendInstallManifestSha256 {
    param($Manifest)
    # Verification/dev commands do not change npm's installed environment.
    # Keep install inputs and lifecycle hooks in the signature instead.
    $inputs = [ordered]@{}
    foreach ($name in @('name', 'version', 'dependencies', 'devDependencies', 'optionalDependencies', 'peerDependencies', 'peerDependenciesMeta', 'overrides', 'workspaces', 'packageManager', 'engines', 'os', 'cpu', 'libc', 'config')) {
        if ($Manifest.PSObject.Properties[$name]) { $inputs[$name] = $Manifest.$name }
    }
    $hooks = [ordered]@{}
    if ($Manifest.PSObject.Properties['scripts']) {
        foreach ($name in @('preinstall', 'install', 'postinstall', 'prepublish', 'preprepare', 'prepare', 'postprepare')) {
            if ($Manifest.scripts.PSObject.Properties[$name]) { $hooks[$name] = $Manifest.scripts.$name }
        }
    }
    $inputs['installScripts'] = $hooks
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes(($inputs | ConvertTo-Json -Depth 40 -Compress))
        return [BitConverter]::ToString($algorithm.ComputeHash($bytes)).Replace('-', '')
    } finally { $algorithm.Dispose() }
}

# Windows PowerShell 5.1 has no ProcessStartInfo.ArgumentList.
function ConvertTo-FrontendArgument {
    param([string]$Value)
    return '"' + (($Value -replace '(\\*)"', '$1$1\"') -replace '(\\+)$', '$1$1') + '"'
}

function Invoke-FrontendProcess {
    param([string]$Executable, [string[]]$Arguments, [string]$Directory, [int]$TimeoutSeconds = 30, [hashtable]$Environment = @{})
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $Executable
    $start.Arguments = (($Arguments | ForEach-Object { ConvertTo-FrontendArgument $_ }) -join ' ')
    $start.WorkingDirectory = $Directory
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.StandardOutputEncoding = New-Object System.Text.UTF8Encoding($false)
    $start.StandardErrorEncoding = New-Object System.Text.UTF8Encoding($false)
    foreach ($name in $Environment.Keys) { $start.EnvironmentVariables[$name] = [string]$Environment[$name] }
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $start
    try {
        $process.Start() | Out-Null
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit($TimeoutSeconds * 1000)) {
            $process.Kill()
            throw "前端环境命令等待超过 $TimeoutSeconds 秒，请检查网络后重新启动。"
        }
        $process.WaitForExit()
        return [PSCustomObject]@{ ExitCode = $process.ExitCode; Output = $stdout.Result; Error = $stderr.Result }
    } finally { $process.Dispose() }
}

function Test-FrontendEngine {
    param([string]$Version, [string]$Engine)
    if ($Version -notmatch '^v?(\d+\.\d+\.\d+)$') { return $false }
    $actual = [version]$Matches[1]
    foreach ($range in ($Engine -split '\|\|')) {
        $range = $range.Trim()
        if ($range -notmatch '^(\^|>=)(\d+)\.(\d+)\.(\d+)$') { throw "启动脚本不支持 package.json 中的 Node 范围：$Engine" }
        $operator = $Matches[1]
        $minimum = [version]($Matches[2] + '.' + $Matches[3] + '.' + $Matches[4])
        if ($operator -eq '>=' -and $actual -ge $minimum) { return $true }
        if ($operator -eq '^') {
            $upper = if ($minimum.Major -gt 0) { [version](($minimum.Major + 1).ToString() + '.0.0') }
            elseif ($minimum.Minor -gt 0) { [version]('0.' + ($minimum.Minor + 1) + '.0') }
            else { [version]('0.0.' + ($minimum.Build + 1)) }
            if ($actual -ge $minimum -and $actual -lt $upper) { return $true }
        }
    }
    return $false
}

function Get-FrontendNodeInfo {
    param([string]$Executable)
    if (-not (Test-Path -LiteralPath $Executable -PathType Leaf)) { return $null }
    try {
        $result = Invoke-FrontendProcess $Executable @('-p', 'JSON.stringify({version:process.version,arch:process.arch,platform:process.platform,abi:process.versions.modules})') $script:FrontendDirectory
        if ($result.ExitCode -ne 0) { return $null }
        $info = $result.Output | ConvertFrom-Json
        if ($info.platform -ne 'win32' -or -not (Test-FrontendEngine $info.version $script:NodeEngine)) { return $null }
        return [PSCustomObject]@{ Exe = [IO.Path]::GetFullPath($Executable); Version = $info.version; Arch = $info.arch; Platform = $info.platform; Abi = $info.abi }
    } catch { return $null }
}

function Assert-FrontendManagedPath {
    param([string]$Path)
    $full = [IO.Path]::GetFullPath($Path)
    $prefix = $script:RuntimeDirectory.TrimEnd('\') + '\'
    if (-not $full.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) { throw "拒绝操作运行目录以外的路径：$full" }
    $current = $full
    while ($current -and $current.StartsWith($script:RuntimeDirectory, [StringComparison]::OrdinalIgnoreCase)) {
        if (Test-Path -LiteralPath $current) {
            if (((Get-Item -LiteralPath $current -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw "运行目录不支持目录链接：$current" }
        }
        $current = Split-Path -Parent $current
    }
}

function Receive-FrontendFile {
    param([string]$Url, [string]$Destination)
    if (-not $Url.StartsWith('https://nodejs.org/', [StringComparison]::Ordinal)) { throw '只允许从 Node.js 官方 HTTPS 地址下载运行环境。' }
    Assert-FrontendManagedPath $Destination
    $previousTls = [Net.ServicePointManager]::SecurityProtocol
    $previousProgress = $ProgressPreference
    try {
        # Legacy Windows PowerShell progress redraws can interfere with CJK
        # status text. Keep installation messages as complete console lines.
        $ProgressPreference = 'SilentlyContinue'
        [Net.ServicePointManager]::SecurityProtocol = $previousTls -bor [Net.SecurityProtocolType]::Tls12
        try {
            Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Destination -TimeoutSec 120 -ErrorAction Stop
            return
        } catch {
            # Some locked down Windows accounts cannot use Schannel. An already
            # verified Node can download with its default certificate validation.
            if (-not $script:DownloadNodeExe) { throw }
            $downloadCode = @'
const fs = require('node:fs');
const { Readable } = require('node:stream');
const { pipeline } = require('node:stream/promises');
(async () => {
  const response = await fetch(process.argv[1], { signal: AbortSignal.timeout(120000) });
  if (!response.ok || new URL(response.url).origin !== 'https://nodejs.org') throw new Error('Official Node download failed: ' + response.status);
  await pipeline(Readable.fromWeb(response.body), fs.createWriteStream(process.argv[2]));
})().catch(error => { console.error(error.message); process.exitCode = 1; });
'@
            $download = Invoke-FrontendProcess $script:DownloadNodeExe @('-e', $downloadCode, $Url, $Destination) $script:FrontendDirectory 150
            if ($download.ExitCode -ne 0) { throw $download.Error.Trim() }
        }
    } catch { throw "无法下载官方前端环境（$Url）：$($_.Exception.Message)" }
    finally { [Net.ServicePointManager]::SecurityProtocol = $previousTls; $ProgressPreference = $previousProgress }
}

function Install-FrontendNode {
    $architecture = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64' -or $env:PROCESSOR_ARCHITEW6432 -eq 'ARM64') { 'arm64' } else { 'x64' }
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'Node 24 需要 64 位 Windows。' }
    $downloads = Join-Path $script:RuntimeDirectory 'downloads'
    $nodeRoot = Join-Path $script:RuntimeDirectory 'runtimes/node'
    foreach ($directory in @($downloads, $nodeRoot)) { Assert-FrontendManagedPath $directory; [IO.Directory]::CreateDirectory($directory) | Out-Null }
    $manifestPath = Join-Path $downloads ('node-shasums-' + [guid]::NewGuid().ToString('N') + '.txt')
    $stage = Join-Path $nodeRoot ('stage-' + [guid]::NewGuid().ToString('N'))
    try {
        [Console]::WriteLine('正在检查 Node.js 官方 Node 24 下载及 SHA-256 校验信息…')
        Receive-FrontendFile 'https://nodejs.org/dist/latest-v24.x/SHASUMS256.txt' $manifestPath
        $archiveName = $null
        $expectedHash = $null
        foreach ($line in [IO.File]::ReadAllLines($manifestPath)) {
            if ($line -match ('^([a-fA-F0-9]{64})\s+(node-v(24\.\d+\.\d+)-win-' + $architecture + '\.zip)\s*$')) {
                $expectedHash = $Matches[1]
                $archiveName = $Matches[2]
                $releaseVersion = $Matches[3]
                break
            }
        }
        if (-not $archiveName -or -not (Test-FrontendEngine $releaseVersion $script:NodeEngine)) { throw '官方校验文件中没有符合项目版本要求的 Node 24 Windows ZIP。' }
        $archivePath = Join-Path $downloads $archiveName
        if ((Test-Path -LiteralPath $archivePath -PathType Leaf) -and (Get-FrontendFileSha256 $archivePath) -ne $expectedHash) {
            Assert-FrontendManagedPath $archivePath
            Remove-Item -LiteralPath $archivePath -Force
        }
        if (-not (Test-Path -LiteralPath $archivePath -PathType Leaf)) {
            [Console]::WriteLine("正在下载 $archiveName，补齐项目内的 Node/npm 工具…")
            Receive-FrontendFile ('https://nodejs.org/dist/v' + $releaseVersion + '/' + $archiveName) $archivePath
        }
        if ((Get-FrontendFileSha256 $archivePath) -ne $expectedHash) {
            Assert-FrontendManagedPath $archivePath
            Remove-Item -LiteralPath $archivePath -Force
            throw 'Node ZIP 的 SHA-256 与官方 SHASUMS256 不一致，已拒绝解压执行。'
        }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = [IO.Compression.ZipFile]::OpenRead($archivePath)
        try {
            foreach ($entry in $zip.Entries) {
                if ($entry.FullName -match '(^[/\\]|^[A-Za-z]:|(^|[/\\])\.\.([/\\]|$))') { throw '官方 ZIP 包含不安全路径，已拒绝解压。' }
            }
        } finally { $zip.Dispose() }
        Assert-FrontendManagedPath $stage
        Expand-Archive -LiteralPath $archivePath -DestinationPath $stage -Force
        $folderName = $archiveName.Substring(0, $archiveName.Length - 4)
        $expanded = Join-Path $stage $folderName
        $installedNode = Get-FrontendNodeInfo (Join-Path $expanded 'node.exe')
        if (-not $installedNode -or -not (Test-Path -LiteralPath (Join-Path $expanded 'node_modules/npm/bin/npm-cli.js') -PathType Leaf)) { throw 'Node 官方 ZIP 解压后未通过 Node/npm 完整性检查。' }
        $target = Join-Path $nodeRoot $folderName
        Assert-FrontendManagedPath $target
        if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Recurse -Force }
        Assert-FrontendManagedPath $expanded
        Move-Item -LiteralPath $expanded -Destination $target
        return (Get-FrontendNodeInfo (Join-Path $target 'node.exe'))
    } finally {
        foreach ($temporary in @($manifestPath, $stage)) {
            if (Test-Path -LiteralPath $temporary) { Assert-FrontendManagedPath $temporary; Remove-Item -LiteralPath $temporary -Recurse -Force }
        }
    }
}

function Test-FrontendDependencies {
    param([string]$NodeExe)
    $check = @'
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
try {
  const root = process.argv[1];
  const manifest = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'));
  const resolve = createRequire(path.join(root, 'package.json')).resolve;
  const modules = path.join(root, 'node_modules');
  if (!fs.statSync(modules).isDirectory()) throw new Error('node_modules missing');
  const lock = JSON.parse(fs.readFileSync(path.join(root, 'package-lock.json'), 'utf8'));
  const installedLock = JSON.parse(fs.readFileSync(path.join(modules, '.package-lock.json'), 'utf8'));
  if (!lock.packages || !installedLock.packages) throw new Error('Dependency lock snapshot missing');
  for (const section of ['dependencies', 'devDependencies']) {
    const declared = manifest[section] || {};
    const locked = lock.packages['']?.[section] || {};
    if (Object.keys(declared).length !== Object.keys(locked).length || Object.keys(declared).some(name => declared[name] !== locked[name])) throw new Error('Manifest differs from lock');
  }
  for (const [location, installed] of Object.entries(installedLock.packages)) {
    if (!location.startsWith('node_modules/') || location.split('/').includes('..')) throw new Error('Invalid installed lock path');
    const expected = lock.packages[location];
    if (!expected || ['version', 'integrity', 'resolved'].some(key => installed[key] !== expected[key])) throw new Error('Installed dependency differs from lock: ' + location);
    const actual = JSON.parse(fs.readFileSync(path.join(root, location, 'package.json'), 'utf8'));
    if (actual.version !== expected.version) throw new Error('Installed dependency version differs: ' + location);
  }
  for (const name of Object.keys({ ...manifest.dependencies, ...manifest.devDependencies })) {
    if (!/^(?:@[^/\\]+\/)?[^/\\]+$/.test(name)) throw new Error('Invalid package name');
    const directory = path.join(modules, name);
    const installed = JSON.parse(fs.readFileSync(path.join(directory, 'package.json'), 'utf8'));
    if (installed.name !== name) throw new Error('Package mismatch: ' + name);
    const bins = typeof installed.bin === 'string' ? [installed.bin] : Object.values(installed.bin || {});
    for (const bin of bins) if (!fs.statSync(path.join(directory, bin)).isFile()) throw new Error('Tool missing: ' + name);
    if (!name.startsWith('@types/') && !['@tsconfig/node24', '@vue/tsconfig', 'vue-tsc'].includes(name)) {
      if (!fs.statSync(resolve(name)).isFile()) throw new Error('Entry missing: ' + name);
    }
  }
  if (manifest.devDependencies?.vite) {
    const { spawnSync } = require('node:child_process');
    const result = spawnSync(process.execPath, [path.join(modules, 'vite/bin/vite.js'), '--version'], { encoding: 'utf8', timeout: 15000, windowsHide: true });
    if (result.status !== 0) throw new Error('Vite build dependencies unavailable: ' + (result.stderr || result.error || ''));
  }
} catch (error) { console.error(error.message); process.exitCode = 1; }
'@
    $result = Invoke-FrontendProcess $NodeExe @('-e', $check, $script:FrontendDirectory) $script:FrontendDirectory
    return ($result.ExitCode -eq 0)
}

function Get-FrontendNpm {
    param([string]$NodeExe)
    $candidate = Join-Path (Split-Path -Parent $NodeExe) 'node_modules/npm/bin/npm-cli.js'
    if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { return $null }
    $probe = Invoke-FrontendProcess $NodeExe @($candidate, '--version') $script:FrontendDirectory
    if ($probe.ExitCode -eq 0 -and $probe.Output.Trim() -match '^\d+\.\d+\.\d+$') { return $candidate }
    return $null
}

if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) { throw '此启动脚本需要 Windows PowerShell 5.1 或 Windows 上的 PowerShell。' }
$ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$script:FrontendDirectory = Join-Path $ProjectRoot 'frontend'
$packagePath = Join-Path $script:FrontendDirectory 'package.json'
$lockPath = Join-Path $script:FrontendDirectory 'package-lock.json'
if (-not (Test-Path -LiteralPath $packagePath -PathType Leaf) -or -not (Test-Path -LiteralPath $lockPath -PathType Leaf)) { throw '项目 frontend 中缺少 package.json 或 package-lock.json。' }
$manifest = Get-Content -LiteralPath $packagePath -Raw -Encoding UTF8 | ConvertFrom-Json
$script:NodeEngine = [string]$manifest.engines.node
$script:RuntimeDirectory = Join-Path $ProjectRoot '.runtime'
$script:DownloadNodeExe = $null
[IO.Directory]::CreateDirectory($script:RuntimeDirectory) | Out-Null
$lockFile = Join-Path $script:RuntimeDirectory 'frontend-install.lock'
Assert-FrontendManagedPath $lockFile
$installLock = $null
$lockDeadline = [DateTime]::UtcNow.AddMinutes(15)
while (-not $installLock) {
    try { $installLock = [IO.File]::Open($lockFile, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None) }
    catch [IO.IOException] {
        if ([DateTime]::UtcNow -gt $lockDeadline) { throw '其他前端环境检查长时间未结束，请稍后重试。' }
        [Console]::WriteLine('正在等待另一个前端环境检查完成…')
        Start-Sleep -Seconds 2
    }
}
try {
    $candidates = New-Object 'System.Collections.Generic.List[string]'
    foreach ($command in @(Get-Command node.exe -CommandType Application -All -ErrorAction SilentlyContinue)) { $candidates.Add($command.Source) }
    $managedNodes = Join-Path $script:RuntimeDirectory 'runtimes/node'
    if (Test-Path -LiteralPath $managedNodes -PathType Container) {
        foreach ($folder in @(Get-ChildItem -LiteralPath $managedNodes -Directory -Filter 'node-v*-win-*' | Sort-Object Name -Descending)) { $candidates.Add((Join-Path $folder.FullName 'node.exe')) }
    }
    if ($env:USERPROFILE) { $candidates.Add((Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe')) }
    $node = $null
    foreach ($candidate in @($candidates | Select-Object -Unique)) {
        $node = Get-FrontendNodeInfo $candidate
        if ($node) { $script:DownloadNodeExe = $node.Exe; break }
    }
    if (-not $node) {
        [Console]::WriteLine('未找到符合项目版本要求的 Node.js，正在补装项目内运行环境。')
        $node = Install-FrontendNode
        $script:DownloadNodeExe = $node.Exe
    }
    [Console]::WriteLine("前端运行环境：Node $($node.Version)")
    $packageHash = Get-FrontendFileSha256 $packagePath
    $lockHash = Get-FrontendFileSha256 $lockPath
    $stampPath = Join-Path $script:RuntimeDirectory 'frontend-dependencies.json'
    $stamp = $null
    if (Test-Path -LiteralPath $stampPath -PathType Leaf) {
        try { $stamp = Get-Content -LiteralPath $stampPath -Raw -Encoding UTF8 | ConvertFrom-Json } catch { $stamp = $null }
    }
    $expectedStamp = [ordered]@{ schema = 2; packageSha256 = $packageHash; installManifestSha256 = (Get-FrontendInstallManifestSha256 $manifest); lockSha256 = $lockHash; platform = $node.Platform; arch = $node.Arch; abi = $node.Abi }
    $stampMatches = $null -ne $stamp
    $installChanged = $false
    if ($stampMatches) {
        $stampSchema = if ($stamp.PSObject.Properties['schema']) { $stamp.schema } else { $null }
        foreach ($key in $expectedStamp.Keys) {
            if (-not $stamp.PSObject.Properties[$key] -or [string]$stamp.$key -ne [string]$expectedStamp[$key]) { $stampMatches = $false }
        }
        # Adopt a healthy v1 snapshot without reinstalling for a new check script.
        foreach ($key in @('lockSha256', 'platform', 'arch', 'abi')) {
            if (-not $stamp.PSObject.Properties[$key] -or [string]$stamp.$key -ne [string]$expectedStamp[$key]) { $installChanged = $true }
        }
        if ($stampSchema -notin @(1, 2)) { $installChanged = $true }
        if ($stampSchema -eq 2 -and (-not $stamp.PSObject.Properties['installManifestSha256'] -or $stamp.installManifestSha256 -ne $expectedStamp.installManifestSha256)) { $installChanged = $true }
        if ($stampSchema -eq 1 -and (-not $stamp.PSObject.Properties['packageSha256'] -or $stamp.packageSha256 -ne $packageHash) -and
            $manifest.PSObject.Properties['scripts'] -and @($manifest.scripts.PSObject.Properties | Where-Object { $_.Name -in @('preinstall', 'install', 'postinstall', 'prepublish', 'preprepare', 'prepare', 'postprepare') }).Count -gt 0) {
            $installChanged = $true
        }
    }
    $dependenciesHealthy = Test-FrontendDependencies $node.Exe
    if (-not $installChanged -and $dependenciesHealthy) {
        if (-not $stampMatches) {
            [IO.File]::WriteAllText($stampPath, ($expectedStamp | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))
        }
        [Console]::WriteLine('前端依赖检查通过，无需重复安装。')
    } else {
        if ($installChanged) { [Console]::WriteLine('前端依赖锁文件、安装配置或运行环境已更新，正在同步依赖…') }
        else { [Console]::WriteLine('前端依赖缺失或损坏，正在按锁文件修复…') }
        $npmCli = Get-FrontendNpm $node.Exe
        if (-not $npmCli) {
            $npmNode = $null
            foreach ($candidate in @($candidates | Select-Object -Unique)) {
                $available = Get-FrontendNodeInfo $candidate
                if ($available) { $npmCli = Get-FrontendNpm $available.Exe; if ($npmCli) { $npmNode = $available; break } }
            }
            if (-not $npmCli) {
                [Console]::WriteLine('已有可用 Node.js，但缺少 npm 安装工具；正在补装项目内 Node/npm，不会覆盖系统环境。')
                $npmNode = Install-FrontendNode
                $npmCli = Get-FrontendNpm $npmNode.Exe
            }
        }
        if (-not $npmCli) { throw '已下载的 Node 分发没有可用的 npm，无法安装前端依赖。' }
        if (Test-Path -LiteralPath $stampPath) { Assert-FrontendManagedPath $stampPath; Remove-Item -LiteralPath $stampPath -Force }
        $cacheDirectory = Join-Path $script:RuntimeDirectory 'npm-cache'
        Assert-FrontendManagedPath $cacheDirectory
        $npmEnvironment = @{ PATH = ((Split-Path -Parent $node.Exe) + ';' + $env:PATH); NODE_ENV = 'development'; NPM_CONFIG_UPDATE_NOTIFIER = 'false'; NPM_CONFIG_AUDIT = 'false'; NPM_CONFIG_FUND = 'false'; NPM_CONFIG_OMIT = '' }
        $install = Invoke-FrontendProcess $node.Exe @($npmCli, 'ci', '--include=dev', '--no-audit', '--no-fund', '--cache', $cacheDirectory) $script:FrontendDirectory 900 $npmEnvironment
        if ($install.Output.Trim()) { [Console]::WriteLine($install.Output.Trim()) }
        if ($install.Error.Trim()) { [Console]::WriteLine($install.Error.Trim()) }
        if ($install.ExitCode -ne 0) { throw "npm ci 失败（退出码 $($install.ExitCode)），请检查网络后重试。" }
        if ((Get-FrontendFileSha256 $packagePath) -ne $packageHash -or (Get-FrontendFileSha256 $lockPath) -ne $lockHash) { throw '安装期间前端清单或锁文件发生变化，未记录成功状态，请重新启动。' }
        if (-not (Test-FrontendDependencies $node.Exe)) { throw 'npm ci 后前端依赖仍未通过健康检查，未记录成功状态。' }
        $stampTemporary = Join-Path $script:RuntimeDirectory ('frontend-stamp-' + [guid]::NewGuid().ToString('N') + '.json')
        [IO.File]::WriteAllText($stampTemporary, ($expectedStamp | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))
        Assert-FrontendManagedPath $stampTemporary
        Move-Item -LiteralPath $stampTemporary -Destination $stampPath -Force
        [Console]::WriteLine('前端依赖安装及健康检查完成。')
    }
    [PSCustomObject]@{ NodeExe = $node.Exe }
} finally { $installLock.Dispose() }
