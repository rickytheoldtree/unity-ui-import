param([string]$Exe)
# Installs the auto-ui-import skill for the current user, bundles the slim CLI into it (bin\AutoUICli)
# and records where the full tool lives. In a release folder (next to AutoUI.exe) no argument is needed;
# from the repository pass -Exe.
$ErrorActionPreference = 'Stop'
$release = Test-Path -LiteralPath (Join-Path $PSScriptRoot 'AutoUI.exe')
$root = if ($release) { $PSScriptRoot } else { Split-Path -Parent $PSScriptRoot }
if (!$Exe) {
    if (!$release) { throw '在仓库中运行时请用 -Exe 指定 AutoUI.exe，例如 dist\v0.8.0\AutoUI\AutoUI.exe。' }
    $Exe = Join-Path $root 'AutoUI.exe'
}
$Exe = (Resolve-Path -LiteralPath $Exe).Path
$source = Join-Path $root 'skills\auto-ui-import'
$unity = Join-Path (Split-Path -Parent $Exe) 'unity\com.rickit.autoui'
if (!(Test-Path -LiteralPath $unity)) { $unity = Join-Path $root 'unity\com.rickit.autoui' }
$version = (& $Exe --version | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or !$version) { throw "无法运行 $Exe" }
$cli = Join-Path (Split-Path -Parent $Exe) 'cli\AutoUICli'
$cliExe = Join-Path $cli 'AutoUICli.exe'
if (!(Test-Path -LiteralPath $cliExe)) { throw "缺少精简版 CLI：$cliExe。请用 tools\build.ps1 重新打包。" }
$cliVersion = (& $cliExe --version | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $cliVersion -ne $version) { throw "精简版 CLI 版本 $cliVersion 与 AutoUI.exe $version 不一致" }
$destination = Join-Path $env:USERPROFILE '.claude\skills\auto-ui-import'
if (Test-Path -LiteralPath $destination) { Remove-Item -LiteralPath $destination -Recurse -Force }
New-Item -ItemType Directory -Path $destination -Force | Out-Null
Get-ChildItem -LiteralPath $source -Force | Where-Object Name -notin 'tool.json', 'bin' | Copy-Item -Destination $destination -Recurse -Force
$bin = Join-Path $destination 'bin'
New-Item -ItemType Directory -Path $bin -Force | Out-Null
Copy-Item -LiteralPath $cli -Destination $bin -Recurse -Force
$tool = [ordered]@{ exe = $Exe; unityPackage = (Resolve-Path -LiteralPath $unity).Path; version = $version }
[IO.File]::WriteAllText((Join-Path $destination 'tool.json'), ($tool | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))
Write-Output "已安装 auto-ui-import $version → $destination"
