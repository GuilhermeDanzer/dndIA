@echo off
REM Inicia o D&D AI Assistant com Ollama em ROCm (GPU AMD).
cd /d "%~dp0"
call "%~dp0ollama_env.bat"
setlocal EnableDelayedExpansion

if not exist ".venv\Scripts\python.exe" (
    echo [ERRO] Virtualenv nao encontrado. Rode setup.bat primeiro.
    pause
    exit /b 1
)

REM ============================================================
REM MODEL — modelo de chat/escrivao (opcional no ambiente)
REM   Ex.: set MODEL=qwen2.5:7b
REM Se ainda cair em CPU:
REM   1) Instale AMD HIP SDK e confira ROCBLAS_TENSILE_LIBPATH no log abaixo
REM   2) Com iGPU ativa: set AMD_GPU_INDEX=1 antes deste script
REM   3) Se o override atrapalhar: set AMD_SKIP_GFX_OVERRIDE=1
REM ============================================================
if "%MODEL%"=="" set MODEL=qwen2.5:14b

echo.
echo [run.bat] OLLAMA_LLM_LIBRARY=%OLLAMA_LLM_LIBRARY%
if defined HSA_OVERRIDE_GFX_VERSION (
    echo [run.bat] HSA_OVERRIDE_GFX_VERSION=%HSA_OVERRIDE_GFX_VERSION%
) else (
    echo [run.bat] HSA_OVERRIDE_GFX_VERSION=(nao definido)
)
if defined ROCBLAS_TENSILE_LIBPATH (
    echo [run.bat] ROCBLAS_TENSILE_LIBPATH=OK
) else (
    echo [run.bat] AVISO: ROCBLAS_TENSILE_LIBPATH vazio — instale HIP SDK ^(AMD ROCm^) ou defina a variavel no sistema.
)
if defined AMD_GPU_INDEX (
    echo [run.bat] HIP/ROCR visiveis: indice %AMD_GPU_INDEX%
)
echo.

echo [run.bat] Reiniciando Ollama...
taskkill /F /IM ollama.exe /T >nul 2>&1
taskkill /F /IM "ollama app.exe" /T >nul 2>&1
timeout /t 2 /nobreak >nul

echo [run.bat] Servidor: logs em "%~dp0ollama_serve.log" (consola fica limpa)
start "" /B "%~dp0ollama_serve_wrapper.cmd"
echo [run.bat] Aguardando Ollama subir...
timeout /t 4 /nobreak >nul

echo.
echo [run.bat] Modelo selecionado: %MODEL%
echo [run.bat] Iniciando assistente...
echo.

".venv\Scripts\python.exe" main.py
pause
