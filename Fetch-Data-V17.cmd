@echo off
setlocal
cd /d "%~dp0backend"
set "PYTHONUTF8=1"
set "CUDA_VISIBLE_DEVICES=-1"
set "PYTHONPATH="
python -B -S -m v17.inputs || exit /b 1
python -B -S -m v17.ledger || exit /b 1
python -B -S -m v17.clocks
exit /b %errorlevel%
