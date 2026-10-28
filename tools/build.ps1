param([switch]$SkipInstall, [string]$DistPath = 'dist')
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot
$distRoot = if ([IO.Path]::IsPathRooted($DistPath)) { [IO.Path]::GetFullPath($DistPath) } else { [IO.Path]::GetFullPath((Join-Path $repoRoot $DistPath)) }
if (!$distRoot.StartsWith(([IO.Path]::GetFullPath($repoRoot) + [IO.Path]::DirectorySeparatorChar), [StringComparison]::OrdinalIgnoreCase)) { throw '构建输出目录必须在当前仓库内。' }
$artifactDirectory = Join-Path $distRoot 'AutoUI'
if (!(Test-Path -LiteralPath '.venv/Scripts/python.exe')) { python -m venv .venv }
if (!$SkipInstall) {
    & .venv/Scripts/python.exe -m pip install -r requirements-build.txt
    if ($LASTEXITCODE -ne 0) { throw '依赖安装失败' }
}
& .venv/Scripts/python.exe -m PyInstaller --noconfirm --clean --onedir --console --name AutoUI --distpath $distRoot --paths src --add-data 'src/auto_ui/photoshop_export.jsx;auto_ui' --add-data 'src/auto_ui/photoshop_runner.ps1;auto_ui' --collect-all psd_tools --collect-all aggdraw launcher.py
if ($LASTEXITCODE -ne 0) { throw 'EXE 构建失败' }
Copy-Item -LiteralPath README.md -Destination (Join-Path $artifactDirectory 'README.md')
Copy-Item -LiteralPath docs/FORMAT.md -Destination (Join-Path $artifactDirectory 'FORMAT.md')
Copy-Item -LiteralPath tools/install_skill.ps1 -Destination (Join-Path $artifactDirectory 'install-skill.ps1')
foreach ($directory in @('unity', 'examples', 'docs', 'skills')) {
    $destination = Join-Path $artifactDirectory $directory
    New-Item -ItemType Directory -Path $destination -Force | Out-Null
    Get-ChildItem -LiteralPath $directory -Force | Copy-Item -Destination $destination -Recurse -Force
}
Write-Output "输出：$artifactDirectory\AutoUI.exe；请分发整个 AutoUI 文件夹。安装 AI skill：运行其中的 install-skill.ps1。"
