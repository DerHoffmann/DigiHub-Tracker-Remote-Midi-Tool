@echo off
setlocal
REM Builds dist\DigiHub-Tracker-Remote-Midi-Tool.exe (runs without installation) and the setup dist\DigiHub-Tracker-Remote-Midi-Tool_Setup_<version>.exe
REM Needed once: Python 3.12 (winget install Python.Python.3.12) and Inno Setup 6 for the setup
REM Without a pause at the end: build.bat /q
cd /d "%~dp0"
set "PY=venv\Scripts\python.exe"

echo [1/4] Checking Python environment...
if not exist "%PY%" (
    py -3.12 -m venv venv 2>nul || "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m venv venv
    if not exist "%PY%" (
        echo Python 3.12 is missing: winget install Python.Python.3.12
        goto :error
    )
)

echo [2/4] Installing packages...
"%PY%" -m pip install -q --disable-pip-version-check -r requirements.txt pyinstaller
if errorlevel 1 goto :error
for /f %%v in ('call "%PY%" -c "import pult; print(pult.PULT_VERSION)"') do set "VERSION=%%v"
if not defined VERSION goto :error

echo [3/4] DigiHub-Tracker-Remote-Midi-Tool.exe %VERSION%: building...
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name DigiHub-Tracker-Remote-Midi-Tool --icon "%~dp0pult\pult.ico" --paths "%~dp0." --specpath build --workpath build --collect-submodules midi_pulte --hidden-import pystray._win32 --add-data "%~dp0pult\fenster.html;." --add-data "%~dp0pult\pult.ico;." digihub_pult.py
if errorlevel 1 (
    echo Is DigiHub-Tracker-Remote-Midi-Tool.exe still running? Right-click the icon next to the clock, then Quit.
    goto :error
)

echo [4/4] Building setup...
set "ISCC="
for %%p in ("%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe") do if exist %%p set "ISCC=%%~p"
if not defined ISCC (
    echo Inno Setup 6 is missing, only the exe was built: winget install JRSoftware.InnoSetup
    goto :done
)
"%ISCC%" /Qp /DAppVersion=%VERSION% setup.iss
if errorlevel 1 goto :error
echo Setup: %~dp0dist\DigiHub-Tracker-Remote-Midi-Tool_Setup_%VERSION%.exe

:done
echo Done: %~dp0dist\DigiHub-Tracker-Remote-Midi-Tool.exe
if /i not "%~1"=="/q" pause
exit /b 0

:error
echo.
echo ERROR: The build failed. See the messages above.
if /i not "%~1"=="/q" pause
exit /b 1
