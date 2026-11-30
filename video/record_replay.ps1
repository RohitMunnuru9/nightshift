# Record the dashboard replaying a committed trace: .\video\record_replay.ps1 -Trace traces\x.jsonl -Name x -Out <dir>
param([string]$Trace, [string]$Name, [string]$Out, [int]$Seconds = 90, [double]$Speed = 1.0)
Set-Location C:\Users\Rohit\nightshift
$cap = Join-Path $Out "cap-$Name"; Remove-Item -Recurse -Force $cap -ErrorAction SilentlyContinue
$env:PYTHONIOENCODING = "utf-8"
$capP = Start-Process node -ArgumentList "video\capture.mjs", "--url", "http://127.0.0.1:8799", "--out", $cap, "--max", "$Seconds", "--port", "9336" -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $Out "cap-$Name.txt") -RedirectStandardError (Join-Path $Out "cap-$Name.err")
Start-Sleep 4
$rp = Start-Process uv -ArgumentList "run", "nightshift", "replay", $Trace, "--port", "8799", "--speed", "$Speed" -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $Out "replay-$Name.txt") -RedirectStandardError (Join-Path $Out "replay-$Name.err")
$capP.WaitForExit(($Seconds + 30) * 1000) | Out-Null
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match [regex]::Escape($Trace.Replace('\', '/')) -or $_.CommandLine -match [regex]::Escape($Trace) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
"done $Name"
