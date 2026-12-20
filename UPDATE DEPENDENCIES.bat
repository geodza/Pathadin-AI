@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" setup.py
) else (
  py -3 setup.py
)
if errorlevel 1 (
  echo Setup failed. Please keep this window open and copy the error message.
  pause
  exit /b 1
)
echo Dependencies updated. You can now run START PATHADIN.bat.
pause
