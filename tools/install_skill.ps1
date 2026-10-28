param([string]$Exe)
# Installs the auto-ui-import skill for the current user and records where the tool lives.
# In a release folder (next to AutoUI.exe) no argument is needed; from the repository pass -Exe.
$ErrorActionPreference = 'Stop'
$release = Test-Path -LiteralPath (Join-Path $PSScriptRoot 'AutoUI.exe')
$root = if ($release) { $PSScriptRoot } else { Split-Path -Parent $PSScriptRoot }
if (!$Exe) {
    if (!$release) { throw '在仓库中运行时请用 -Exe 指定 AutoUI.exe，例如 dist\v0.4.0\AutoUI\AutoUI.exe。' }
    $Exe = Join-Path $root 'AutoUI.exe'
}
$Exe = (Resolve-Path -LiteralPath $Exe).Path
$source = Join-Path $root 'skills\auto-ui-import'
$unity = Join-Path (Split-Path -Parent $Exe) 'unity\com.autoui.pipeline'
if (!(Test-Path -LiteralPath $unity)) { $unity = Join-Path $root 'unity\com.autoui.pipeline' }
$version = (& $Exe --version | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or !$version) { throw "无法运行 $Exe" }
$destination = Join-Path $env:USERPROFILE '.claude\skills\auto-ui-import'
if (Test-Path -LiteralPath $destination) { Remove-Item -LiteralPath $destination -Recurse -Force }
New-Item -ItemType Directory -Path $destination -Force | Out-Null
Get-ChildItem -LiteralPath $source -Force | Where-Object Name -ne 'tool.json' | Copy-Item -Destination $destination -Recurse -Force
$tool = [ordered]@{ exe = $Exe; unityPackage = (Resolve-Path -LiteralPath $unity).Path; version = $version }
[IO.File]::WriteAllText((Join-Path $destination 'tool.json'), ($tool | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))
Write-Output "已安装 auto-ui-import $version → $destination"
