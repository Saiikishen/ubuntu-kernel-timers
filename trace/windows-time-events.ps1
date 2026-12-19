param([Parameter(Mandatory)][string]$OutputDirectory)
$ErrorActionPreference = 'Stop'

# Get-WinEvent uses local time in TimeCreated. EventData's *Time strings are UTC.
function UtcStamp($e) { $e.TimeCreated.ToUniversalTime().ToString('o') }
function EventData($e) {
    $values = @{}
    foreach ($item in ([xml]$e.ToXml()).Event.EventData.Data) {
        if ($item.Name) { $values[$item.Name] = [string]$item.'#text' }
    }
    $values
}
function PublicPeer([string]$raw) {
    if (!$raw) { return '' }
    if ($raw -eq 'Local CMOS Clock') { return $raw }
    if ($raw -match '^(?:[0-3]\.pool\.ntp\.org|time\.windows\.com|ntp\.ubuntu\.com)(?=,|\s|$)') { return $Matches[0] }
    'other'
}
function ClockDeltaTicks($new, $old) {
    if ($new -and $old) {
        ([DateTimeOffset]::Parse($new, [cultureinfo]::InvariantCulture) -
         [DateTimeOffset]::Parse($old, [cultureinfo]::InvariantCulture)).Ticks
    }
}
function SaveRows($name, $data) {
    $data | Export-Csv -NoTypeInformation -Delimiter "`t" -Encoding utf8 -Path (Join-Path $OutputDirectory $name)
}
if (Test-Path $OutputDirectory) { throw "Use a fresh output directory: $OutputDirectory" }
$null = New-Item -ItemType Directory -Path $OutputDirectory
$channel = 'Microsoft-Windows-Time-Service/Operational'
$coverage = foreach ($name in @('System', $channel)) {
    $info = Get-WinEvent -ListLog $name
    $first = Get-WinEvent -LogName $name -Oldest -MaxEvents 1
    $last = Get-WinEvent -LogName $name -MaxEvents 1
    [pscustomobject]@{Channel=$name; Enabled=$info.IsEnabled; Count=$info.RecordCount
        FirstRecord=$first.RecordId; FirstUTC=(UtcStamp $first)
        LastRecord=$last.RecordId; LastUTC=(UtcStamp $last); ReadUTC=[DateTime]::UtcNow.ToString('o')}
}
SaveRows 'coverage.tsv' $coverage

$steps = foreach ($e in (Get-WinEvent -Oldest -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Kernel-General';Id=1})) {
    $v = EventData $e
    $p = [IO.Path]::GetFileName($v.ProcessName)
    if ($p -and $p -notin @('svchost.exe', 'SystemSettingsAdminFlows.exe')) { $p = 'other' }
    [pscustomobject]@{Record=$e.RecordId; UTC=(UtcStamp $e); OldUTC=$v.OldTime; NewUTC=$v.NewTime
        Delta100ns=(ClockDeltaTicks $v.NewTime $v.OldTime); Reason=$v.Reason; Process=$p}
}
SaveRows 'kernel-clock-sets.tsv' $steps

$serviceEvents = Get-WinEvent -Oldest -FilterHashtable @{LogName=$channel;Id=257,258,259,260,261,262,265,266}
$service = foreach ($e in $serviceEvents) {
    $v = EventData $e
    $source = $v.TimeSource
    if ($e.Id -eq 260) { $source = $v.Source }
    if ($e.Id -eq 259) { $source = $v.ChosenReferenceNtpServer }
    [pscustomobject]@{Record=$e.RecordId; UTC=(UtcStamp $e); Id=$e.Id; TickCountMs=$v.TickCount
        Source=(PublicPeer $source); PhaseOffset=$v.PhaseOffset; RootDelay=$v.RootDelay; RootDispersion=$v.RootDispersion
        LastSuccessfulSyncTime=$v.LastSuccessfulSyncTime; LastSyncError=$v.LastSyncError; StateMachine=$v.StateMachine
        ReturnOrError=$v.ErrorMessage; LocalStratum=$v.LocalStratumNumber; OldUTC=$v.OldTime; NewUTC=$v.NewTime}
}
SaveRows 'time-service.tsv' $service
$thresholds = foreach ($e in $serviceEvents) {
    if ($e.Id -ne 257) { continue }
    $v = EventData $e
    $m = [regex]::Match($v.Configuration, '(?m)^\s*MaxAllowedPhaseOffset:\s*(\d+)')
    [pscustomobject]@{Record=$e.RecordId; UTC=(UtcStamp $e); MaxAllowedPhaseOffsetSec=$m.Groups[1].Value}
}
SaveRows 'start-threshold.tsv' $thresholds
$sources = foreach ($e in (Get-WinEvent -Oldest -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Time-Service';Id=35,37})) {
    $v = EventData $e
    [pscustomobject]@{Record=$e.RecordId; UTC=(UtcStamp $e); Id=$e.Id; Source=(PublicPeer $v.TimeSource); LocalStratum=$v.CurrentStratumNumber}
}
SaveRows 'pool-reachability.tsv' $sources
$resumes = foreach ($e in (Get-WinEvent -Oldest -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Power-Troubleshooter';Id=1})) {
    $v = EventData $e
    [pscustomobject]@{Record=$e.RecordId; UTC=(UtcStamp $e); SleepUTC=$v.SleepTime; WakeUTC=$v.WakeTime; TargetState=$v.TargetState; EffectiveState=$v.EffectiveState}
}
SaveRows 'wake.tsv' $resumes
