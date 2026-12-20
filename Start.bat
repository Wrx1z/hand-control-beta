@echo off
setlocal
cd /d "%~dp0"
title Hand Control

if exist ".venv\Scripts\python.exe" goto menu

echo Python environment not found. Starting installation...
call "%~dp0Install.bat" --called
if errorlevel 1 goto failed

:menu
cls
echo =========================================
echo           HAND CONTROL
echo =========================================
echo.
echo 1. Test mode - does not control the mouse
echo 2. Live mode - controls the mouse
echo 3. Install or repair dependencies
echo 4. Exit
echo.
echo Both modes start paused. Focus the camera window
echo and press SPACE to start or pause, ESC to quit.
echo.
choice /c 1234 /n /m "Choose [1-4]: "
if errorlevel 4 exit /b 0
if errorlevel 3 goto install
if errorlevel 2 goto live
if errorlevel 1 goto test

:install
call "%~dp0Install.bat" --called
if errorlevel 1 goto failed
pause
goto menu

:test
.venv\Scripts\python.exe -m handcontrol
if errorlevel 1 goto failed
pause
goto menu

:live
echo.
echo WARNING: the program can move and click your mouse.
echo Starts paused. SPACE toggles, ESC exits.
echo Corner fail-safe is disabled. To stop, focus the camera window
echo and press Q or ESC, or click STOP.
echo.
choice /c YN /n /m "Continue? [Y/N]: "
if errorlevel 2 goto menu
.venv\Scripts\python.exe -m handcontrol --live
if errorlevel 1 goto failed
pause
goto menu

:failed
echo.
echo An error occurred. Read the message above.
echo Try option 3 to repair dependencies or see README.md.
pause
exit /b 1
