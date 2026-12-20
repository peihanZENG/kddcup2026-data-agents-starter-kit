@echo off
setlocal
set "PYTHONHOME="
set "PYTHONPATH=%~dp0src"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
"%~dp0runtime\python.exe" "%~dp0dabench.py" %*
exit /b %errorlevel%
