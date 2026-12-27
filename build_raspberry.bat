@echo off
setlocal
REM Builds the Raspberry Pi image in dist-raspberry\ with WSL Debian (once: wsl --install Debian)
REM Without a pause at the end: build_raspberry.bat /q
cd /d "%~dp0"
wsl -d Debian -u root -- true
if errorlevel 1 (
    echo WSL Debian is missing: wsl --install Debian
    goto :error
)
wsl -d Debian -u root --cd "%~dp0." -- bash build_raspberry.sh
if errorlevel 1 goto :error
if /i not "%~1"=="/q" pause
exit /b 0

:error
echo.
echo ERROR: The build failed. See the messages above.
if /i not "%~1"=="/q" pause
exit /b 1
