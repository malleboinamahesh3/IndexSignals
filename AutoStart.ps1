param([switch]$Off)
$name = "IndexSignals auto start"
if ($Off) {
  Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "Auto start is OFF. Start IndexSignals with Start-IndexSignals.bat when you want it."
  exit
}
$bat = Join-Path $PSScriptRoot "Start-IndexSignals.bat"
$action = New-ScheduledTaskAction -Execute $bat -Argument "--auto" -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At "09:00"
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 12) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Description "Starts IndexSignals alerts on market days at 09:00" -Force | Out-Null
Write-Host "Auto start is ON: IndexSignals starts by itself at 09:00 Monday-Friday."
Write-Host "If the laptop is off or asleep at 09:00, it starts as soon as you turn it on (up to 15:30)."
Write-Host "Weekends and market holidays are skipped automatically."
