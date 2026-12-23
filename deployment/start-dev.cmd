@echo off
cd /d "%~dp0.."
if exist "..\.venv\Scripts\python.exe" (
  "..\.venv\Scripts\python.exe" -m deployment.dev_server
) else (
  py -3 -m deployment.dev_server
)
pause

