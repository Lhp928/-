[CmdletBinding()]
param([string]$ProjectRoot = '')

$ErrorActionPreference = 'Stop'
if (-not $ProjectRoot) { $ProjectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }
$project = (Resolve-Path -LiteralPath $ProjectRoot).Path
. (Join-Path $project 'scripts/ensure-environment.ps1') -ProjectRoot $project
$temporary = Join-Path $project ('.runtime/verification/backend-selftests-' + [guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($temporary)
$passed = 0

function New-SyntheticBackend {
    param([string]$Name)
    $root = Join-Path $temporary $Name
    foreach ($folder in @('backend/app', 'backend/src/buycare', 'backend/.venv/Scripts')) {
        [void][IO.Directory]::CreateDirectory((Join-Path $root $folder))
    }
    foreach ($file in @('backend/app/main.py', 'backend/src/buycare/__init__.py', 'backend/.venv/Scripts/python.exe')) {
        [IO.File]::WriteAllText((Join-Path $root $file), '')
    }
    [IO.File]::WriteAllText((Join-Path $root 'backend/requirements.txt'), "fastapi>=0.110`n")
    [IO.File]::WriteAllText((Join-Path $root 'backend/pyproject.toml'), "[project]`nname='synthetic'`nversion='0.0.1'`n")
    [IO.File]::WriteAllText((Join-Path $root 'backend/.env'), 'synthetic-configuration-must-remain-unchanged')
    Initialize-AcEnvironment $root
    return $root
}

try {
    & {
        $root = New-SyntheticBackend 'checksum 中文'
        function Get-AcExistingUv { return $null }
        function Save-AcOfficialDownload {
            param($Uri, $Destination)
            [IO.File]::WriteAllBytes($Destination, [byte[]]@(1, 2, 3))
        }
        $rejected = $false
        try { $null = Install-AcUv } catch { $rejected = $_.Exception.Message -match '校验失败' }
        if (-not $rejected) { throw 'Invalid uv checksum was accepted' }
        if (Test-Path -LiteralPath (Join-Path $root '.runtime/tools/uv/uv.exe')) { throw 'Unverified uv executable was extracted' }
        Write-Host 'PASS 1: invalid official-tool checksum rejected before extraction/execution'
    }
    $passed++

    & {
        $root = New-SyntheticBackend 'manifest changed'
        $script:installArguments = New-Object 'System.Collections.Generic.List[object]'
        function Get-AcPythonInfo { param($Executable); return [pscustomobject]@{ prefix=(Join-Path $script:AcBackend '.venv') } }
        function Invoke-AcNative { return [pscustomobject]@{ ExitCode=0; Output=''; Error='' } }
        function Test-AcBackend { return $true }
        function Invoke-AcInstallCommand { param($Executable, $Arguments, $Stage, $Environment); $script:installArguments.Add(@($Arguments)) }
        $privateFile = Join-Path $root 'backend/.env'
        $privateHash = Get-AcSha256File $privateFile
        $null = Ensure-AcBackend
        $null = Ensure-AcBackend
        if ($script:installArguments.Count -ne 0) { throw 'Healthy first/second check reinstalled dependencies' }
        [IO.File]::AppendAllText((Join-Path $root 'backend/requirements.txt'), '# changed manifest')
        $null = Ensure-AcBackend
        if ($script:installArguments.Count -ne 2) { throw 'Manifest change did not run requirements and editable installation' }
        if ($script:installArguments[0] -notcontains '-r' -or $script:installArguments[1] -notcontains '--no-deps' -or $script:installArguments[1] -notcontains '-e') {
            throw 'Unexpected dependency installation arguments'
        }
        $state = Get-Content -LiteralPath (Join-Path $root '.runtime/backend-environment.json') -Raw | ConvertFrom-Json
        if ($state.RequirementsSha256 -ne (Get-AcSha256File (Join-Path $root 'backend/requirements.txt'))) { throw 'Successful manifest state was not updated' }
        if ($privateHash -ne (Get-AcSha256File $privateFile)) { throw 'Private configuration was changed' }
        Write-Host 'PASS 2: healthy adoption skips installation; changed manifest installs and records success'
    }
    $passed++

    & {
        $root = New-SyntheticBackend 'interrupted install'
        function Get-AcPythonInfo { param($Executable); return [pscustomobject]@{ prefix=(Join-Path $script:AcBackend '.venv') } }
        function Invoke-AcNative { return [pscustomobject]@{ ExitCode=0; Output=''; Error='' } }
        function Test-AcBackend { return $true }
        function Invoke-AcInstallCommand { throw 'synthetic interrupted install' }
        $privateFile = Join-Path $root 'backend/.env'
        $privateHash = Get-AcSha256File $privateFile
        $null = Ensure-AcBackend
        $stamp = Join-Path $root '.runtime/backend-environment.json'
        $before = [IO.File]::ReadAllText($stamp)
        [IO.File]::AppendAllText((Join-Path $root 'backend/requirements.txt'), '# changed before interruption')
        $failed = $false
        try { $null = Ensure-AcBackend } catch { $failed = $_.Exception.Message -eq 'synthetic interrupted install' }
        if (-not $failed) { throw 'Installation failure was not propagated' }
        if ([IO.File]::ReadAllText($stamp) -ne $before) { throw 'Failed installation marked new manifest successful' }
        if ($privateHash -ne (Get-AcSha256File $privateFile)) { throw 'Private configuration was changed after failure' }
        Write-Host 'PASS 3: interrupted install preserves prior state and private configuration'
    }
    $passed++
    [pscustomobject]@{ Passed=$passed; NetworkRequests=0; SyntheticDataOnly=$true }
} finally {
    $resolved = (Resolve-Path -LiteralPath $temporary).Path
    $expected = [IO.Path]::GetFullPath($temporary)
    if ($resolved -ne $expected -or -not $resolved.StartsWith($project + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Unexpected self-test cleanup path' }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
