@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "from http.client import HTTPConnection; c=HTTPConnection('127.0.0.1',8505,timeout=2); c.request('GET','/_stcore/health'); raise SystemExit(c.getresponse().read().strip()!=b'ok')" 2>nul
if not errorlevel 1 (
  start "" "http://127.0.0.1:8505/"
  exit /b 0
)
".venv\Scripts\python.exe" -m streamlit run main.py --server.port 8505 --server.address 127.0.0.1 --server.headless false
pause
