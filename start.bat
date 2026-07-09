@echo off
chcp 65001 >nul
title Primus
echo Запускаю Ollama...
start /min "" ollama serve 2>nul
timeout /t 2 /nobreak >nul
echo Запускаю Primus...
start "" http://localhost:8760
python "%~dp0server.py"
pause
