@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call .venv\Scripts\activate.bat
rem Catch up a missed run: posts to all real groups now (hidden Chrome, about 1 hour).
rem Also continues a run that was stopped in the middle: groups already posted in the last 20 hours are skipped.
echo Posting now to all groups (hidden, about 1 hour). You can keep working.
echo When done, the report is sent to Discord.
python scheduled_run.py --now --no-sleep
echo Done. See Discord or logs\scheduled.log
pause
