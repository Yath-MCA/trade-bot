@echo off
setlocal
cd /d "%~dp0"

where python >nul 2>&1
if errorlevel 1 (
    echo Python was not found. Install Python 3.11 or newer from python.org and try again.
    pause
    exit /b 1
)

python -c "import streamlit, plotly, pandas, numpy, winotify" >nul 2>&1
if errorlevel 1 (
    echo Installing required packages...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo Package install failed. Read the message above, then press any key.
        pause
        exit /b 1
    )
)

netstat -ano | findstr ":8501" | findstr "LISTENING" >nul
if not errorlevel 1 (
    echo.
    echo TRADE is already open at http://127.0.0.1:8501
    echo Close the older black window first, then double-click run.bat again.
    echo.
    pause
    exit /b 1
)

echo TRADE dashboard: http://127.0.0.1:8501
echo Leave this window open. Closing it stops alerts.
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
echo.
echo The dashboard stopped. If you see an error above, leave this window open and read it.
pause
exit /b %errorlevel%
