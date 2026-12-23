@echo off
setlocal
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (
  "..\.venv\Scripts\python.exe" backend\mysql_backup.py backup
) else (
  py -3 backend\mysql_backup.py backup
)
set "backupResult=%errorlevel%"
if not "%backupResult%"=="0" echo Backup failed.
pause
exit /b %backupResult%
