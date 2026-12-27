# Degisiklik sonrasi tek komut: test -> derle -> duman -> kur -> baslat.
# Kullanim:
#   pwsh -File tools/update_installed.ps1            # mevcut APP_VERSION ile (PyInstaller)
#   pwsh -File tools/update_installed.ps1 -Nuitka    # Nuitka ile derle
#   pwsh -File tools/update_installed.ps1 -Version 1.2.1
param([string]$Version, [switch]$Nuitka)

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

if ($Version) {
    python tools/bump_version.py $Version
    if ($LASTEXITCODE -ne 0) { throw "surum yazilamadi" }
}

python -m unittest discover -s tests -t .
if ($LASTEXITCODE -ne 0) { throw "testler basarisiz" }

python -m ruff check .
if ($LASTEXITCODE -ne 0) { throw "ruff basarisiz" }

python -m mypy
if ($LASTEXITCODE -ne 0) { throw "mypy basarisiz" }

if ($Nuitka) {
    $nArgs = @("tools/build_nuitka.py")
    if ($Version) { $nArgs += @("--version", $Version) }
    python @nArgs
    if ($LASTEXITCODE -ne 0) { throw "Nuitka basarisiz" }
} else {
    python -m PyInstaller --noconfirm --clean --distpath dist-onefile packaging/StockWidget-onefile.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller basarisiz" }
}

$built = Join-Path $root "dist-onefile\StockWidget.exe"
python tools/smoke_frozen.py --exe $built
if ($LASTEXITCODE -ne 0) { throw "duman testi basarisiz" }

$installed = Join-Path $env:LOCALAPPDATA "Programs\StockWidget\StockWidget.exe"
if (-not (Test-Path $installed)) { throw "kurulu exe bulunamadi: $installed" }

& $installed --quit | Out-Null
for ($i = 0; $i -lt 20; $i++) {
    if (-not (Get-Process StockWidget -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 500
}
$running = Get-Process StockWidget -ErrorAction SilentlyContinue
if ($running) { $running | Stop-Process -Force }

$backup = Join-Path $root ("build\installed-backup-{0}.exe" -f (Get-Date -Format "yyyyMMdd-HHmmss"))
Copy-Item $installed $backup -Force
Copy-Item $built $installed -Force

# Eski yedekleri dondur: yalnizca en yeni 3 yedek kalir.
Get-ChildItem (Join-Path $root "build\installed-backup-*.exe") -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending |
    Select-Object -Skip 3 |
    Remove-Item -Force -ErrorAction SilentlyContinue

$vi = (Get-Item $installed).VersionInfo
Write-Host ("Kuruldu: {0} (FileVersion {1}) - yedek: {2}" -f $installed, $vi.FileVersion, $backup)

Start-Process -FilePath $installed
Start-Sleep -Seconds 3
Get-Process StockWidget -ErrorAction SilentlyContinue | Select-Object Id, MainWindowTitle | Format-Table -AutoSize
