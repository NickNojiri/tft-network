# Nightly VOD run, started by Task Scheduler just after Gemini's daily quota resets (midnight Pacific).
# Extracts this streamer's cached-incomplete games; once every game is done it adds the next video from
# data/vods/catalog.csv and keeps going until Gemini rate-limits. Then check, review, export, commit, push.
# Only this streamer's two files are committed. Log: out/vod_nightly.log
param([string]$Streamer = "keane", [int]$IdleMin = 10, [int]$ReviewMin = 45, [double]$MaxHours = 20,
      [string]$Model = "gemini-3.5-flash-lite", [string[]]$PatchOrder = @("18.6", "18.5", "18.7", "18.4"))
Set-Location (Split-Path $PSScriptRoot -Parent)
New-Item -ItemType Directory -Force out | Out-Null
Start-Transcript -Append -Path out\vod_nightly.log | Out-Null
$py = ".\.venv\Scripts\python.exe"
$env:PYTHONPATH = "src"; $env:GEMINI_MODEL = $Model; $env:PYTHONIOENCODING = "utf-8"
$deadline = (Get-Date).AddHours($MaxHours)
function Get-WindowCount { (Get-ChildItem data\vods\raw\*__w*.json -ErrorAction SilentlyContinue).Count }

# Run a python command; kill it after $IdleMin minutes without a new cached window or after $LimitMin total.
function Invoke-Watched([string]$ArgList, [int]$LimitMin = 100000) {
    $p = Start-Process -FilePath $py -ArgumentList $ArgList -NoNewWindow -PassThru -RedirectStandardError out\vod_nightly_err.log
    $null = $p.Handle   # cache the handle so ExitCode is readable after exit
    $start = Get-Date; $last = Get-WindowCount; $idle = 0
    while (-not $p.HasExited) {
        Start-Sleep 60
        $now = Get-WindowCount
        if ($now -gt $last) { $last = $now; $idle = 0 } else { $idle++ }
        if ($idle -ge $IdleMin -or ((Get-Date) - $start).TotalMinutes -ge $LimitMin -or (Get-Date) -gt $deadline) {
            Stop-Process -Id $p.Id -Force; Start-Sleep 2; return "killed"
        }
    }
    if ($p.ExitCode -eq 0) { "ok" } else { "exit $($p.ExitCode)" }
}

# Add the next unused usable video for this streamer (patch order above). Prints the video id or nothing.
function Add-NextVideo {
    $code = @"
import pandas as pd, re, sys
s, order = sys.argv[1], sys.argv[2].split(',')
c = pd.read_csv('data/vods/catalog.csv', dtype=str)
c = c[(c.streamer.str.lower() == s) & (c.usable == 'yes') & c.game_marks_s.notna()]
m = pd.read_csv(f'data/vods/manifests/{s}.csv', dtype=str)
used = set(m.video_url.str.extract(r'v=([\w-]{11})')[0])
c = c[~c.video_id.isin(used) & c.patch.isin(order)]
c = c.assign(o=c.patch.map(order.index)).sort_values(['o', 'stream_date'])
print(c.video_id.iloc[0] if len(c) else '')
"@
    $id = (& $py -c $code $Streamer ($PatchOrder -join ",")).Trim()
    if ($id) { & $py scripts/vod_data.py new $Streamer $id | Out-Host }
    return $id
}

Write-Output "===== $(Get-Date -Format s) nightly run for $Streamer ====="
git pull --rebase --autostash -q
while ((Get-Date) -lt $deadline) {
    & $py scripts/vod_data.py use $Streamer
    $before = Get-WindowCount
    $r = Invoke-Watched "-m tftnet vod extract --windows --fps 0.5"
    Write-Output "$(Get-Date -Format s) extract: $r, windows $before -> $(Get-WindowCount)"
    if ($r -ne "ok") { break }                      # rate-limited or failed: stop for today
    $id = Add-NextVideo
    if (-not $id) { Write-Output "catalog exhausted for $Streamer"; break }
    Write-Output "added video $id"
}

& $py scripts/vod_data.py use $Streamer
& $py -m tftnet vod check
Write-Output "review: $(Invoke-Watched '-m tftnet vod review' -LimitMin $ReviewMin)"
& $py -m tftnet vod build
& $py scripts/vod_data.py export $Streamer
& $py scripts/vod_data.py check $Streamer | Select-Object -Last 1

git add "data/vods/manifests/$Streamer.csv" "data/vods/rounds/$Streamer.csv"
git diff --cached --quiet
if (-not $?) {
    $n = (Import-Csv "data/vods/rounds/$Streamer.csv" | Select-Object -ExpandProperty game_id -Unique).Count
    git commit -q -m "Nightly VOD run: $Streamer rounds, $n games" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
    git pull --rebase --autostash -q; git push -q
    Write-Output "committed and pushed ($n games)"
} else { Write-Output "no new data" }
Stop-Transcript | Out-Null
