@echo off
setlocal
cd /d "%~dp0"

if not exist .venv\Scripts\python.exe (
    echo Creating virtual environment...
    py -3 -m venv .venv 2>nul || python -m venv .venv
)
if not exist .venv\Scripts\python.exe (
    echo Python 3.10 or later is required: https://www.python.org/downloads/
    pause
    exit /b 1
)

rem Install only on first run or when requirements.txt has changed.
fc /b requirements.txt .venv\installed.txt >nul 2>&1
if errorlevel 1 (
    echo Installing packages...
    .venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 (
        echo Failed to install packages.
        pause
        exit /b 1
    )
    copy /y requirements.txt .venv\installed.txt >nul
)

start "" .venv\Scripts\pythonw.exe -m novoicechat
