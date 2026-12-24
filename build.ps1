$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the virtual environment.' }
}
& $pythonPath -m pip install 'pyinstaller==6.22.3' -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Could not install build tools.' }
& $pythonPath (Join-Path $PSScriptRoot 'prepare_ocr.py')
if ($LASTEXITCODE -ne 0) { throw 'Could not prepare OCR models.' }
& $pythonPath (Join-Path $PSScriptRoot 'prepare_match.py')
if ($LASTEXITCODE -ne 0) { throw 'Could not prepare the text model.' }
& $pythonPath -m PyInstaller --noconfirm --clean --onefile --windowed --name TenderScout-KZ --additional-hooks-dir hooks --add-data 'static;static' --add-data 'browser_helper;browser_helper' --add-data 'assets/ocr;assets/ocr' --add-data 'assets/match;assets/match' --collect-all playwright app.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed.' }
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'dist\TenderScout-KZ.exe') -Destination (Join-Path $PSScriptRoot 'TenderScout-KZ.exe') -Force
Write-Host 'Ready: TenderScout-KZ.exe'
