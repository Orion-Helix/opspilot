@echo off
setlocal
cd /d "%~dp0"
set "OPSPILOT_DESK_VERSION=18"
set "OPSPILOT_TRIAL_READONLY=1"
call "%~dp0Start-OpsPilot-V12.cmd" --port 8819 %*
set "rc=%errorlevel%"
if not "%rc%"=="0" if "%~1"=="" if not defined OPSPILOT_NONINTERACTIVE pause
exit /b %rc%
