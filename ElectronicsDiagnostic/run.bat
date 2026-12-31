@echo off
REM Launch ElectronicsDiagnostic on Windows from this project directory.
REM Supports a venv inside ElectronicsDiagnostic\build\venv or one level above
REM (useful when the venv was created in the extracted suite root).

setlocal
cd /d "%~dp0"

if exist "ElectronicsDiagnostic.exe" (
    "ElectronicsDiagnostic.exe" %*
    exit /b %ERRORLEVEL%
)

REM Source imports: keep both the application and ExpansionPack discoverable.
set "PYTHONPATH=%~dp0src;%~dp0ExpansionPack;%PYTHONPATH%"

if exist "build\venv\Scripts\python.exe" (
    "build\venv\Scripts\python.exe" -m eda %*
    exit /b %ERRORLEVEL%
)

if exist "..\build\venv\Scripts\python.exe" (
    "..\build\venv\Scripts\python.exe" -m eda %*
    exit /b %ERRORLEVEL%
)

where py >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    py -3 -m eda %*
    exit /b %ERRORLEVEL%
)

where python >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    python -m eda %*
    exit /b %ERRORLEVEL%
)

echo Python 3.10 or newer was not found.
echo Install Python, then run this launcher again.
exit /b 1
