@echo off
where ollama >nul 2>&1
if errorlevel 1 (
 echo Install Ollama from https://ollama.com/download/windows then reopen this file.
 pause
 exit /b
)
ollama pull qwen2.5:3b
ollama list
pause
