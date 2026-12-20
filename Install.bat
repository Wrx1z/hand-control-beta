@echo off
setlocal
cd /d "%~dp0"
title Hand Control - Installation
echo Installing Hand Control...
echo Internet access is required to download dependencies.
echo.
if exist ".venv\Scripts\python.exe" goto install

set "PYTHON_CMD="
py -3.13 -c "import sys" >nul 2>&1
if not errorlevel 1 (
  set "PYTHON_CMD=py -3.13"
  goto create
)
py -3.12 -c "import sys" >nul 2>&1
if not errorlevel 1 (
  set "PYTHON_CMD=py -3.12"
  goto create
)
py -3.11 -c "import sys" >nul 2>&1
if not errorlevel 1 (
  set "PYTHON_CMD=py -3.11"
  goto create
)
py -3.10 -c "import sys" >nul 2>&1
if not errorlevel 1 (
  set "PYTHON_CMD=py -3.10"
  goto create
)
python -c "import sys; sys.exit(not ((3,10) <= sys.version_info[:2] <= (3,13)))" >nul 2>&1
if errorlevel 1 goto nopython
set "PYTHON_CMD=python"
:create

echo Creating virtual environment using %PYTHON_CMD%...
%PYTHON_CMD% -m venv .venv
if errorlevel 1 goto failed

:install
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo.
echo Installation complete. Run Start.bat to start.
if /i not "%~1"=="--called" pause
exit /b 0

:nopython
echo Python 3.10-3.13 not found. Install 64-bit Python from
echo https://www.python.org/downloads/ and enable the Python launcher.
echo Then run this installer again.
goto failed

:failed
echo.
echo Installation failed. Check the error above and internet connection.
if /i not "%~1"=="--called" pause
exit /b 1
