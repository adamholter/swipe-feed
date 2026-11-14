# Registers the feed agent as a Windows scheduled task that starts at logon and restarts if it stops.
# The Windows stand-in for launchd/com.example.swipe-feed-agent.plist.example. Run once from this repo:
#   pwsh windows/install-agent.ps1            install or update
#   pwsh windows/install-agent.ps1 -Remove    uninstall
param([switch]$Remove)
$name = 'SwipeFeedAgent'
if ($Remove) { Unregister-ScheduledTask -TaskName $name -Confirm:$false; return }
$repo = Split-Path -Parent $PSScriptRoot
$node = (Get-Command node).Source
$action = New-ScheduledTaskAction -Execute $node -Argument "`"$repo\agent\agent.mjs`"" -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit 0 -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Description 'Swipe Feed agent: relays phone requests to T3 Code' -Force | Out-Null
Start-ScheduledTask -TaskName $name
"Installed and started $name. Logs: $env:LOCALAPPDATA\swipe-feed\logs\agent.log"
