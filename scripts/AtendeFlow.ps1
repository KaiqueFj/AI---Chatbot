[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('Open', 'Tab', 'Start', 'Resume')]
    [string]$Action = 'Open',
    [ValidateSet('00', '01', '02', '03', '04', '05')]
    [string]$Workstream,
    [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9._-]*$')]
    [string]$Session,
    [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9._:/-]*$')]
    [string]$Model,
    [ValidateSet('minimal', 'low', 'medium', 'high', 'xhigh')]
    [string]$Effort,
    [string]$Checkout = (Split-Path -Parent $PSScriptRoot),
    [switch]$Preview
)

$ErrorActionPreference = 'Stop'
$workstreams = [ordered]@{
    '00' = 'Project Control'
    '01' = 'WhatsApp Integration'
    '02' = 'Conversation Reliability'
    '03' = 'Testing and Quality'
    '04' = 'Security'
    '05' = 'Deployment Readiness'
}

if (-not $Preview -and ($env:CODEX_THREAD_ID -or $env:CODEX_SESSION_ID -or $env:CODEX_CI -or $env:CODEX_TOOL_CALL_ID)) {
    throw 'Run the launcher from a standalone Windows Terminal PowerShell prompt. Use -Preview inside Codex.'
}
if ($Action -ne 'Open' -and -not $Workstream) {
    throw "$Action requires -Workstream."
}
if (($Action -eq 'Resume') -ne [bool]$Session) {
    throw 'Supply -Session only for Resume. Use the exact session ID or a name with no spaces.'
}

$checkoutPath = (Resolve-Path -LiteralPath $Checkout).ProviderPath
$gitPaths = @(git -C $checkoutPath rev-parse --show-toplevel --absolute-git-dir)
if ($LASTEXITCODE -ne 0 -or $gitPaths.Count -ne 2) {
    throw 'Select an AtendeFlow Git checkout.'
}
$root = [IO.Path]::GetFullPath($gitPaths[0])
$context = 'AGENTS.md'
if (-not (Test-Path -LiteralPath (Join-Path $root $context) -PathType Leaf)) {
    throw "Workspace docs are missing in $root. See docs/LOCAL_DEVELOPMENT.md for worktree setup."
}

if ($Action -eq 'Open') {
    if ($root.Contains(';') -or $PSCommandPath.Contains(';')) {
        throw 'Windows Terminal separates commands at semicolons. Use a checkout and launcher path without semicolons.'
    }
    $shell = (Get-Process -Id $PID).Path
    $tabs = foreach ($id in $workstreams.Keys) {
        # Start-Process takes a Windows command line. Quote paths and titles explicitly.
        'new-tab -d "{0}" --title "{1} - {2}" --suppressApplicationTitle "{3}" -NoProfile -NoExit -File "{4}" Tab -Workstream {1} -Checkout "{0}"' -f
            $root, $id, $workstreams[$id], $shell, $PSCommandPath
    }
    $terminalArguments = '--window new ' + ($tabs -join ' ; ')
    if ($Preview) {
        [pscustomobject]@{ Executable = 'wt.exe'; CommandLine = $terminalArguments }
        return
    }
    $terminal = Get-Command wt.exe -CommandType Application
    Start-Process -FilePath $terminal.Source -ArgumentList $terminalArguments
    return
}

$brief = 'docs/workspace/WORKSTREAMS.md'
$handoff = 'docs/workspace/HANDOFF.md'
foreach ($file in @($brief, $handoff)) {
    if (-not (Test-Path -LiteralPath (Join-Path $root $file) -PathType Leaf)) {
        throw "Missing workspace file $file in $root."
    }
}

if ($Action -eq 'Tab') {
    $launcherLiteral = "'" + $PSCommandPath.Replace("'", "''") + "'"
    $checkoutLiteral = "'" + $root.Replace("'", "''") + "'"
    Write-Host "$Workstream - $($workstreams[$Workstream])"
    Write-Host "Start   & $launcherLiteral Start -Workstream $Workstream -Checkout $checkoutLiteral"
    Write-Host "Resume  & $launcherLiteral Resume -Workstream $Workstream -Checkout $checkoutLiteral -Session YOUR_SESSION_ID"
    Write-Host 'Optional flags  -Model MODEL -Effort low'
    return
}

$cliArguments = @()
if ($Action -eq 'Resume') { $cliArguments += @('resume', $Session) }
$cliArguments += @('--cd', $root)
if ($Model) { $cliArguments += @('--model', $Model) }
if ($Effort) { $cliArguments += @('--config', "model_reasoning_effort=$($Effort.ToLowerInvariant())") }
$bootstrap = "Read $context and section $Workstream of $brief. For a handoff, read section $Workstream of $handoff. My task is ..."

if ($Preview) {
    [pscustomobject]@{ Executable = 'codex'; Arguments = $cliArguments; Bootstrap = $bootstrap }
    return
}

# Git supplies the per-worktree directory, so different worktrees have different locks.
$gitDir = [IO.Path]::GetFullPath($gitPaths[1])
$sha = [Security.Cryptography.SHA256]::Create()
try {
    $lockKey = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($gitDir.ToUpperInvariant())))
} finally {
    $sha.Dispose()
}
$checkoutLock = [Threading.Mutex]::new($false, "Local\AtendeFlow-$lockKey")
$acquired = $false
try {
    try {
        $acquired = $checkoutLock.WaitOne(0)
    } catch [Threading.AbandonedMutexException] {
        $acquired = $true
    }
    if (-not $acquired) {
        throw "A workspace session is already using $root. Exit it first or use a separate Git worktree."
    }
    if ($Action -eq 'Start') {
        Write-Host 'For your first message, adapt this text to the task you chose:'
        Write-Host $bootstrap
    }
    Push-Location -LiteralPath $root
    try {
        & codex @cliArguments
        if ($LASTEXITCODE -ne 0) { throw "Codex exited with code $LASTEXITCODE." }
    } finally {
        Pop-Location
    }
} finally {
    if ($acquired) { $checkoutLock.ReleaseMutex() }
    $checkoutLock.Dispose()
}
