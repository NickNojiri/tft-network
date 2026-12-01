# Master+ pull for the other servers, one routing lane per run. Riot rate-limits each routing region
# separately, so the lanes can run side by side (americas shares its limit with the NA pull, so run it after).
# Each server goes in its own folder, data\regions\<platform>, and is analyzed separately.
# Usage, from the repo root:  powershell -ExecutionPolicy Bypass -File scripts\region_pull.ps1 -Lane europe
# Cached like full_pull.ps1: after a key renewal, rerun the same command.
param([Parameter(Mandatory)][ValidateSet("americas", "europe", "asia", "sea")][string]$Lane)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".venv\Scripts\python.exe"
New-Item -ItemType Directory -Force out | Out-Null
$log = "out\region_pull_$Lane.log"
$platforms = @{
    americas = @("br1", "la1", "la2")          # na1 is the main pull
    europe   = @("euw1", "eun1", "tr1", "ru", "me1")
    asia     = @("kr", "jp1")
    sea      = @("oc1", "sg2", "tw2", "vn2")
}[$Lane]
$env:RIOT_REGION = $Lane

function Step([string]$plat, [string]$name, [string]$cmd) {
    $env:RIOT_PLATFORM = $plat
    $env:TFTNET_DATA = "data\regions\$plat"
    $env:TFTNET_OUT = "out\regions\$plat"
    "$(Get-Date -Format s)  START $plat $name" | Add-Content $log
    cmd /c "$py -m tftnet $cmd >> $log 2>&1"
    $code = $LASTEXITCODE
    "$(Get-Date -Format s)  END $plat $name (exit $code)" | Add-Content $log
    if ($code -ne 0 -and ((Get-Content $log -Tail 20 | Out-String) -match "\b40[13]\b")) {
        throw "$plat $name failed with 401/403. Renew the key in .env and rerun."
    }
    return $code
}

# 1. Seed and ids for every server in the lane (one request per player, quick next to matches).
$ok = @()
foreach ($p in $platforms) {
    if (-not (Test-Path "data\regions\$p\raw\seed_latest.json")) {
        if ((Step $p "seed" "collect seed") -ne 0) { "$p seed failed, skipping" | Add-Content $log; continue }
    }
    if ((Step $p "ids" "collect ids") -ne 0) { "$p ids failed, skipping" | Add-Content $log; continue }
    $ok += $p
}
# 2. Matches in rounds so every server gets games before the key runs out, then the rest.
foreach ($limit in @(5000, 20000, $null)) {
    foreach ($p in $ok) {
        $cmd = if ($limit) { "collect matches --limit $limit" } else { "collect matches" }
        Step $p "matches ($cmd)" $cmd | Out-Null
    }
}
foreach ($p in $ok) { Step $p "parse" "parse" | Out-Null }
"$(Get-Date -Format s)  ALL DONE" | Add-Content $log
