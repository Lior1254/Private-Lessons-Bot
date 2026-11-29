@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call .venv\Scripts\activate.bat
rem Sends join requests to groups in config.json you are not a member of yet. Does not answer questions or post.
set BOT_SHOW=1
python join_groups.py
echo.
echo Done. Results in logs\join_results.txt
pause
