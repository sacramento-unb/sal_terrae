@echo off
setlocal
chcp 65001 >nul 2>&1
cd /d "%~dp0"

where py >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    py -3 "%~dp0app\consulta.py" %*
    exit /b %ERRORLEVEL%
)

where python >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    python "%~dp0app\consulta.py" %*
    exit /b %ERRORLEVEL%
)

where python3 >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    python3 "%~dp0app\consulta.py" %*
    exit /b %ERRORLEVEL%
)

echo Erro: Python 3 nao encontrado. Instale Python 3.10+ em https://www.python.org/downloads/
pause
exit /b 1
