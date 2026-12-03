@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=..\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -m pharma_reference.rag build-index
"%PY%" -m streamlit run app.py --server.port 7100 --server.headless true
pause
