@echo off
rem 3ds-nx: the build window. Double-click this file.
rem Finds a Python 3.10 or newer (the py launcher, python on the PATH but not the Microsoft Store's stand-in, then the folders
rem Python installs into), installs the window's library (Flet) the first time, and opens the window with no console. What it
rem tried goes to launcher.log beside this file, for a report when something goes wrong.
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
set "LOG=%~dp0launcher.log"
> "%LOG%" echo 3ds-nx launcher, %date% %time%
set "ES="
for /f "tokens=3" %%l in ('reg query "HKCU\Control Panel\International" /v LocaleName 2^>nul ^| "%SystemRoot%\System32\find.exe" "LocaleName"') do set "LOC=%%l"
if /i "!LOC:~0,2!"=="es" set "ES=1"
>> "%LOG%" echo language: !LOC!

set "PY="
set "OLD="
call :try py -3
if not defined PY for /f "delims=" %%p in ('where python 2^>nul') do (
    echo %%p| "%SystemRoot%\System32\find.exe" /i "\WindowsApps\" >nul && (>> "%LOG%" echo skipped %%p: the Microsoft Store's stand-in, not a Python) || if not defined PY call :try "%%p"
)
if not defined PY for /d %%d in ("%LocalAppData%\Programs\Python\Python3*" "%ProgramFiles%\Python3*" "%SystemDrive%\Python3*") do (
    if exist "%%~d\python.exe" call :try "%%~d\python.exe"
)
if not defined PY goto nopython
>> "%LOG%" echo using: !PY!

!PY! -c "import flet, flet_desktop" >nul 2>nul && goto material
if defined ES (echo Instalando la ventana de 3ds-nx ^(Flet 0.28.3^), solo la primera vez. Puede tardar unos minutos...) else (echo Installing the 3ds-nx window ^(Flet 0.28.3^), only the first time. It may take a few minutes...)
!PY! -m pip install --user --disable-pip-version-check flet==0.28.3 flet-desktop==0.28.3
>> "%LOG%" echo pip install flet: exit code !errorlevel!
!PY! -c "import flet, flet_desktop" >nul 2>nul && goto material
if defined ES (echo No se pudo instalar Flet: se abre la ventana clasica. Detalles en launcher.log.) else (echo Flet could not be installed: opening the classic window. Details in launcher.log.)
set "GUI=tools\switch\gui.py"
goto open

:material
set "GUI=tools\switch\gui_material.py"

:open
if defined THREEDS_NX_LAUNCHER_TEST (type "%LOG%" & exit /b 0)
rem (pythonw beside the same python: no console window behind the tool)
set "PYW="
for /f "delims=" %%i in ('!PY! -c "import os, sys; p = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'); print(p if os.path.isfile(p) else '')"') do set "PYW=%%i"
>> "%LOG%" echo opening !GUI! with "!PYW!"
if defined PYW (start "" "!PYW!" "!GUI!" & exit /b 0)
start "" !PY! "!GUI!"
exit /b 0

:try
rem one candidate: kept if it runs and is 3.10 or newer
set "V="
%* -c "import sys; print(sys.version.split()[0]); sys.exit(sys.version_info < (3, 10))" > "%TEMP%\3ds-nx-python.txt" 2>nul
set "RC=!errorlevel!"
set /p V=< "%TEMP%\3ds-nx-python.txt"
del "%TEMP%\3ds-nx-python.txt" >nul 2>nul
if "!RC!"=="0" (
    set "PY=%*"
    >> "%LOG%" echo found %*: Python !V!
) else if defined V (
    set "OLD=!V!"
    >> "%LOG%" echo too old %*: Python !V!
) else (
    >> "%LOG%" echo not usable: %*
)
exit /b 0

:nopython
>> "%LOG%" echo no Python 3.10 or newer found
if defined ES (
    if defined OLD (echo Se encontro Python !OLD!, pero 3ds-nx necesita Python 3.10 o mas nuevo.) else (echo No se encontro Python 3.10 o mas nuevo.)
    echo Instalalo desde https://www.python.org/downloads/ ^(marca "Add python.exe to PATH"^) y vuelve a abrir este archivo.
    echo Lo que se probo esta en launcher.log, junto a este archivo.
) else (
    if defined OLD (echo Found Python !OLD!, but 3ds-nx needs Python 3.10 or newer.) else (echo No Python 3.10 or newer was found.)
    echo Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^) and open this file again.
    echo What was tried is in launcher.log, beside this file.
)
start "" https://www.python.org/downloads/
pause
exit /b 1
