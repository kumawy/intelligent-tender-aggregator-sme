@echo off
cd /d "%~dp0"
if exist "%~dp0TenderScout-KZ.exe" (
  start "" "%~dp0TenderScout-KZ.exe"
  exit /b
)
if exist "%~dp0.venv\Scripts\pythonw.exe" (
  start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0app.py"
  exit /b
)
python app.py
if errorlevel 1 (
  echo Install Python 3.10+ or use TenderScout-KZ.exe.
  pause
)
