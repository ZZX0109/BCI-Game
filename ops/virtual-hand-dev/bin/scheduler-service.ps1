[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidateSet('InstallDisabled', 'InstallRecurring', 'Status', 'Uninstall')]
    [string]$Action = 'Status',
    [string]$TaskName = 'Neuralife-VirtualHand-Scheduler',
    [string]$Python = 'python.exe'
)

$ErrorActionPreference = 'Stop'
$Root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$Scheduler = [System.IO.Path]::GetFullPath((Join-Path $Root 'bin\scheduler.py'))
if (-not $Scheduler.StartsWith($Root, [System.StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path -LiteralPath $Scheduler -PathType Leaf)) {
    throw 'Resolved scheduler path is invalid.'
}

switch ($Action) {
    'Status' {
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        if ($null -eq $task) {
            [pscustomobject]@{ TaskName = $TaskName; Installed = $false; Scheduler = $Scheduler }
        } else {
            $info = Get-ScheduledTaskInfo -TaskName $TaskName
            [pscustomobject]@{ TaskName = $TaskName; Installed = $true; State = $task.State; Enabled = $task.Settings.Enabled; LastRunTime = $info.LastRunTime; LastTaskResult = $info.LastTaskResult }
        }
    }
    'InstallDisabled' {
        $arguments = '"{0}" --root "{1}" run-loop --poll-seconds 30' -f $Scheduler, $Root
        $taskAction = New-ScheduledTaskAction -Execute $Python -Argument $arguments -WorkingDirectory $Root
        # A machine-start trigger requires elevation on ordinary Windows
        # desktops.  The mechanism is intentionally user-scoped, so install
        # an interactive logon trigger and keep it disabled until the formal
        # signed start gate is opened.
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Days 4)
        $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
        if ($PSCmdlet.ShouldProcess($TaskName, 'register a disabled scheduler task')) {
            Register-ScheduledTask -TaskName $TaskName -Action $taskAction -Trigger $trigger -Settings $settings -Principal $principal -Description 'Neuralife virtual-hand scheduler. Installed disabled; formal signed gate is still required.' -Force -ErrorAction Stop | Out-Null
            Disable-ScheduledTask -TaskName $TaskName -ErrorAction Stop | Out-Null
        }
        Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop | Select-Object TaskName, State, @{Name='Enabled';Expression={$_.Settings.Enabled}}
    }
    'InstallRecurring' {
        # Use a short, repeatable one-shot instead of a fragile long-lived
        # console process.  Each invocation heartbeats, emits due events,
        # reconciles the queue, and exits normally; the next trigger recovers
        # automatically after a process or desktop-session interruption.
        $arguments = '"{0}" --root "{1}" run-loop --once --poll-seconds 1' -f $Scheduler, $Root
        $taskAction = New-ScheduledTaskAction -Execute $Python -Argument $arguments -WorkingDirectory $Root
        $trigger = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(1)) `
            -RepetitionInterval (New-TimeSpan -Minutes 5) `
            -RepetitionDuration (New-TimeSpan -Days 4)
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
            -ExecutionTimeLimit (New-TimeSpan -Minutes 3) -MultipleInstances IgnoreNew
        $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
        if ($PSCmdlet.ShouldProcess($TaskName, 'register the recurring one-shot scheduler task')) {
            Register-ScheduledTask -TaskName $TaskName -Action $taskAction -Trigger $trigger -Settings $settings `
                -Principal $principal -Description 'Neuralife virtual-hand recurring one-shot scheduler; formal signed gate remains authoritative.' `
                -Force -ErrorAction Stop | Out-Null
        }
        Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop | Select-Object TaskName, State, @{Name='Enabled';Expression={$_.Settings.Enabled}}
    }
    'Uninstall' {
        if ($PSCmdlet.ShouldProcess($TaskName, 'unregister scheduler task')) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
        }
    }
}
