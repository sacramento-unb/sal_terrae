#!/usr/bin/env pwsh
# Launcher Sal Terrae para Windows PowerShell / PowerShell Core
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $RootDir

if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 "$RootDir\app\consulta.py" @args
    exit $LASTEXITCODE
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python "$RootDir\app\consulta.py" @args
    exit $LASTEXITCODE
} elseif (Get-Command python3 -ErrorAction SilentlyContinue) {
    & python3 "$RootDir\app\consulta.py" @args
    exit $LASTEXITCODE
} else {
    Write-Error "Python 3 nao encontrado. Instale Python 3.10+ em https://www.python.org/downloads/"
    exit 1
}
