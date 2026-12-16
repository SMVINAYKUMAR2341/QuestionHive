@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

rem ===================================================================
rem  Question Hive (RAG Repair build) launcher
rem  Reuses the existing Ollama install and models from D:\AI
rem  (originally configured by D:\QuestionHive). Does not touch,
rem  copy or redownload anything under D:\QuestionHive.
rem ===================================================================

set "OLLAMA_EXE=D:\AI\Ollama\App\ollama.exe"
set "OLLAMA_MODELS=D:\AI\Models"
set "OLLAMA_HOST=127.0.0.1:11434"
set "OLLAMA_NUM_PARALLEL=1"
set "OLLAMA_MAX_LOADED_MODELS=1"
set "OLLAMA_CONTEXT_LENGTH=4096"
set "CUDA_VISIBLE_DEVICES=0"
set "TESSERACT_EXE=D:\AI\Tesseract\tesseract.exe"
set "PATH=D:\AI\Ollama\App;D:\AI\Tesseract;%PATH%"

rem Keep all new project temp/cache data on D:, inside this project only.
set "TEMP=%CD%\temp"
set "TMP=%CD%\temp"
if not exist "%CD%\temp" mkdir "%CD%\temp" >nul 2>&1
if not exist "%CD%\data" mkdir "%CD%\data" >nul 2>&1
if not exist "%CD%\uploads" mkdir "%CD%\uploads" >nul 2>&1
if not exist "%CD%\logs" mkdir "%CD%\logs" >nul 2>&1

if not exist "%OLLAMA_EXE%" (
  echo Could not find the existing Ollama executable at %OLLAMA_EXE%
  echo Edit RUN.bat if your previous installation lives elsewhere.
  pause
  exit /b 1
)

echo Checking whether Ollama is already running at http://127.0.0.1:11434 ...
call :probe
if "!STATUS!"=="UP" (
  echo Ollama is already running. Reusing the existing service.
) else (
  echo Ollama is not running. Starting the existing installation...
  start "Ollama (D:\AI\Ollama)" /min "%OLLAMA_EXE%" serve
  set "TRIES=0"
  :waitloop
  timeout /t 1 /nobreak >nul
  call :probe
  if "!STATUS!"=="UP" goto ready
  set /a TRIES+=1
  if !TRIES! GEQ 30 (
    echo Ollama did not become ready in time. Check the Ollama window for errors.
    pause
    exit /b 1
  )
  goto waitloop
  :ready
  echo Ollama is ready.
)

echo Verifying the existing qwen2.5 model is available (no download attempted)...
"%OLLAMA_EXE%" list
"%OLLAMA_EXE%" list | findstr /i "qwen2.5" >nul
if errorlevel 1 (
  echo WARNING: qwen2.5 was not found under %OLLAMA_MODELS%.
  echo This script will NOT run "ollama pull". Approve that yourself if needed.
)

echo.
echo Current GPU status (nvidia-smi):
nvidia-smi --query-gpu=name,memory.used,memory.total,utilization.gpu --format=csv,noheader 2>nul
echo.
echo Currently loaded Ollama models (ollama ps):
"%OLLAMA_EXE%" ps

if not exist ".venv\Scripts\python.exe" (
  echo Python virtual environment not found at .venv
  echo Run: py -3.12 -m venv .venv  and install requirements.txt first.
  pause
  exit /b 1
)

echo.
echo Starting Question Hive at http://127.0.0.1:8765 (browser opens automatically) ...
".venv\Scripts\python.exe" app.py
pause
exit /b 0

:probe
set "STATUS=DOWN"
powershell -NoProfile -Command "try { $null = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2; exit 0 } catch { exit 1 }"
if %errorlevel%==0 set "STATUS=UP"
exit /b 0
