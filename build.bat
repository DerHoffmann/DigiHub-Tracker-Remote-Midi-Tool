@echo off
setlocal
REM Baut dist\DigiHub-Tracker-Remote-Midi-Tool.exe (laeuft ohne Installation) und das Setup dist\DigiHub-Tracker-Remote-Midi-Tool_Setup_<Version>.exe
REM Einmalig noetig: Python 3.12 (winget install Python.Python.3.12) und fuer das Setup Inno Setup 6
REM Aufruf ohne Pause am Ende: build.bat /q
cd /d "%~dp0"
set "PY=venv\Scripts\python.exe"

echo [1/4] Python-Umgebung pruefen...
if not exist "%PY%" (
    py -3.12 -m venv venv 2>nul || "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m venv venv
    if not exist "%PY%" (
        echo Python 3.12 fehlt: winget install Python.Python.3.12
        goto :error
    )
)

echo [2/4] Pakete installieren...
"%PY%" -m pip install -q --disable-pip-version-check -r requirements.txt pyinstaller
if errorlevel 1 goto :error
for /f %%v in ('call "%PY%" -c "import pult; print(pult.PULT_VERSION)"') do set "VERSION=%%v"
if not defined VERSION goto :error

echo [3/4] DigiHub-Tracker-Remote-Midi-Tool.exe %VERSION% bauen...
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name DigiHub-Tracker-Remote-Midi-Tool --icon "%~dp0pult\pult.ico" --paths "%~dp0." --specpath build --workpath build --collect-submodules midi_pulte --hidden-import pystray._win32 --add-data "%~dp0pult\fenster.html;." --add-data "%~dp0pult\pult.ico;." digihub_pult.py
if errorlevel 1 (
    echo Laeuft DigiHub-Tracker-Remote-Midi-Tool.exe noch? Rechtsklick auf das Symbol neben der Uhr, dann Beenden.
    goto :error
)

echo [4/4] Setup bauen...
set "ISCC="
for %%p in ("%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe") do if exist %%p set "ISCC=%%~p"
if not defined ISCC (
    echo Inno Setup 6 fehlt, es gibt nur die exe: winget install JRSoftware.InnoSetup
    goto :done
)
"%ISCC%" /Qp /DAppVersion=%VERSION% setup.iss
if errorlevel 1 goto :error
echo Setup: %~dp0dist\DigiHub-Tracker-Remote-Midi-Tool_Setup_%VERSION%.exe

:done
echo Fertig: %~dp0dist\DigiHub-Tracker-Remote-Midi-Tool.exe
if /i not "%~1"=="/q" pause
exit /b 0

:error
echo.
echo FEHLER: Der Build ist fehlgeschlagen. Siehe Meldungen oben.
if /i not "%~1"=="/q" pause
exit /b 1
