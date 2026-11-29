@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call .venv\Scripts\activate.bat
rem Searches Facebook for new private-lesson groups. Read-only: does not join or post anything.
set BOT_SHOW=1
echo Searching Facebook for new groups (about 3 minutes)...
python find_groups.py
echo.
echo Done. Tell Claude to read logs\found_groups.csv
pause
