@echo off
setlocal
cd /d "%~dp0"
if not exist "Xunzheng.html" (
  echo Build the local viewer first. Run this launcher in the output folder.
  pause
  exit /b 1
)
echo Local simulation only. Press Ctrl+C to stop the writer.
python -B live_server.py --open
if errorlevel 1 pause
