param([switch]$Off)
$name = "IndexSignals auto start"
$check = "IndexSignals 0910 check"   # no ":" allowed in a task name
if ($Off) {
  Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
  Unregister-ScheduledTask -TaskName $check -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "Auto start is OFF. Start IndexSignals with Start-IndexSignals.bat when you want it."
  exit
}
$bat = Join-Path $PSScriptRoot "Start-IndexSignals.bat"
$action = New-ScheduledTaskAction -Execute $bat -Argument "--auto" -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At "08:30"
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 12) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Description "Starts IndexSignals alerts on market days at 08:30 (Kite login window opens; phone login via Telegram)" -Force | Out-Null
$action2 = New-ScheduledTaskAction -Execute $bat -Argument "--check" -WorkingDirectory $PSScriptRoot
$trigger2 = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At "09:10"
Register-ScheduledTask -TaskName $check -Action $action2 -Trigger $trigger2 -Settings $settings -Description "09:10: starts IndexSignals if it is not running (never stops a running copy) and tells you in Telegram" -Force | Out-Null
Write-Host "Auto start is ON: IndexSignals starts by itself at 08:30 Monday-Friday."
Write-Host "Log in to Kite on the laptop, or from your phone with the link it sends to Telegram (reminders at 08:45 and 09:05)."
Write-Host "At 09:10 a check starts it again if it is not running (it never stops a running copy) and tells you in Telegram."
Write-Host "If the laptop is off or asleep at 08:30, it starts as soon as you turn it on (up to 15:30)."
Write-Host "Weekends and market holidays are skipped automatically."
