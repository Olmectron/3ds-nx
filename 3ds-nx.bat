@echo off
rem 3ds-nx: the build window. Double-click this file.
rem The Material one (tools/switch/gui_material.py, Flet), installing Flet the first time; the classic one (tools/switch/gui.py) if
rem Flet can't be installed or started.
cd /d "%~dp0"
set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY goto nopython
%PY% -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul || goto nopython
%PY% -c "import flet, flet_desktop" >nul 2>nul && goto material
echo Instalando la ventana de 3ds-nx (Flet 0.28.3), solo la primera vez...
%PY% -m pip install --user --disable-pip-version-check flet==0.28.3 flet-desktop==0.28.3
%PY% -c "import flet, flet_desktop" >nul 2>nul && goto material
echo No se pudo instalar Flet: se abre la ventana clasica.
goto classic

:material
set "PYW="
rem (pythonw beside the same python that has Flet: no console window)
for /f "delims=" %%i in ('%PY% -c "import os, sys; p = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'); print(p if os.path.isfile(p) else '')"') do set "PYW=%%i"
if defined PYW (start "" "%PYW%" tools\switch\gui_material.py & exit /b)
start "" %PY% tools\switch\gui_material.py
exit /b

:classic
set "PYW="
for /f "delims=" %%i in ('%PY% -c "import os, sys; p = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'); print(p if os.path.isfile(p) else '')"') do set "PYW=%%i"
if defined PYW (start "" "%PYW%" tools\switch\gui.py & exit /b)
%PY% tools\switch\gui.py
exit /b

:nopython
echo No se encontro Python 3.10 o mas nuevo.
echo Instalalo desde https://www.python.org/downloads/ (marca "Add python.exe to PATH") y vuelve a abrir este archivo.
start "" https://www.python.org/downloads/
pause
