@echo off
REM Importa arquivos de lore — mesmo ambiente ROCm que run.bat quando sobe Ollama.
cd /d "%~dp0"
call "%~dp0ollama_env.bat"
setlocal

if not exist ".venv\Scripts\python.exe" (
    echo [ERRO] Virtualenv nao encontrado. Rode setup.bat primeiro.
    pause
    exit /b 1
)

if "%~1"=="" (
    echo Uso: import.bat ^<arquivo.txt ^| pasta\^> [--dry-run] [--reset] [--state-file ficheiro.json]
    echo.
    echo Exemplos:
    echo   import.bat lore\historia.txt
    echo   import.bat lore\
    echo   import.bat --dry-run lore\teste.txt
    pause
    exit /b 1
)

REM Garante Ollama rodando com o mesmo ambiente ROCm
".venv\Scripts\python.exe" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:11434/api/version', timeout=2)" 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo [import.bat] Iniciando Ollama com ambiente GPU...
    taskkill /F /IM ollama.exe /T >nul 2>&1
    taskkill /F /IM "ollama app.exe" /T >nul 2>&1
    timeout /t 2 /nobreak >nul
    start "" /B "%~dp0ollama_serve_wrapper.cmd"
    timeout /t 4 /nobreak >nul
)

".venv\Scripts\python.exe" import_lore.py %*
pause
