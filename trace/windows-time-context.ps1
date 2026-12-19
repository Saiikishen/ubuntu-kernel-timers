# Collect Windows service and power context without changing clock settings.
# Run with PowerShell 7 on the Windows host.
param([Parameter(Mandatory)][string]$OutputFile, [int]$LookbackHours = 48)
$ErrorActionPreference = 'Stop'
if (Test-Path -LiteralPath $OutputFile) { throw "Choose a fresh output file." }

function UtcText([datetime]$Stamp) {
    $Stamp.ToUniversalTime().ToString('o')
}

function EventData($Event) {
    $xml = [xml]$Event.ToXml()
    $fields = @{}
    foreach ($entry in $xml.Event.EventData.Data) { $fields[$entry.Name] = $entry.'#text' }
    $fields
}

$service = Get-Service -Name W32Time
$base = 'HKLM:\SYSTEM\CurrentControlSet\Services\W32Time'
$params = Get-ItemProperty -LiteralPath "$base\Parameters"
$config = Get-ItemProperty -LiteralPath "$base\Config"
$client = Get-ItemProperty -LiteralPath "$base\TimeProviders\NtpClient"
$taskPath = '\Microsoft\Windows\Time Synchronization\'
$task = Get-ScheduledTask -TaskPath $taskPath -TaskName SynchronizeTime
$timing = Get-ScheduledTaskInfo -InputObject $task
$xmlTask = [xml](Export-ScheduledTask -TaskName $task.TaskName -TaskPath $taskPath)
$system = Get-CimInstance Win32_OperatingSystem
$computer = Get-CimInstance Win32_ComputerSystem
$starts = @(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Kernel-General';Id=12} |
    ForEach-Object { UtcText $_.TimeCreated })
$start = [datetime]::Now.AddHours(-$LookbackHours)
$wakes = @(Get-WinEvent -FilterHashtable @{
    LogName='System'; ProviderName='Microsoft-Windows-Power-Troubleshooter'; Id=1; StartTime=$start
} -ErrorAction SilentlyContinue | ForEach-Object {
    $data = EventData $_
    [ordered]@{ recorded_utc=UtcText $_.TimeCreated; sleep_utc=$data['SleepTime']; wake_utc=$data['WakeTime'];
        target_state=$data['TargetState']; effective_state=$data['EffectiveState'] }
})
$stopped = Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Time-Service/Operational';Id=258} -MaxEvents 1
$stopData = EventData $stopped
$oldWall = [datetimeoffset]::Parse($stopData['CurrentTime(UTC)'])
if (-not ('TimeLab.SystemUptime' -as [type])) {
    Add-Type -Namespace TimeLab -Name SystemUptime -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern ulong GetTickCount64();
[System.Runtime.InteropServices.DllImport("api-ms-win-core-sysinfo-l1-2-4.dll", SetLastError=true)]
public static extern bool GetSystemTimeAdjustmentPrecise(out ulong adjustment, out ulong increment, out bool disabled);
'@
}
[UInt64]$adjustment = 0
[UInt64]$increment = 0
[bool]$disabled = $false
if (-not [TimeLab.SystemUptime]::GetSystemTimeAdjustmentPrecise([ref]$adjustment, [ref]$increment, [ref]$disabled)) {
    throw [System.ComponentModel.Win32Exception]::new([Runtime.InteropServices.Marshal]::GetLastWin32Error())
}
$beforeTick = [TimeLab.SystemUptime]::GetTickCount64()
$wall = [datetimeoffset]::UtcNow
$afterTick = [TimeLab.SystemUptime]::GetTickCount64()
$output = [ordered]@{
    query_utc=$wall.ToString('o'); last_boot_utc=UtcText $system.LastBootUpTime; domain_joined=$computer.PartOfDomain
    service_status=[string]$service.Status; service_start_type=[string]$service.StartType
    time_type=$params.Type; configured_servers=$params.NtpServer; ntp_input_enabled=$client.Enabled
    max_allowed_phase_offset_s=$config.MaxAllowedPhaseOffset
    programmed_clock_adjustment=[ordered]@{disabled=$disabled; adjusted_frequency=$adjustment; clock_frequency=$increment}
    service_triggers=@(sc.exe qtriggerinfo W32Time | Where-Object { $_.Trim() })
    task=[ordered]@{
        name=$task.TaskName; state=[string]$task.State; last_run_utc=UtcText $timing.LastRunTime
        last_result=$timing.LastTaskResult; maintenance_period=$xmlTask.Task.Settings.MaintenanceSettings.Period
        maintenance_deadline=$xmlTask.Task.Settings.MaintenanceSettings.Deadline
        executable=$xmlTask.Task.Actions.Exec.Command; arguments=$xmlTask.Task.Actions.Exec.Arguments
    }
    power_lookback_hours=$LookbackHours; power_troubleshooter=$wakes
    retained_kernel_starts_utc=$starts
    tick_crosscheck=[ordered]@{
        last_time_service_stop_utc=$oldWall.ToString('o'); stop_tick_ms=[long]$stopData.TickCount
        read_tick_before_ms=$beforeTick; read_tick_after_ms=$afterTick
    }
}
if ($oldWall.UtcDateTime -ge $system.LastBootUpTime.ToUniversalTime()) {
    # TickCount has coarse resolution and can include a bias for time spent asleep.
    $deltaMs = ($wall - $oldWall).TotalMilliseconds
    $output.tick_crosscheck.wall_elapsed_minus_tick_elapsed_ms = [math]::Round(
        $deltaMs - (($beforeTick + $afterTick)/2 - [long]$stopData.TickCount), 3)
}
$parent = Split-Path -Parent $OutputFile
if ($parent) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
$output | ConvertTo-Json -Depth 6 | Out-File -LiteralPath $OutputFile -NoClobber -Encoding utf8
