@echo off
setlocal
cd /d "%~dp0"
set "OPSPILOT_DESK_VERSION=18"
set "OPSPILOT_TRIAL_READONLY=1"
set "PYTHONUTF8=1"
set "PYTHONPATH="
set "CUDA_VISIBLE_DEVICES=-1"
set "OMP_NUM_THREADS=1"
python -u -s -B backend\v12\launch.py build || exit /b 1
call "%~dp0Check-Diagnosis-V18.cmd" || exit /b 1
cd /d "%~dp0backend"
..\.venv\Scripts\python.exe -B -u -m v18.check
exit /b %errorlevel%
