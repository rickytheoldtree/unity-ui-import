# Prepares .venv and links this folder as a skill for Claude Code and Codex, whichever is installed. Safe to run again.
$ErrorActionPreference = 'Stop'
$name = 'unity-ui-import'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) {
    & python -c 'import sys; sys.exit(sys.version_info < (3, 11))'
    if ($LASTEXITCODE -ne 0) { throw '需要 Python 3.11 或更高版本，并且能用 python 命令运行。' }
    & python -m venv (Join-Path $PSScriptRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw '创建 .venv 失败。' }
}
& $python -m pip install --quiet --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw '安装依赖失败。' }
$version = (& $python (Join-Path $PSScriptRoot 'scripts\ui.py') --version | Out-String).Trim()
if ($LASTEXITCODE -ne 0) { throw '工具无法运行。' }

foreach ($agent in @('.claude', '.codex')) {
    $agentFolder = Join-Path $env:USERPROFILE $agent
    if (!(Test-Path -LiteralPath $agentFolder)) { continue }
    $link = Join-Path $agentFolder "skills\$name"
    # Cloned straight into the skills folder, or run through the link: nothing to link.
    if ($link -eq $PSScriptRoot) { continue }
    $existing = Get-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue
    if ($existing) {
        if (!$existing.LinkType) { throw "$link 已存在，而且不是链接。请先确认并移走它。" }
        # Deletes the link only; Remove-Item -Recurse could reach into the folder behind it.
        [IO.Directory]::Delete($link, $false)
    }
    New-Item -ItemType Directory -Path (Split-Path -Parent $link) -Force | Out-Null
    New-Item -ItemType Junction -Path $link -Target $PSScriptRoot | Out-Null
    Write-Output "$link → $PSScriptRoot"
}
Write-Output "$name $version 已就绪。"
