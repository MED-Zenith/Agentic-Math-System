<#
.SYNOPSIS
    24/7 Watchdog Launcher for REINMANN P vs NP Frontier V5 (--v5-preset).
    Launches 3-front super-polynomial architecture (Williams CAPP/#SAT, MCSP/Magnification,
    Algebraic VP vs VNP & Z-PIT) with Lean 4.34.1 + Mathlib in isolated reports\frontier_v5_pvsnp.
#>
param(
    [int]$Workers = 4,
    [double]$StaggerSeconds = 3.0,
    [int]$StalenessMinutes = 35,
    [int]$MaxRestarts = 0,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$RunnerScript = Join-Path $RepoRoot "scripts\run_p_vs_np_frontier_research.py"
$V5ReportsDir = Join-Path $RepoRoot "reports\frontier_v5_pvsnp"
$HeartbeatFile = Join-Path $V5ReportsDir "heartbeat_frontier.txt"
$WatchdogLog = Join-Path $V5ReportsDir "watchdog_v5_24x7.log"

if (-not (Test-Path $PythonExe)) {
    throw "Python venv interpreter not found: $PythonExe"
}
if (-not (Test-Path $RunnerScript)) {
    throw "Frontier runner script not found: $RunnerScript"
}

New-Item -ItemType Directory -Force -Path $V5ReportsDir | Out-Null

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
    "--v5-preset",
    "--duration", "0",
    "--workers", "$Workers",
    "--stagger-s", "$StaggerSeconds"
)

if ($DryRun) {
    Write-WatchdogLog ("DRY RUN command: `"{0}`" {1}" -f $PythonExe, ($ArgList -join " "))
    exit 0
}

$backoffSec = 10
$restarts = 0

while ($true) {
    if ($MaxRestarts -gt 0 -and $restarts -ge $MaxRestarts) {
        Write-WatchdogLog "Reached MaxRestarts=$MaxRestarts; stopping V5 watchdog."
        break
    }

    $launchTime = Get-Date
    Write-WatchdogLog "Launching V5 worker (restart=#$restarts, workers=$Workers, stagger=${StaggerSeconds}s)..."
    $proc = Start-Process -FilePath $PythonExe -ArgumentList $ArgList -WorkingDirectory $RepoRoot -PassThru -NoNewWindow

    Write-WatchdogLog "Started V5 child PID=$($proc.Id) (isolated in $V5ReportsDir)."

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
    Write-WatchdogLog ("V5 child PID={0} exited with code={1} after {2:N1}s." -f $proc.Id, $exitCode, $uptimeSec)

    if ($uptimeSec -ge 300) {
        $backoffSec = 10
    } else {
        $backoffSec = [Math]::Min(300, $backoffSec * 2)
    }

    $restarts += 1
    Write-WatchdogLog "Sleeping ${backoffSec}s before restart..."
    Start-Sleep -Seconds $backoffSec
}
