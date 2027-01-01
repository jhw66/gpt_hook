"""Current-user logon and desktop activation tasks in Windows Task Scheduler."""

import getpass
import hashlib

from codex_monitor.platform.shell import powershell

TASK_NAME = 'CodexUsageMonitor-' + hashlib.sha256(getpass.getuser().encode()).hexdigest()[:12]


# The desktop app's package ID survives Store updates. Its executable name
# can be ChatGPT.exe, while the bundled CLI is also called codex.exe.
CODEX_CHANNEL = 'Microsoft-Windows-TWinUI/Operational'
CODEX_ACTIVATION = (
    f"<QueryList><Query Id='0' Path='{CODEX_CHANNEL}'><Select Path='{CODEX_CHANNEL}'>"
    "*[System[Provider[@Name='Microsoft-Windows-Immersive-Shell'] and EventID=1621 "
    "and Security[@UserID='{sid}']] and EventData[Data[@Name='ApplicationId']="
    "'OpenAI.Codex_2p2nqsd0c76g0!App' and Data[@Name='Result']='0']]"
    "</Select></Query></QueryList>"
)


def _startup_script(root, source, enabled):
    def quote(value):
        return "'" + str(value).replace("'", "''") + "'"

    name, description, trigger = {
        'windows': (TASK_NAME, 'Codex Usage Monitor - current user logon', 9),
        'codex': (TASK_NAME + '-Codex', 'Codex Usage Monitor - Codex desktop activation', 0),
    }[source]
    operation = {None: 'read', True: 'enable', False: 'disable'}[enabled]
    # Use one scheduler connection for ownership checks, updates and readback.
    return (
        f"""
$ErrorActionPreference='Stop'
$name={quote(name)}
$description={quote(description)}
$kind={trigger}
$operation={quote(operation)}
$exe={quote(root / 'app' / 'CodexUsageMonitor.exe')}
$cwd={quote(root)}
$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$query={quote(CODEX_ACTIVATION)}.Replace('{{sid}}',$sid)
$channel={quote(CODEX_CHANNEL)}
"""
        + r"""
$service=New-Object -ComObject Schedule.Service
$service.Connect()
$folder=$service.GetFolder('\')
function Get-MonitorTask {
    try { $task=$folder.GetTask($name) }
    catch {
        if ($_.Exception.GetBaseException().HResult -eq -2147024894) { return $null }
        throw
    }
    $d=$task.Definition
    $action=$d.Actions.Item(1)
    $trigger=$d.Triggers.Item(1)
    if ($d.RegistrationInfo.Description -ne $description -or $d.Actions.Count -ne 1 -or
        $action.Path -ne $exe -or $action.Arguments -ne '--startup' -or
        $d.Triggers.Count -ne 1 -or $trigger.Type -ne $kind -or
        ($kind -eq 0 -and $trigger.Subscription -ne $query)) {
        throw '同名任务与本程序不匹配'
    }
    return $task
}
$task=Get-MonitorTask
if ($operation -eq 'disable' -and $task) {
    $folder.DeleteTask($name,0)
} elseif ($operation -eq 'enable') {
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw '找不到监视器程序' }
    if ($kind -eq 0 -and -not (Get-WinEvent -ListLog $channel).IsEnabled) {
        throw 'Codex 启动事件日志未启用'
    }
    if ($task) {
        $task.Enabled=$true
    } else {
        $d=$service.NewTask(0)
        $d.RegistrationInfo.Description=$description
        $d.Principal.UserId=$sid
        $d.Principal.LogonType=3
        $d.Principal.RunLevel=0
        $d.Settings.DisallowStartIfOnBatteries=$false
        $d.Settings.StopIfGoingOnBatteries=$false
        $d.Settings.ExecutionTimeLimit='PT0S'
        $d.Settings.MultipleInstances=2
        $trigger=$d.Triggers.Create($kind)
        if ($kind -eq 0) { $trigger.Subscription=$query } else { $trigger.UserId=$sid }
        $action=$d.Actions.Create(0)
        $action.Path=$exe
        $action.Arguments='--startup'
        $action.WorkingDirectory=$cwd
        $null=$folder.RegisterTaskDefinition($name,$d,2,$sid,$null,3)
    }
}
if ($operation -ne 'read') { $task=Get-MonitorTask }
[bool]($task -and $task.Enabled -and $task.Definition.Triggers.Item(1).Enabled)
"""
    )


def startup_state(root=None, source='windows'):
    if root is None:
        from codex_monitor.paths import ROOT

        root = ROOT
    return powershell(_startup_script(root, source, None)).lower() == 'true'


def set_startup(enabled, root, source='windows'):
    actual = powershell(_startup_script(root, source, enabled)).lower() == 'true'
    if actual != enabled:
        raise RuntimeError('实际自启状态与请求不一致')
    return actual
