@echo off
setlocal DisableDelayedExpansion
title Mission Control - Central de agentes
set "MC_DIR=%~dp0"
if exist "%MC_DIR%abrir_janela.py" goto :find_python
set "MC_DIR=%LOCALAPPDATA%\MissionControlClaude\"
if exist "%MC_DIR%abrir_janela.py" goto :find_python
set "MC_DIR=%~dp0..\work\mission-control\"
if exist "%MC_DIR%abrir_janela.py" goto :find_python
echo Mission Control nao encontrado. Execute o instalador mais recente.
pause
exit /b 1
:find_python
py -3 -c "import sys;sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if not errorlevel 1 goto :run_py
python -c "import sys;sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if not errorlevel 1 goto :run_python
echo Python 3.10 ou superior nao encontrado.
pause
exit /b 1
:run_py
py -3 "%MC_DIR%abrir_janela.py"
goto :done
:run_python
python "%MC_DIR%abrir_janela.py"
:done
set "MC_CODE=%ERRORLEVEL%"
if not "%MC_CODE%"=="0" pause
exit /b %MC_CODE%
