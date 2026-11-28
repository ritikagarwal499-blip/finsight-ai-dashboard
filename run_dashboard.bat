@echo off
setlocal
cd /d "%~dp0"
title FinSight AI Dashboard

echo ====================================================
echo   FinSight AI - Financial and Forensic Dashboard
echo ====================================================
echo.
if not exist ".venv\Scripts\python.exe" (
    echo Creating a private Python environment...
    py -3.11 -m venv .venv 2>nul
    if errorlevel 1 (
        py -3 -m venv .venv 2>nul
        if errorlevel 1 (
            python -m venv .venv
            if errorlevel 1 goto :problem
        )
    )
)
call ".venv\Scripts\activate.bat"
if errorlevel 1 goto :problem

echo Installing or checking required packages...
python -m pip install -r requirements.txt
if errorlevel 1 goto :problem

echo.
echo Opening dashboard at http://localhost:8501
python -m streamlit run app.py
if errorlevel 1 goto :problem
exit /b 0

:problem
echo.
echo ERROR: Dashboard could not start.
echo Please read the message above. Python 3.11 is recommended.
echo Press any key to close this window.
pause >nul
exit /b 1
