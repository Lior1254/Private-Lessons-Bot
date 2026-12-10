@echo off
cd /d "%~dp0.."
set OUT=logs\task_check.txt
echo ===== %date% %time% ===== > %OUT%
echo ----- TASK ----- >> %OUT%
schtasks /Query /TN "FacebookLessonsBot" /V /FO LIST >> %OUT% 2>&1
echo ----- TASK XML (settings) ----- >> %OUT%
schtasks /Query /TN "FacebookLessonsBot" /XML >> %OUT% 2>&1
echo ----- SLEEP STATES ----- >> %OUT%
powercfg /a >> %OUT% 2>&1
echo ----- WAKE TIMERS SETTING ----- >> %OUT%
powercfg /q SCHEME_CURRENT SUB_SLEEP RTCWAKE >> %OUT% 2>&1
echo ----- ACTIVE WAKE TIMERS ----- >> %OUT%
powercfg /waketimers >> %OUT% 2>&1
echo ----- LAST WAKE ----- >> %OUT%
powercfg /lastwake >> %OUT% 2>&1
echo ----- SLEEP/WAKE EVENTS ----- >> %OUT%
wevtutil qe System /q:"*[System[Provider[@Name='Microsoft-Windows-Power-Troubleshooter' or @Name='Microsoft-Windows-Kernel-Power'] and (EventID=1 or EventID=42 or EventID=107 or EventID=506 or EventID=507)]]" /c:25 /rd:true /f:text >> %OUT% 2>&1
echo ----- TASK HISTORY ----- >> %OUT%
wevtutil qe Microsoft-Windows-TaskScheduler/Operational /q:"*[EventData[Data[@Name='TaskName']='\FacebookLessonsBot']]" /c:25 /rd:true /f:text >> %OUT% 2>&1
echo done >> %OUT%
