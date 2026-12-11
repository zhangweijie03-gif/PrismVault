@echo off
setlocal
title PrismVault
cd /d "%~dp0"

set "PY="
if exist "%~dp0python\python.exe" set "PY=%~dp0python\python.exe"
if not defined PY for /f "delims=" %%i in ('where python 2^>nul') do if not defined PY set "PY=%%i"
if not defined PY (
  echo Python 3.10+ not found. Please install Python and add it to PATH.
  pause
  exit /b 1
)

start "" http://127.0.0.1:8788/
"%PY%" -m prismvault.server --port 8788
