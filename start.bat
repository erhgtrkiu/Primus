@echo off
chcp 65001 >nul
title Primus
where ollama >nul 2>nul && start /min "" ollama serve 2>nul
echo Запускаю Primus...
start "" http://localhost:8760
python "%~dp0server.py"
pause
