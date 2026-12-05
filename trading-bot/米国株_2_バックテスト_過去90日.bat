@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
python main.py backtest --market stock --days 90
pause
