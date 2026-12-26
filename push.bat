@echo off
cd /d "%~dp0"
echo Uploading the latest changes to GitHub...
git push > logs\push_result.txt 2>&1
type logs\push_result.txt
timeout /t 5
