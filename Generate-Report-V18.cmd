@echo off
setlocal
cd /d "%~dp0backend"
set "CUDA_VISIBLE_DEVICES=-1"
set "PYTHONPATH="
set "PYTHONUTF8=1"
python -s -B -S -m v18.report %*
set "rc=%errorlevel%"
if "%~1"=="" if not defined OPSPILOT_NONINTERACTIVE pause
exit /b %rc%
