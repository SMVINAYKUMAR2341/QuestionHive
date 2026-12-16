@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 py -3.12 -m venv .venv || python -m venv .venv || goto fail
)
if not exist ".venv\installed" (
 ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto fail
 echo done > .venv\installed
)
echo Open http://127.0.0.1:8765 if the browser does not open.
".venv\Scripts\python.exe" app.py
pause
exit /b
:fail
echo Install 64-bit Python 3.12 with pip and PATH enabled, check your connection, then retry.
pause
