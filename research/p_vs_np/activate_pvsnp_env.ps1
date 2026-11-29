# PowerShell Environment Activator for REINMANN P vs NP Research
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path

$env:ELAN_HOME = "F:\elan"
$env:MATHLIB_DIR = "F:\mathlib4"
$env:REINMANN_DEFAULT_SLOT = "or-ernie-5.5-flash-free"
$env:PYTHONUTF8 = "1"

if (Test-Path "F:\elan\bin") {
    $elanBin = "F:\elan\bin"
    if (($env:Path -split ";") -notcontains $elanBin) {
        $env:Path = "$elanBin;$env:Path"
    }
}

$venvActivate = Join-Path $RepoRoot ".venv\Scripts\Activate.ps1"
if (Test-Path $venvActivate) {
    . $venvActivate
}

Write-Host "REINMANN P vs NP ortam etkin:" -ForegroundColor Cyan
Write-Host "  RepoRoot              : $RepoRoot"
Write-Host "  ELAN_HOME             : $env:ELAN_HOME"
Write-Host "  MATHLIB_DIR           : $env:MATHLIB_DIR"
Write-Host "  REINMANN_DEFAULT_SLOT : $env:REINMANN_DEFAULT_SLOT"
Write-Host "Hizli dogrulama icin: .\.venv\Scripts\python.exe -m reinmann pvsnp-env" -ForegroundColor Green
