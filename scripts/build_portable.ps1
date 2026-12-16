param(
    [string]$PythonExe = "python"
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

& $PythonExe -c "import PyInstaller, yt_dlp; print('PyInstaller:', PyInstaller.__version__, '| yt-dlp:', yt_dlp.version.__version__)"
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller and yt-dlp must both be installed in '$PythonExe' before building."
}

& $PythonExe -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name MediaDownloader `
    --paths src `
    --hidden-import yt_dlp `
    --hidden-import media_downloader `
    src/dashboard_tk.py

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

$ExePath = Join-Path $RepoRoot "dist\MediaDownloader.exe"
if (-not (Test-Path $ExePath)) {
    throw "Expected executable not found at $ExePath"
}

$Item = Get-Item $ExePath
$SizeMb = [math]::Round($Item.Length / 1MB, 2)
Write-Output "Built portable executable: $($Item.FullName) ($SizeMb MB)"
