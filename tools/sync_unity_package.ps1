param([Parameter(Mandatory = $true)][string]$Repo)
# 把本仓库的 Unity 包同步到公开仓库 com.rickit.autoui 的 Assets/RicKit/AutoUI（RicKit 包的目录惯例）。
# 只覆盖这个包目录；提交、推送由人决定。
$ErrorActionPreference = 'Stop'
$source = Join-Path (Split-Path -Parent $PSScriptRoot) 'unity\com.rickit.autoui'
$Repo = (Resolve-Path -LiteralPath $Repo).Path
if (!(Test-Path -LiteralPath (Join-Path $Repo '.git')) -or !(Test-Path -LiteralPath (Join-Path $Repo 'Assets'))) {
    throw "不是 Unity 包仓库（缺少 .git 或 Assets）：$Repo"
}
$destination = Join-Path $Repo 'Assets\RicKit\AutoUI'
New-Item -ItemType Directory -Path $destination -Force | Out-Null
robocopy $source $destination /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "同步失败（robocopy $LASTEXITCODE）" }
$version = (Get-Content -LiteralPath (Join-Path $source 'package.json') -Raw | ConvertFrom-Json).version
Write-Output "已同步 com.rickit.autoui $version → $destination"
Write-Output "在公开仓库提交时，提交信息以 v$version 开头，推送到 main 后由 GitHub Action 发布。"
