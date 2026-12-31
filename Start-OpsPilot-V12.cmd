@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONPATH="
set "CUDA_VISIBLE_DEVICES=-1"
set "PYTHONNOUSERSITE=1"
where python.exe >nul 2>&1
if errorlevel 1 (
  echo Python 3.14 x64 is required. Install Python and add it to PATH.
  exit /b 1
)
python -u -B -s "backend\v12\launch.py" start %*
set "result=%errorlevel%"
if not "%result%"=="0" if "%~1"=="" if not defined OPSPILOT_NONINTERACTIVE pause
exit /b %result%
