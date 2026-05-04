@echo off
REM ============================================================
REM  D&D AI Assistant - Instalador automatico (Windows)
REM  Apenas chama o setup.ps1 contornando a ExecutionPolicy.
REM ============================================================
setlocal
cd /d "%~dp0"

echo.
echo ==============================================
echo   D^&D AI Assistant - Setup automatico
echo ==============================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
set EXITCODE=%ERRORLEVEL%

echo.
if %EXITCODE% NEQ 0 (
    echo [ERRO] Setup falhou com codigo %EXITCODE%.
) else (
    echo [OK] Setup concluido!
    echo Para usar o assistente, execute:  run.bat
)
echo.
pause
exit /b %EXITCODE%
