@echo off
cd /d "%~dp0"

rem Python suchen: erst PATH, dann py-Launcher, dann bekannter Installationsort
set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY where py >nul 2>nul && set "PY=py"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python314\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"

if not defined PY (
    echo Python wurde nicht gefunden. Installiere es von https://www.python.org/downloads/
    echo und setze beim Installieren den Haken bei "Add python.exe to PATH".
    pause
    exit /b 1
)

rem Fenster-Version von Python (ohne schwarzes Konsolenfenster)
set "PYW="
where pythonw >nul 2>nul && set "PYW=pythonw"
if not defined PYW where pyw >nul 2>nul && set "PYW=pyw"
if not defined PYW if exist "%LOCALAPPDATA%\Programs\Python\Python314\pythonw.exe" set "PYW=%LOCALAPPDATA%\Programs\Python\Python314\pythonw.exe"
if not defined PYW set "PYW=%PY%"

rem Pakete nur installieren, wenn eins fehlt (pip bei jedem Start kostet Sekunden)
"%PY%" -c "import pypresence, psutil, pystray, PIL" >nul 2>nul
if errorlevel 1 (
    echo Installiere fehlende Pakete ...
    "%PY%" -m pip install -q --disable-pip-version-check -r requirements.txt
    if errorlevel 1 (
        echo Installation fehlgeschlagen.
        pause
        exit /b 1
    )
)

rem Tippfehler im Code vorher abfangen - sonst schliesst sich das Programm still
"%PY%" -m py_compile rpc.py
if errorlevel 1 (
    echo.
    echo rpc.py enthaelt einen Fehler (siehe oben^). Bitte diese Meldung an Claude schicken.
    pause
    exit /b 1
)

rem Icon (icon.png / icon.ico) erzeugen, falls es fehlt - Fehler hier sichtbar machen
if not exist icon.ico (
    "%PY%" -c "import rpc, sys; sys.exit(0 if rpc.ensure_icon_files() else 1)"
    if errorlevel 1 echo Hinweis: Icon konnte nicht erstellt werden, Details in fehler.log.
)

start "" "%PYW%" rpc.py
