@echo off
REM Redireciona stdout/stderr do ollama serve para ficheiro (evita linhas [GIN] no console do assistente).
cd /d "%~dp0"
ollama serve >> "%~dp0ollama_serve.log" 2>&1
