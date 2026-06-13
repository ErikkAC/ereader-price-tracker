@echo off
cd /d "%~dp0"
python main.py >> tracker.log 2>&1
