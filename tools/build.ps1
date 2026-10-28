param([switch]$SkipInstall)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot
if (!(Test-Path -LiteralPath '.venv/Scripts/python.exe')) { python -m venv .venv }
if (!$SkipInstall) {
    & .venv/Scripts/python.exe -m pip install -r requirements-build.txt
    if ($LASTEXITCODE -ne 0) { throw '依赖安装失败' }
}
& .venv/Scripts/python.exe -m PyInstaller --noconfirm --clean --onedir --console --name AutoUI --paths src --add-data 'src/auto_ui/photoshop_export.jsx;auto_ui' --collect-all psd_tools --collect-all aggdraw launcher.py
if ($LASTEXITCODE -ne 0) { throw 'EXE 构建失败' }
Copy-Item -LiteralPath README.md -Destination dist/AutoUI/README.md
Copy-Item -LiteralPath docs/FORMAT.md -Destination dist/AutoUI/FORMAT.md
Copy-Item -LiteralPath unity -Destination dist/AutoUI/unity -Recurse
Write-Output '输出：dist/AutoUI/AutoUI.exe；请分发整个 AutoUI 文件夹。'
