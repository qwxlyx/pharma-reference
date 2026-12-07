@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 1. Ищем Python: локальный .venv проекта -> venv рабочей папки -> системный python
set "PY=%CD%\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%CD%\..\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

rem 2. Если venv нет ни в проекте, ни рядом — создаём свой и ставим зависимости
if not exist "%CD%\.venv\Scripts\python.exe" (
    echo [1/3] Создаю виртуальное окружение и ставлю зависимости (один раз, ~3-5 мин)...
    python -m venv .venv || (echo Не найден Python 3.11+. Установи с python.org и повтори.& pause & exit /b 1)
    call .venv\Scripts\activate.bat
    python -m pip install --quiet --upgrade pip
    python -m pip install --quiet -r requirements.txt
    set "PY=%CD%\.venv\Scripts\python.exe"
)

rem 3. Проверяем, что модель Ollama скачана (если Ollama установлена)
where ollama >nul 2>nul
if %errorlevel%==0 (
    ollama list 2>nul | findstr /C:"qwen2.5:3b" >nul
    if errorlevel 1 (
        echo [2/3] Скачиваю локальную модель qwen2.5:3b (~2 ГБ, один раз)...
        ollama pull qwen2.5:3b
    )
) else (
    echo [2/3] Ollama не найдена - будет работать режим отладки без модели.
    echo      Для полного режима установи Ollama: https://ollama.com
)

echo [3/3] Запускаю сайт...
start "" http://localhost:7100
"%PY%" -m pharma_reference.rag build-index
"%PY%" -m streamlit run app.py --server.port 7100 --server.headless true
pause
