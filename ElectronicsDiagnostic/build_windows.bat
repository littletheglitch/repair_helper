@echo off
REM ============================================================================
REM  EDS — build a single Windows .exe with one double-click.
REM
REM  What this does:
REM    1. finds Python 3.10+ (via the `py` launcher or `python` on PATH)
REM    2. creates a throwaway build venv (.build_venv) if not present
REM    3. installs the runtime deps + PyInstaller from requirements.txt
REM    4. runs PyInstaller with EDS.spec  ->  dist\EDS.exe
REM
REM  Output:  dist\EDS.exe   (a single self-contained executable)
REM
REM  Re-run anytime after editing the source — it reuses the venv and only
REM  rebuilds the .exe.
REM ============================================================================
setlocal enableextensions enabledelayedexpansion
cd /d "%~dp0"

echo.
echo ============================================================
echo   EDS Windows build
echo ============================================================
echo.

REM --- 1. locate Python -------------------------------------------------------
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo [ERROR] Python not found.
  echo Install Python 3.10+ from https://www.python.org/downloads/
  echo and tick "Add Python to PATH" during install, then re-run this script.
  echo.
  pause
  exit /b 1
)
echo Using Python: %PY%
%PY% --version
if errorlevel 1 (
  echo [ERROR] Python could not start.
  pause & exit /b 1
)
echo.

REM --- 2. create / reuse a build venv ----------------------------------------
if not exist ".build_venv\Scripts\python.exe" (
  echo Creating build venv .build_venv ...
  %PY% -m venv .build_venv
  if errorlevel 1 ( echo [ERROR] venv creation failed. & pause & exit /b 1 )
) else (
  echo Reusing existing build venv .build_venv
)
set "VENVPY=.build_venv\Scripts\python.exe"

REM --- 3. install dependencies (cached after first run) ---------------------
echo.
echo Installing dependencies ^(cached after first run^) ...
"%VENVPY%" -m pip install --upgrade pip >nul
"%VENVPY%" -m pip install -r requirements.txt
if errorlevel 1 (
  echo [ERROR] dependency install failed.
  pause & exit /b 1
)

REM --- 4. run PyInstaller -----------------------------------------------------
echo.
echo Building EDS.exe with PyInstaller ...
"%VENVPY%" -m PyInstaller EDS.spec --noconfirm --distpath dist --workpath build\pyi
if errorlevel 1 (
  echo.
  echo [ERROR] PyInstaller build failed. See output above.
  pause & exit /b 1
)

REM --- done -------------------------------------------------------------------
echo.
echo ============================================================
echo   BUILD OK
echo   Output: dist\EDS.exe
echo   Double-click EDS.exe to run, or open a terminal and run:
echo       dist\EDS.exe
echo   Your data is stored in dist\Config\ next to the .exe.
echo ============================================================
echo.

REM open the dist folder so the user can see / grab EDS.exe
if exist "dist\EDS.exe" explorer /select,"dist\EDS.exe"

pause
endlocal
