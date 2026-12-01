# Runs windowed VOD extraction until every window is cached. Gemini's free tier has a daily cap, so when a
# run stops making progress it is killed and retried later; cached windows are never re-requested.
param([int]$WaitMin = 30, [int]$MaxHours = 30, [string]$Model = "gemini-3.5-flash-lite")
$env:PYTHONPATH = "src"; $env:GEMINI_MODEL = $Model
$deadline = (Get-Date).AddHours($MaxHours)
function Get-WindowCount { (Get-ChildItem data\vods\raw\*__w*.json -ErrorAction SilentlyContinue).Count }
while ((Get-Date) -lt $deadline) {
    $before = Get-WindowCount
    $p = Start-Process -FilePath .\.venv\Scripts\python.exe -ArgumentList "-m tftnet vod extract --windows --fps 0.5" `
        -NoNewWindow -PassThru -RedirectStandardError out\vod_extract_err.log
    $last = $before; $idle = 0
    while (-not $p.HasExited) {
        Start-Sleep 60
        $now = Get-WindowCount
        if ($now -gt $last) { $last = $now; $idle = 0 } else { $idle++ }
        if ($idle -ge 10) { Stop-Process -Id $p.Id -Force; break }   # 10 min with no new window = rate limited
    }
    $after = Get-WindowCount
    Write-Output "$(Get-Date -Format s) windows $before -> $after (exit: $($p.HasExited))"
    if ($p.HasExited -and $p.ExitCode -eq 0 -and $after -eq $before) { Write-Output "done"; break }
    Start-Sleep ($WaitMin * 60)
}
