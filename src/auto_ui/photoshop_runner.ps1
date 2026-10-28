param([Parameter(Mandatory=$true)][string]$ScriptPath, [Parameter(Mandatory=$true)][string]$StatusPath)
$ErrorActionPreference = 'Stop'
$application = $null
$ownedMutex = $false
$mutex = New-Object System.Threading.Mutex($false, 'Local\AutoUI_Photoshop_Render')
$result = @{ok=$false}
try {
    try { $ownedMutex = $mutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $ownedMutex = $true }
    if (!$ownedMutex) { throw 'Another Auto UI Photoshop render is still running.' }
    $application = New-Object -ComObject Photoshop.Application
    $result.version = [string]$application.Version
    $null = $application.DoJavaScriptFile([IO.Path]::GetFullPath($ScriptPath))
    $result.ok = $true
} catch {
    $result.error = $_.Exception.Message
} finally {
    if ($application) { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($application) }
    if ($ownedMutex) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
    [IO.File]::WriteAllText($StatusPath, ($result | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding($false)))
}
if (!$result.ok) { exit 1 }
