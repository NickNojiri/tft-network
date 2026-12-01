# Full Riot pull for both pools: lower ranks (data/lower) and Master+ (data). Every step is cached, so when the
# dev key expires (403), put a new key in .env and run this again; it picks up where it stopped.
# Usage, from the repo root:  powershell -ExecutionPolicy Bypass -File scripts\full_pull.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".venv\Scripts\python.exe"
New-Item -ItemType Directory -Force out | Out-Null
$log = "out\full_pull.log"

function Step([string]$name, [string]$data, [string]$out, [string]$cmd) {
    $env:TFTNET_DATA = $data
    $env:TFTNET_OUT = $out
    "$(Get-Date -Format s)  START $name" | Add-Content $log
    cmd /c "$py -m tftnet $cmd >> $log 2>&1"
    $code = $LASTEXITCODE
    "$(Get-Date -Format s)  END $name (exit $code)" | Add-Content $log
    if ($code -ne 0) { throw "$name failed (exit $code). If the log shows 401/403, renew the key in .env and rerun." }
}

$lowerSeeded = Test-Path "data\lower\raw\seed_latest.json"
if (-not $lowerSeeded -or -not (Select-String -Path "data\lower\raw\seed_latest.json" -Pattern "EMERALD" -Quiet)) {
    Step "lower seed" "data\lower" "out\lower" "collect seed --tiers silver,gold,platinum,emerald,diamond --divisions II"
}
Step "lower ids"      "data\lower" "out\lower" "collect ids"
Step "master+ ids"    "data"       "out"       "collect ids"
# --limit counts new downloads, so top the lower pool up to 8,000 games instead of adding 8,000 each rerun.
$lowerHave = @(Get-ChildItem "data\lower\raw\matches" -File -ErrorAction SilentlyContinue).Count
if ($lowerHave -lt 8000) {
    Step "lower matches"  "data\lower" "out\lower" "collect matches --limit $(8000 - $lowerHave)"
}
Step "master+ matches" "data"      "out"       "collect matches"
Step "lower parse"    "data\lower" "out\lower" "parse"
Step "master+ parse"  "data"       "out"       "parse"
"$(Get-Date -Format s)  ALL DONE" | Add-Content $log
