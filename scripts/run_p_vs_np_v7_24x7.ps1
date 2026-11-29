<#
.SYNOPSIS
    24/7 Watchdog Launcher for REINMANN V7 Zero-Escape Rooted P vs NP Engine.
    Isolated in reports\pvsnp_v7_focused and shares proofs\pvsnp_v6_lean.
    Halts cleanly WITHOUT restart when child exits with code 42 (BREAKTHROUGH_READY_FOR_HUMAN_AUDIT).
#>
param(
    [int]$Workers = 4,
    [double]$StaggerSeconds = 2.0,
    [int]$MaxLeanTurns = 5,
    [int]$StalenessMinutes = 40,
    [int]$MaxRestarts = 0,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$RunnerScript = Join-Path $RepoRoot "scripts\run_p_vs_np_v7_focused.py"
$V7ReportsDir = Join-Path $RepoRoot "reports\pvsnp_v7_focused"
$HeartbeatFile = Join-Path $V7ReportsDir "heartbeat_v7.txt"
$WatchdogLog = Join-Path $V7ReportsDir "watchdog_v7_24x7.log"

if (-not (Test-Path $PythonExe)) {
    throw "Python venv interpreter not found: $PythonExe"
}
if (-not (Test-Path $RunnerScript)) {
    throw "V7 focused runner script not found: $RunnerScript"
}

New-Item -ItemType Directory -Force -Path $V7ReportsDir | Out-Null

function Write-WatchdogLog {
    param([string]$Message)
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
    Write-Host $line
    Add-Content -Path $WatchdogLog -Value $line -Encoding UTF8
}

$Env:PYTHONUTF8 = "1"
$Env:REINMANN_MULTI_MODEL = "1"

$ArgList = @(
    $RunnerScript,
    "--duration", "0",
    "--workers", "$Workers",
    "--stagger-s", "$StaggerSeconds",
    "--max-lean-turns", "$MaxLeanTurns"
)

if ($DryRun) {
    Write-WatchdogLog ("DRY RUN command: `"{0}`" {1}" -f $PythonExe, ($ArgList -join " "))
    exit 0
}

$backoffSec = 10
$restarts = 0

while ($true) {
    if ($MaxRestarts -gt 0 -and $restarts -ge $MaxRestarts) {
        Write-WatchdogLog "Reached MaxRestarts=$MaxRestarts; stopping V7 watchdog."
        break
    }

    $launchTime = Get-Date
    Write-WatchdogLog "Launching V7 worker (restart=#$restarts, workers=$Workers, max_turns=$MaxLeanTurns)..."
    $proc = Start-Process -FilePath $PythonExe -ArgumentList $ArgList -WorkingDirectory $RepoRoot -PassThru -NoNewWindow
    Write-WatchdogLog "Started V7 child PID=$($proc.Id) (isolated in $V7ReportsDir)."

    while (-not $proc.HasExited) {
        Start-Sleep -Seconds 60
        $proc.Refresh()
        if ($proc.HasExited) {
            break
        }
        if (Test-Path $HeartbeatFile) {
            try {
                $hbTime = (Get-Item $HeartbeatFile).LastWriteTime
                $ageMin = ((Get-Date) - $hbTime).TotalMinutes
                if ($ageMin -gt $StalenessMinutes) {
                    Write-WatchdogLog ("STALE HEARTBEAT ({0:N1}m > {1}m) for child PID={2}; terminating process tree." -f $ageMin, $StalenessMinutes, $proc.Id)
                    & taskkill /PID $proc.Id /T /F 2>&1 | Out-Null
                    break
                }
            } catch {
                Write-WatchdogLog "Heartbeat check warning: $($_.Exception.Message)"
            }
        }
    }

    $proc.WaitForExit()
    $exitCode = $proc.ExitCode
    $uptimeSec = ((Get-Date) - $launchTime).TotalSeconds
    Write-WatchdogLog ("V7 child PID={0} exited with code={1} after {2:N1}s." -f $proc.Id, $exitCode, $uptimeSec)

    if ($exitCode -eq 42) {
        Write-WatchdogLog "BREAKTHROUGH CANDIDATE VERIFIED BY LEAN 4 KERNEL — HALTING FOR HUMAN AUDIT"
        exit 0
    }

    if ($uptimeSec -ge 300) {
        $backoffSec = 10
    } else {
        $backoffSec = [Math]::Min(300, $backoffSec * 2)
    }

    $restarts++
    Write-WatchdogLog "Sleeping ${backoffSec}s before restart #$restarts..."
    Start-Sleep -Seconds $backoffSec
}
