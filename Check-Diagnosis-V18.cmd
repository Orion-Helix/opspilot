@echo off
setlocal
cd /d "%~dp0backend"
set "PYTHONUTF8=1"
set "PYTHONPATH="
set "CUDA_VISIBLE_DEVICES=-1"
set "OMP_NUM_THREADS=1"
if not exist "..\.venv\Scripts\python.exe" (
    echo Run Check-OpsPilot-V18.cmd first to install the pinned Python dependencies.
    exit /b 1
)
..\.venv\Scripts\python.exe -B -m unittest v17.test_v17 v18.test_v18
exit /b %errorlevel%
