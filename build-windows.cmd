@echo off
setlocal
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (
  "..\.venv\Scripts\python.exe" deployment\package_windows.py %*
) else (
  py -3 deployment\package_windows.py %*
)
exit /b %errorlevel%
