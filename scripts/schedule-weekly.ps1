<#
.SYNOPSIS
Registers a Windows scheduled task that runs lead-finder's weekly searches.

.DESCRIPTION
Run it once yourself, from the repo folder:

    powershell -ExecutionPolicy Bypass -File scripts\schedule-weekly.ps1

It appears in Task Scheduler as "lead-finder weekly". Test it at once with
    Start-ScheduledTask -TaskName "lead-finder weekly"
and remove it with
    Unregister-ScheduledTask -TaskName "lead-finder weekly" -Confirm:$false

The task runs as you and only while you are signed in to Windows, so it can
use your Google sign-in. If the PC is off at the set time, it runs at the next
start. Everything it prints is appended to out\weekly.log.
#>
param(
    [string]$Day = "Monday",
    [string]$At = "7:00AM",
    [string]$Config = "searches.toml",
    [string]$OAuthClientFile = "$env:USERPROFILE\.secrets\lead-finder-oauth-client.json"
)
$ErrorActionPreference = "Stop"

$repo = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path -LiteralPath (Join-Path $repo $Config))) {
    throw "No $Config in $repo. Copy searches.example.toml to $Config and edit it first."
}
$uv = (Get-Command uv).Source

# The task does not see variables set in this window, so the Google client
# file is set inside its command. Without the file, searches with a sheet
# still write their CSV files and are logged as failed; the rest run as usual.
$setOAuth = ""
if (Test-Path -LiteralPath $OAuthClientFile) {
    $setOAuth = "`$env:GOOGLE_OAUTH_CLIENT_FILE = '$OAuthClientFile'; "
}
# --log, not a *>> redirect: PowerShell 5.1 writes a redirect as UTF-16, wraps
# the first error line in its own error record, and puts the error lines
# after the summary line the playbook says to read.
$command = "Set-Location -LiteralPath '$repo'; $setOAuth" +
    "& '$uv' run --extra sheets lead-finder weekly '$Config' --log 'out\weekly.log'"

$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -Command `"$command`""
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $Day -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 3)

Register-ScheduledTask -TaskName "lead-finder weekly" -Action $action -Trigger $trigger `
    -Settings $settings -Force `
    -Description "Runs $Config with lead-finder every $Day at $At; output in out\weekly.log" |
    Out-Null

Write-Host "Scheduled 'lead-finder weekly': every $Day at $At, running $Config in $repo."
Write-Host "Test it now: Start-ScheduledTask -TaskName 'lead-finder weekly'"
