param(
    [Parameter(Mandatory)][string]$ExpectedSid,
    [switch]$AfterLogon
)

$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if ($identity.User.Value -ne $ExpectedSid -or
    !$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Run elevated under the Windows account currently hosting BOQ.'
}

$taskName = 'CI&D BOQ Server'
$networkDir = Join-Path $env:LOCALAPPDATA 'ChatchaiQuotation\network'
$serverExe = Join-Path $networkDir 'service\CI&D BOQ Server.exe'
$startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'CI&D BOQ Server.lnk'
$savedStartup = Join-Path $networkDir 'CI&D BOQ Server.pre-task.lnk'
$certificate = Join-Path $networkDir 'server.pem'
$config = Get-Content -LiteralPath (Join-Path $networkDir 'host.json') -Raw | ConvertFrom-Json
$url = "https://$($config.address):18443/"
$version = (Get-Item -LiteralPath $serverExe).VersionInfo.ProductVersion
$schedulerTask = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
if ($schedulerTask -or (Test-Path -LiteralPath $savedStartup)) {
    throw 'A BOQ boot task or its saved shortcut already exists. Inspect it before replacement.'
}
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($startup)
if ($shortcut.TargetPath -ne $serverExe -or $shortcut.Arguments -ne '--server') {
    throw 'The Startup shortcut does not point to the installed BOQ server.'
}

function Get-BoqListener {
    Get-NetTCPConnection -LocalAddress $config.address -LocalPort 18443 -State Listen -ErrorAction SilentlyContinue |
        ForEach-Object { Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue }
}

function Test-BoqHttps {
    $headers = & curl.exe --silent --max-time 3 --cacert $certificate --dump-header - --output NUL $url
    return $LASTEXITCODE -eq 0 -and ($headers -match '^HTTP/\S+ 200\b') -and
        ($headers -match ('^X-CID-Version:\s*' + [regex]::Escape($version) + '\s*$'))
}

$listener = Get-BoqListener
if (!$listener -or $listener.Path -ne $serverExe -or !(Test-BoqHttps)) {
    throw 'The expected BOQ service is not ready.'
}

$action = New-ScheduledTaskAction -Execute $serverExe -Argument '--server' -WorkingDirectory (Split-Path $serverExe)
$expectedSession = 0
if ($AfterLogon) {
    $expectedSession = $listener.SessionId
    if ($expectedSession -eq 0) { throw 'BOQ is already running outside the interactive session.' }
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
} else {
    $trigger = New-ScheduledTaskTrigger -AtStartup
}
$settingsOptions = @{
    StartWhenAvailable = $true
    AllowStartIfOnBatteries = $true
    DontStopIfGoingOnBatteries = $true
    ExecutionTimeLimit = [TimeSpan]::Zero
    MultipleInstances = 'IgnoreNew'
    RestartCount = 3
    RestartInterval = New-TimeSpan -Minutes 1
}
$settings = New-ScheduledTaskSettingsSet @settingsOptions
$taskOptions = @{
    TaskName = $taskName
    TaskPath = '\'
    Action = $action
    Trigger = $trigger
    Settings = $settings
}

$registered = $false
$stopped = $false
try {
    if ($AfterLogon) {
        $account = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask @taskOptions -Principal $account | Out-Null
    } else {
        $credential = Get-Credential -UserName $identity.Name -Message 'Enter the Windows account password for the CI&D BOQ boot task.'
        if (!$credential -or !$credential.Password.Length -or $credential.UserName -ne $identity.Name) {
            throw 'A password for the existing Windows account is required.'
        }
        try {
            Register-ScheduledTask @taskOptions -RunLevel Limited -User $identity.Name -Password ($credential.GetNetworkCredential().Password) | Out-Null
        } finally {
            $credential.Password.Dispose()
            $credential = $null
        }
    }
    $registered = $true
    if (Get-NetTCPConnection -LocalPort 18443 -State Established -ErrorAction SilentlyContinue) {
        throw 'BOQ has active requests. Wait for them to finish before switching.'
    }
    $old = @(Get-Process | Where-Object { $_.Path -eq $serverExe })
    $stopped = $true
    $old | Stop-Process -Force
    $old | Wait-Process -Timeout 8 -ErrorAction SilentlyContinue
    Start-ScheduledTask -TaskName $taskName -TaskPath '\'
    $healthy = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        $listener = Get-BoqListener
        if ($listener -and $listener.Path -eq $serverExe -and $listener.SessionId -eq $expectedSession -and (Test-BoqHttps)) {
            $healthy = $true
            break
        }
        Start-Sleep -Seconds 1
    }
    if (!$healthy) {
        $result = (Get-ScheduledTaskInfo -TaskName $taskName -TaskPath '\').LastTaskResult
        throw "The scheduled task did not serve BOQ in session $expectedSession. Task result: $result."
    }
    Move-Item -LiteralPath $startup -Destination $savedStartup
    Write-Output "PASS CI&D BOQ $version runs under Task Scheduler in session $expectedSession."
} catch {
    if ($registered) {
        Stop-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $taskName -TaskPath '\' -Confirm:$false
    }
    if ($stopped -and !(Get-BoqListener)) {
        Start-Process -FilePath $serverExe -ArgumentList '--server' -WindowStyle Hidden
    }
    throw
}
