# Record one live incident on the real sandbox: dashboard screencast + agent output + chaos output.
# .\video\record_live.ps1 -Name core -Scenario bad-deploy-trap -Out <dir> [-CalmSeconds 50] [-KillAfterPending 0]
param([string]$Name = "core", [string]$Scenario = "bad-deploy-trap", [string]$Out, [int]$CalmSeconds = 50,
      [double]$KillAfterPending = 0)
$ErrorActionPreference = "Continue"
Set-Location C:\Users\Rohit\nightshift
$cap = Join-Path $Out "cap-$Name"; $stop = Join-Path $Out "stop-$Name"
Remove-Item -Recurse -Force $cap -ErrorAction SilentlyContinue; Remove-Item $stop -ErrorAction SilentlyContinue
$env:PYTHONIOENCODING = "utf-8"; $env:PYTHONUNBUFFERED = "1"; $env:LLM = "claude"
uv run nightshift sandbox reset --apply | Out-Null
$agentLog = Join-Path $Out "agent-$Name.txt"
$agent = Start-Process uv -ArgumentList "run", "nightshift", "run", "--label", "video-$Name" -PassThru -WindowStyle Hidden -RedirectStandardOutput $agentLog -RedirectStandardError (Join-Path $Out "agent-$Name.err")
# The dashboard comes up a while after the agent starts: wait for it, then record, then start the calm minute.
for ($i = 0; $i -lt 240; $i++) {
  try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "http://127.0.0.1:8765/").StatusCode -eq 200) { break } } catch {}
  Start-Sleep -Milliseconds 500
}
$capArgs = @("video\capture.mjs", "--url", "http://127.0.0.1:8765", "--out", $cap, "--max", "420", "--stop-file", $stop, "--port", "9334")
if ($KillAfterPending -gt 0) { $capArgs += @("--kill-after-pending", "$KillAfterPending") }
$capP = Start-Process node -ArgumentList $capArgs -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $Out "cap-$Name.txt") -RedirectStandardError (Join-Path $Out "cap-$Name.err")
$first = Join-Path $cap "frames\f00001.jpg"
for ($i = 0; ($i -lt 120) -and -not (Test-Path $first); $i++) { Start-Sleep -Milliseconds 500 }
Start-Sleep $CalmSeconds
$chaosAt = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000.0
uv run nightshift chaos $Scenario *> (Join-Path $Out "chaos-$Name.txt")
"{`"chaos_at`": $chaosAt, `"scenario`": `"$Scenario`"}" | Out-File -Encoding utf8 (Join-Path $Out "chaos-$Name.json")
$deadline = (Get-Date).AddSeconds(300)
while ((Get-Date) -lt $deadline) {
  if (Select-String -Path $agentLog -Pattern "incident (resolved|escalated|failed|killed)|KILLED|stopped by kill" -Quiet) { break }
  Start-Sleep 2
}
Start-Sleep 8
New-Item -ItemType File $stop | Out-Null
$capP.WaitForExit(30000) | Out-Null
uv run nightshift kill *> (Join-Path $Out "kill-$Name.txt")
Start-Sleep 4
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match "nightshift run --label video-$Name" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
"done $Name"
